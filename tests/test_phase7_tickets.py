"""Secure Phase 7 ticket issuance, QR validation and owner-scoped history."""
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models.bus import Bus
from app.models.route import RouteStop, Stop
from app.models.ticket import Payment, Ticket
from app.models.user import User
from app.services.payment_service import PaymentService
from app.services.qr_service import QRService, TicketQRError
from app.services.ticket_service import TicketError, TicketService


def setup_journey(name="p7-user"):
    bus = Bus.query.first()
    bus.bus_number = "401M"
    bus.status = "active"
    bus.current_route.is_active = True
    route = bus.current_route
    stops = []
    for sequence, paise in enumerate((0, 500, 1200), 1):
        stop = Stop(stop_code=f"{name}-{sequence}", stop_name=f"{name} Stop {sequence}")
        db.session.add(stop)
        db.session.flush()
        db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=sequence,
                                 fare_from_origin_paise=paise))
        stops.append(stop)
    user = User(username=name, full_name="Passenger", password_hash="unused", role="passenger")
    user.set_password("Password123!")
    db.session.add(user)
    db.session.commit()
    return bus.id, bus.bus_number, route.id, [s.id for s in stops], user.id


def buy(bus_number, stops, user_id, dest=2):
    payment = PaymentService.create_checkout(bus_number, stops[0], stops[dest], user_id)
    return payment, Payment.query.filter_by(payment_reference=payment["payment_reference"]).one()


def test_ticket_issued_only_after_verified_payment_and_has_secure_unique_qr(app):
    with app.app_context():
        _, bus, _, stops, user = setup_journey()
        _, payment = buy(bus, stops, user)
        assert payment.status == "pending" and payment.ticket is None
        PaymentService.simulate(payment.payment_reference, "success")
        ticket = payment.ticket
        assert ticket and ticket.status == "valid"
        assert ticket.passenger_id == user and ticket.qr_token and len(ticket.qr_token) >= 32
        assert QRService.decode(ticket.qr_code_payload) == ticket.qr_token
        assert TicketService.validate_qr(ticket.qr_code_payload)["ticket_status"] == "VALID"
        _, second_payment = buy(bus, stops, user, 1)
        PaymentService.simulate(second_payment.payment_reference, "success")
        assert ticket.ticket_number != second_payment.ticket.ticket_number
        assert ticket.qr_token != second_payment.ticket.qr_token


@pytest.mark.parametrize("payload", ["", "401M", "BMTC-TICKET:guessable", "BMTC-TICKET:" + "x" * 100])
def test_invalid_forged_and_unknown_ticket_qr_rejected(app, payload):
    with app.app_context():
        with pytest.raises(TicketError):
            TicketService.validate_qr(payload)


def test_unpaid_or_failed_payment_cannot_issue_or_validate_ticket(app):
    with app.app_context():
        _, bus, _, stops, user = setup_journey()
        _, pending = buy(bus, stops, user)
        with pytest.raises(TicketError):
            TicketService.issue_for_paid_payment(pending)
        PaymentService.simulate(pending.payment_reference, "failure")
        assert pending.ticket is None
        assert Ticket.query.count() == 0


def test_repeated_validation_is_read_only_valid_and_checks_current_route_and_expiry(app):
    with app.app_context():
        bus_id, bus_number, route_id, stops, user = setup_journey()
        _, payment = buy(bus_number, stops, user)
        PaymentService.simulate(payment.payment_reference, "success")
        ticket = payment.ticket
        first, second = TicketService.validate_qr(ticket.qr_code_payload), TicketService.validate_qr(ticket.qr_code_payload)
        assert first == second and first["ticket_status"] == "VALID"
        assert ticket.status == "valid"  # scanner replays never mutate to a USED state
        ticket.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        ticket.destination_arrived_at = datetime.now(timezone.utc) - timedelta(minutes=6)
        db.session.commit()
        assert TicketService.display_status(ticket) == "EXPIRED"
        with pytest.raises(TicketError, match="expired and cannot be reused"):
            TicketService.validate_qr(ticket.qr_code_payload)
        db.session.get(Bus, bus_id).current_route_id = None
        db.session.commit()
        with pytest.raises(TicketError, match="could not be verified"):
            TicketService.validate_qr(ticket.qr_code_payload)


def test_ticket_history_and_detail_are_owner_scoped_and_display_two_statuses(app, client):
    with app.app_context():
        _, bus, _, stops, owner = setup_journey("owner-p7")
        _, payment = buy(bus, stops, owner)
        PaymentService.simulate(payment.payment_reference, "success")
        ticket_id = payment.ticket.id
        _, expired_payment = buy(bus, stops, owner, dest=1)
        PaymentService.simulate(expired_payment.payment_reference, "success")
        expired_payment.ticket.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        expired_payment.ticket.destination_arrived_at = datetime.now(timezone.utc) - timedelta(minutes=6)
        db.session.commit()
        other = User(username="other-p7", full_name="Other", password_hash="unused", role="passenger")
        other.set_password("Password123!")
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    client.post("/auth/login", data={"identifier": "other-p7", "password": "Password123!"})
    assert client.get(f"/passenger/tickets/{ticket_id}").status_code == 404
    assert b"No paid tickets yet" in client.get("/passenger/tickets").data
    client.get("/auth/logout")
    client.post("/auth/login", data={"identifier": "owner-p7", "password": "Password123!"})
    history = client.get("/passenger/tickets")
    detail = client.get(f"/passenger/tickets/{ticket_id}")
    assert history.status_code == detail.status_code == 200, detail.get_data(as_text=True)
    html = detail.get_data(as_text=True)
    assert "VALID" in html and "text-bg-success" in html
    assert "USED" not in html and "text-bg-secondary" not in html and "text-bg-muted" not in html
    assert "PAID · SIMULATED" in html and "401M" in html
    history_html = history.get_data(as_text=True)
    assert "VALID" in history_html and "text-bg-success" in history_html
    assert "EXPIRED" in history_html and "text-bg-danger" in history_html


def test_ticket_validation_api_is_role_protected_and_uses_server_qr(app, client):
    with app.app_context():
        _, bus, _, stops, user_id = setup_journey("api-p7")
        _, payment = buy(bus, stops, user_id)
        PaymentService.simulate(payment.payment_reference, "success")
        payload = payment.ticket.qr_code_payload
        conductor = User(username="cond-p7", full_name="Conductor", password_hash="unused", role="conductor")
        conductor.set_password("Password123!")
        db.session.add(conductor)
        db.session.commit()
        conductor_id = conductor.id
    assert client.post("/api/v1/tickets/validate", json={"payload": payload}).status_code == 401
    client.post("/auth/login", data={"identifier": "cond-p7", "password": "Password123!"})
    validated = client.post("/api/v1/tickets/validate", json={"payload": payload, "ticket_status": "VALID"})
    assert validated.status_code == 200, validated.get_json()
    assert validated.get_json()["ticket_status"] == "VALID"
    assert client.post("/api/v1/tickets/validate", json={"payload": "malformed"}).status_code == 400

