"""Phase 6 simulated and Razorpay TEST MODE payment lifecycle tests."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models.bus import Bus
from app.models.route import RouteStop, Stop
from app.models.ticket import Payment, Ticket
from app.models.user import User
from app.services.payment_service import PaymentError, PaymentService
from app.services.ticket_service import TicketService


def payment_setup():
    bus = Bus.query.first()
    bus.bus_number = "401M"
    bus.status = "active"
    stops = []
    for sequence, fare_paise in enumerate((0, 500, 1200), start=1):
        stop = Stop(stop_code=f"P6-{sequence}", stop_name=f"Payment Stop {sequence}")
        db.session.add(stop)
        db.session.flush()
        db.session.add(RouteStop(route_id=bus.current_route_id, stop_id=stop.id,
            stop_sequence=sequence, fare_from_origin_paise=fare_paise))
        stops.append(stop)
    db.session.commit()
    return bus, stops


def make_payment(bus, stops):
    passenger = User.query.filter_by(username="p6-passenger").first()
    if not passenger:
        passenger = User(username="p6-passenger", full_name="Phase Six Passenger", password_hash="unused", role="passenger")
        db.session.add(passenger)
        db.session.commit()
    return PaymentService.create_checkout(bus.bus_number, stops[0].id, stops[2].id, passenger.id)


def signed(value: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), value, hashlib.sha256).hexdigest()


def test_simulated_payment_success_activates_only_after_simulation_and_is_idempotent(app):
    with app.app_context():
        bus, stops = payment_setup()
        created = make_payment(bus, stops)
        payment = Payment.query.filter_by(payment_reference=created["payment_reference"]).one()
        assert payment.status == "pending" and payment.ticket is None
        assert payment.amount_paise == 1200 and payment.checkout_mode == "simulated"
        assert created["simulated"] is True and "SIMULATED" in created["simulation_notice"]
        first = PaymentService.simulate(payment.payment_reference, "success")
        second = PaymentService.simulate(payment.payment_reference, "success")
        assert first["payment_status"] == second["payment_status"] == "paid"
        assert first["ticket_status"] == second["ticket_status"] == "VALID"
        assert payment.ticket.fare_amount_paise == payment.amount_paise
        assert payment.ticket.qr_code_payload.startswith("BMTC-TICKET:")


def test_group_checkout_calculates_total_and_issues_independent_tickets_once(app):
    with app.app_context():
        bus, stops = payment_setup()
        passenger = User(username="group-passenger", full_name="Group Passenger", password_hash="unused", role="passenger")
        db.session.add(passenger)
        db.session.commit()
        created = PaymentService.create_checkout(bus.bus_number, stops[0].id, stops[2].id,
                                                 passenger.id, passenger_count=4)
        payment = Payment.query.one()
        assert payment.amount_paise == 4800
        assert created["fare_per_passenger_paise"] == 1200
        assert created["amount_paise"] == 4800 and created["passenger_count"] == 4
        paid = PaymentService.simulate(payment.payment_reference, "success")
        assert paid["payment_status"] == "paid"
        assert len(paid["tickets"]) == 4
        assert len({row["ticket_number"] for row in paid["tickets"]}) == 4
        assert Ticket.query.count() == 4
        tickets = list(payment.issued_tickets)
        assert len({ticket.qr_token for ticket in tickets}) == 4
        assert len({ticket.qr_code_payload for ticket in tickets}) == 4
        assert {ticket.fare_amount_paise for ticket in tickets} == {1200}
        assert all(ticket.booking_payment.id == payment.id for ticket in tickets)
        owned = TicketService.owned_tickets(passenger.id)
        assert {ticket.id for ticket in owned} == {ticket.id for ticket in tickets}
        for ticket in tickets:
            assert TicketService.validate_qr(ticket.qr_code_payload)["ticket_number"] == ticket.ticket_number
        tickets[0].destination_arrived_at = datetime.now(timezone.utc) - timedelta(minutes=6)
        db.session.commit()
        assert TicketService.display_status(tickets[0]) == "EXPIRED"
        assert all(TicketService.display_status(ticket) == "VALID" for ticket in tickets[1:])
        # Repeated success callbacks reuse the original ticket set.
        PaymentService.simulate(payment.payment_reference, "success")
        assert Ticket.query.count() == 4


@pytest.mark.parametrize("count", [0, -1, 7, "1.5", "bad", True])
def test_group_checkout_rejects_invalid_passenger_counts(app, count):
    with app.app_context():
        bus, stops = payment_setup()
        passenger = User(username="invalid-count", full_name="Invalid Count", password_hash="unused", role="passenger")
        db.session.add(passenger)
        db.session.commit()
        with pytest.raises(PaymentError, match="Passenger count"):
            PaymentService.create_checkout(bus.bus_number, stops[0].id, stops[2].id,
                                          passenger.id, passenger_count=count)
        assert Payment.query.count() == 0


def test_group_booking_api_confirmation_and_individual_history(app, client):
    with app.app_context():
        bus, stops = payment_setup()
        passenger = User(username="group-api", full_name="Group API Passenger", password_hash="unused", role="passenger")
        db.session.add(passenger)
        db.session.commit()
        passenger_id, bus_number = passenger.id, bus.bus_number
        source_id, destination_id = stops[0].id, stops[2].id
    with client.session_transaction() as session:
        session["_user_id"] = str(passenger_id)
        session["_fresh"] = True
    quote = client.post("/api/v1/fare/quote", json={"bus_number": bus_number,
        "source_stop_id": source_id, "destination_stop_id": destination_id, "passenger_count": 4})
    assert quote.status_code == 200
    assert quote.get_json()["fare_per_passenger_paise"] == 1200
    assert quote.get_json()["amount_paise"] == 4800
    checkout = client.post("/api/v1/payments", json={"bus_number": bus_number,
        "source_stop_id": source_id, "destination_stop_id": destination_id, "passenger_count": 4,
        "amount_paise": 1})
    assert checkout.status_code == 201 and checkout.get_json()["amount_paise"] == 4800
    reference = checkout.get_json()["payment_reference"]
    paid = client.post(f"/api/v1/payments/{reference}/simulate", json={"outcome": "success"})
    assert paid.status_code == 200 and len(paid.get_json()["tickets"]) == 4
    confirmation = client.get(f"/passenger/bookings/{reference}")
    assert confirmation.status_code == 200
    html = confirmation.get_data(as_text=True)
    assert html.count("DIGITAL BUS TICKET") == 4
    assert html.count('text-bg-success">VALID') == 4
    history = client.get("/passenger/tickets")
    assert history.status_code == 200
    with app.app_context():
        assert TicketService.owned_tickets(passenger_id).__len__() == 4


@pytest.mark.parametrize("outcome,payment_status", [
    ("failure", "failed"),
    ("cancel", "cancelled"),
])
def test_simulated_failure_and_cancel_never_create_valid_ticket(app, outcome, payment_status):
    with app.app_context():
        bus, stops = payment_setup()
        created = make_payment(bus, stops)
        one = PaymentService.simulate(created["payment_reference"], outcome)
        two = PaymentService.simulate(created["payment_reference"], outcome)
        assert one["payment_status"] == two["payment_status"] == payment_status
        assert "ticket_status" not in one and "ticket_status" not in two
        assert Payment.query.one().ticket is None
        if outcome == "failure":
            with pytest.raises(PaymentError, match="different final result"):
                PaymentService.simulate(created["payment_reference"], "success")
            assert Payment.query.one().ticket is None


def test_razorpay_test_order_is_created_after_pending_records_and_no_secret_is_returned(app, monkeypatch):
    class FakeClient:
        order = None

    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="server-secret")

        class FakeOrders:
            def create(self, data):
                pending = Payment.query.one()
                assert pending.status == "pending" and pending.ticket is None
                assert data["amount"] == pending.amount_paise == 1200
                return {"id": "order_test_123", "amount": data["amount"], "currency": "INR"}

        fake = FakeClient()
        fake.order = FakeOrders()
        monkeypatch.setattr(PaymentService, "_client", classmethod(lambda cls: fake))
        created = make_payment(bus, stops)
        assert created["checkout_mode"] == "razorpay_test"
        assert created["provider_order_id"] == "order_test_123"
        assert created["razorpay_key_id"] == "rzp_test_public"
        assert "server-secret" not in json.dumps(created)
        assert "RAZORPAY_KEY_SECRET" not in created
        assert Payment.query.one().provider_order_id == "order_test_123"


def test_razorpay_signature_fixture_verifies_provider_payment_and_duplicate_callback(app):
    secret = "test-secret"
    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET=secret)
        monkey = pytest.MonkeyPatch()
        class FakeOrders:
            def create(self, data):
                return {"id": "order_test_signed", "amount": data["amount"], "currency": "INR"}
        fake = type("Fake", (), {"order": FakeOrders()})()
        monkey.setattr(PaymentService, "_client", classmethod(lambda cls: fake))
        created = make_payment(bus, stops)
        proof = signed(b"order_test_signed|pay_test_456", secret)
        details = {"id": "pay_test_456", "order_id": "order_test_signed", "amount": 1200,
                   "currency": "INR", "status": "captured"}
        result = PaymentService.verify_callback(created["payment_reference"], "order_test_signed",
            "pay_test_456", proof, provider_payment=details)
        replay = PaymentService.verify_callback(created["payment_reference"], "order_test_signed",
            "pay_test_456", proof, provider_payment=details)
        assert result["payment_status"] == replay["payment_status"] == "paid"
        assert result["ticket_status"] == replay["ticket_status"] == "VALID"
        monkey.undo()


def test_invalid_signature_and_altered_provider_amount_keep_ticket_unpaid(app, monkeypatch):
    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="test-secret")
        class FakeOrders:
            def create(self, data):
                return {"id": "order_test_amount", "amount": data["amount"], "currency": "INR"}
        fake = type("Fake", (), {"order": FakeOrders()})()
        monkeypatch.setattr(PaymentService, "_client", classmethod(lambda cls: fake))
        created = make_payment(bus, stops)
        valid_sig = signed(b"order_test_amount|pay_test_amount", "test-secret")
        with pytest.raises(PaymentError, match="signature"):
            PaymentService.verify_callback(created["payment_reference"], "order_test_amount",
                "pay_test_amount", "not-a-valid-signature", provider_payment={})
        altered = {"order_id": "order_test_amount", "amount": 1, "currency": "INR", "status": "captured"}
        with pytest.raises(PaymentError, match="amount"):
            PaymentService.verify_callback(created["payment_reference"], "order_test_amount",
                "pay_test_amount", valid_sig, provider_payment=altered)
        payment = Payment.query.one()
        assert payment.status == "pending" and payment.ticket is None


def test_authorized_but_uncaptured_provider_payment_does_not_activate_ticket(app, monkeypatch):
    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="test-secret")
        class FakeOrders:
            def create(self, data):
                return {"id": "order_test_auth", "amount": data["amount"], "currency": "INR"}
        fake = type("Fake", (), {"order": FakeOrders()})()
        monkeypatch.setattr(PaymentService, "_client", classmethod(lambda cls: fake))
        created = make_payment(bus, stops)
        signature = signed(b"order_test_auth|pay_authorized", "test-secret")
        details = {"order_id": "order_test_auth", "amount": 1200, "currency": "INR", "status": "authorized"}
        with pytest.raises(PaymentError, match="not captured"):
            PaymentService.verify_callback(created["payment_reference"], "order_test_auth",
                "pay_authorized", signature, provider_payment=details)
        assert Payment.query.one().ticket is None


def test_signed_webhook_retries_are_idempotent_and_invalid_signature_rejected(app, monkeypatch):
    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="test-secret",
                          RAZORPAY_WEBHOOK_SECRET="hook-secret")
        class FakeOrders:
            def create(self, data):
                return {"id": "order_test_hook", "amount": data["amount"], "currency": "INR"}
        fake = type("Fake", (), {"order": FakeOrders()})()
        monkeypatch.setattr(PaymentService, "_client", classmethod(lambda cls: fake))
        created = make_payment(bus, stops)
        event = {"event": "payment.captured", "payload": {"payment": {"entity": {
            "id": "pay_test_hook", "order_id": "order_test_hook", "amount": 1200,
            "currency": "INR", "status": "captured"}}}}
        body = json.dumps(event, separators=(",", ":")).encode()
        signature = signed(body, "hook-secret")
        first = PaymentService.verify_webhook(body, signature)
        retry = PaymentService.verify_webhook(body, signature)
        assert first["payment_status"] == retry["payment_status"] == "paid"
        assert Payment.query.one().ticket.status == "valid"
        with pytest.raises(PaymentError, match="signature"):
            PaymentService.verify_webhook(body, "bad-signature")


def test_signed_failed_webhook_is_idempotent_and_does_not_valid_ticket(app, monkeypatch):
    with app.app_context():
        bus, stops = payment_setup()
        app.config.update(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="test-secret",
                          RAZORPAY_WEBHOOK_SECRET="hook-secret")
        class FakeOrders:
            def create(self, data):
                return {"id": "order_test_failed", "amount": data["amount"], "currency": "INR"}
        monkeypatch.setattr(PaymentService, "_client", classmethod(lambda cls: type("Fake", (), {"order": FakeOrders()})()))
        created = make_payment(bus, stops)
        event = {"event": "payment.failed", "payload": {"payment": {"entity": {
            "id": "pay_failed", "order_id": "order_test_failed", "amount": 1200,
            "currency": "INR", "status": "failed"}}}}
        body = json.dumps(event, separators=(",", ":")).encode()
        signature = signed(body, "hook-secret")
        PaymentService.verify_webhook(body, signature)
        PaymentService.verify_webhook(body, signature)
        payment = Payment.query.one()
        assert payment.status == "failed" and payment.ticket is None


def test_unconfigured_or_live_razorpay_keys_cannot_enable_live_checkout(app):
    with app.app_context():
        app.config.update(RAZORPAY_KEY_ID=None, RAZORPAY_KEY_SECRET=None)
        assert PaymentService.mode() == "simulated"
        app.config.update(RAZORPAY_KEY_ID="rzp_live_dont_use", RAZORPAY_KEY_SECRET="secret")
        with pytest.raises(PaymentError, match="TEST MODE"):
            PaymentService.mode()


def test_payment_api_never_returns_provider_secret_and_pending_ticket_is_not_valid(app, client):
    with app.app_context():
        bus, stops = payment_setup()
        passenger = User(username="api-passenger", full_name="API Passenger", password_hash="unused", role="passenger")
        db.session.add(passenger)
        db.session.commit()
        passenger_id = passenger.id
        bus_number = bus.bus_number
        source_id, destination_id = stops[0].id, stops[1].id
    with client.session_transaction() as session:
        session["_user_id"] = str(passenger_id)
        session["_fresh"] = True
    with app.app_context():
        response = client.post("/api/v1/payments", json={"bus_number": bus_number,
            "source_stop_id": source_id, "destination_stop_id": destination_id,
            "amount": 0.01, "amount_paise": 1})
        data = response.get_json()
        assert response.status_code == 201
        assert data["checkout_mode"] == "simulated" and data["simulated"] is True
        assert data["amount_paise"] == 500
        assert "RAZORPAY_KEY_SECRET" not in data and "server-secret" not in json.dumps(data)
        assert Ticket.query.count() == 0
        assert Payment.query.one().status == "pending"
