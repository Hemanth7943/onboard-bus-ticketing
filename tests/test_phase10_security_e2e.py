"""Phase 10 security regression checks and complete journey integration flow."""
from datetime import datetime, timedelta, timezone
import secrets

import pytest

from app.extensions import db
from app.models.bus import Bus, BusLocationEvent
from app.models.route import RouteStop, Stop
from app.models.ticket import Payment
from app.models.user import User
from app.services.expiry_service import ExpiryService
from app.services.payment_service import PaymentService
from app.services.ticket_service import TicketError, TicketService


def seed_phase10_journey(app):
    with app.app_context():
        bus = Bus.query.first()
        bus.bus_number = "401M"
        bus.status = "active"
        bus.current_route.is_active = True
        bus.qr_token = secrets.token_urlsafe(32)
        stops = []
        for sequence, fare in enumerate((0, 450, 1100), start=1):
            stop = Stop(stop_code=f"P10-{sequence}", stop_name=f"Phase 10 Stop {sequence}")
            db.session.add(stop)
            db.session.flush()
            db.session.add(RouteStop(route_id=bus.current_route_id, stop_id=stop.id,
                stop_sequence=sequence, fare_from_origin_paise=fare))
            stops.append(stop)
        passenger = User(username="phase10-passenger", full_name="Phase Ten Passenger", role="passenger")
        passenger.set_password("Phase10Pass!123")
        conductor = User(username="phase10-conductor", full_name="Phase Ten Conductor", role="conductor")
        conductor.set_password("Phase10Pass!123")
        admin = User(username="phase10-admin", full_name="Phase Ten Admin", role="admin")
        admin.set_password("Phase10Pass!123")
        db.session.add_all((passenger, conductor, admin))
        db.session.commit()
        return {
            "bus_number": bus.bus_number,
            "bus_token": bus.qr_token,
            "bus_id": bus.id,
            "route_id": bus.current_route_id,
            "stop_ids": [stop.id for stop in stops],
            "passenger_id": passenger.id,
            "conductor_id": conductor.id,
            "admin_id": admin.id,
        }


def login(client, username):
    response = client.post("/auth/login", data={"identifier": username, "password": "Phase10Pass!123"})
    assert response.status_code == 302 and response.location.endswith(("/passenger/dashboard", "/admin/dashboard")), response.location


def test_end_to_end_passenger_journey_through_expiry_and_history(app):
    refs = seed_phase10_journey(app)
    passenger = app.test_client()
    # Reuse one cookie jar and switch its authenticated principal as the scenario
    # moves from passenger purchase to conductor inspection and admin movement.
    conductor = passenger
    admin = passenger
    login(passenger, "phase10-passenger")

    board = passenger.get(f"/board?token={refs['bus_token']}")
    assert board.status_code == 200 and f'data-token="{refs["bus_token"]}"' in board.get_data(as_text=True)
    lookup = passenger.get(f"/api/v1/bus-qr/{refs['bus_token']}")
    assert lookup.status_code == 200 and lookup.get_json()["bus"]["number"] == "401M"
    assert [row["id"] for row in lookup.get_json()["stops"]] == refs["stop_ids"]

    route_check = passenger.post("/api/v1/route-selection/validate", json={
        "bus_number": "401M", "source_stop_id": refs["stop_ids"][0],
        "destination_stop_id": refs["stop_ids"][2], "route_id": -100,
    })
    assert route_check.status_code == 200
    reverse = passenger.post("/api/v1/route-selection/validate", json={
        "bus_number": "401M", "source_stop_id": refs["stop_ids"][2],
        "destination_stop_id": refs["stop_ids"][0],
    })
    assert reverse.status_code == 400
    foreign = Stop(stop_code="P10-OUT", stop_name="Outside route")
    with app.app_context():
        db.session.add(foreign)
        db.session.commit()
        foreign_id = foreign.id
    bad_stop = passenger.post("/api/v1/fare/quote", json={
        "bus_number": "401M", "source_stop_id": refs["stop_ids"][0], "destination_stop_id": foreign_id,
    })
    assert bad_stop.status_code == 400

    quote = passenger.post("/api/v1/fare/quote", json={
        "bus_number": "401M", "source_stop_id": refs["stop_ids"][0],
        "destination_stop_id": refs["stop_ids"][2], "route_id": -1, "fare_amount": 0.01,
    })
    assert quote.status_code == 200 and quote.get_json()["amount_paise"] == 1100
    assert quote.get_json()["amount_rupees"] == "11.00"
    checkout = passenger.post("/api/v1/payments", json={
        "bus_number": "401M", "source_stop_id": refs["stop_ids"][0],
        "destination_stop_id": refs["stop_ids"][2], "amount_paise": 1,
    })
    assert checkout.status_code == 201 and checkout.get_json()["amount_paise"] == 1100
    payment_ref = checkout.get_json()["payment_reference"]
    paid = passenger.post(f"/api/v1/payments/{payment_ref}/simulate", json={"outcome": "success"})
    assert paid.status_code == 200 and paid.get_json()["simulated"] is True
    assert paid.get_json()["payment_status"] == "paid"
    ticket_number = paid.get_json()["ticket_number"]
    with app.app_context():
        payment = Payment.query.filter_by(payment_reference=payment_ref).one()
        ticket_id, ticket_qr = payment.ticket.id, payment.ticket.qr_code_payload
        assert payment.ticket.fare_amount_paise == 1100

    passenger_ticket = passenger.get(f"/passenger/tickets/{ticket_id}")
    html = passenger_ticket.get_data(as_text=True)
    assert passenger_ticket.status_code == 200 and ticket_number in html
    assert 'text-bg-success">VALID' in html and "EXPIRED" not in html

    conductor.get("/auth/logout")
    login(conductor, "phase10-conductor")
    with app.app_context():
        assert db.session.get(User, refs["conductor_id"]).role == "conductor"
    verified = conductor.post("/api/v1/tickets/validate", json={"payload": ticket_qr})
    assert verified.status_code == 200 and verified.get_json()["ticket_status"] == "VALID", verified.get_data(as_text=True)
    admin.get("/auth/logout")
    login(admin, "phase10-admin")
    advanced = admin.post("/admin/location", data={"steps": "3"}, follow_redirects=True)
    assert advanced.status_code == 200
    with app.app_context():
        ticket = db.session.get(Payment, payment.id).ticket
        arrival = ticket.destination_arrived_at.replace(tzinfo=timezone.utc)
        assert ticket.destination_stop_id == refs["stop_ids"][2]
        assert BusLocationEvent.query.filter_by(bus_id=refs["bus_id"]).count() == 3
        assert ExpiryService.expire_due(now=arrival + timedelta(minutes=4, seconds=59)) == 0
        assert TicketService.display_status(ticket, now=arrival + timedelta(minutes=4, seconds=59)) == "VALID"
        assert ExpiryService.expire_due(now=arrival + timedelta(minutes=5)) == 1
        assert TicketService.display_status(ticket) == "EXPIRED"

    passenger.get("/auth/logout")
    login(passenger, "phase10-conductor")
    expired_scan = conductor.post("/api/v1/tickets/validate", json={"payload": ticket_qr})
    assert expired_scan.status_code == 400
    assert "expired and cannot be reused" in expired_scan.get_json()["message"]
    passenger.get("/auth/logout")
    login(passenger, "phase10-passenger")
    history = passenger.get("/passenger/tickets")
    history_html = history.get_data(as_text=True)
    assert history.status_code == 200 and ticket_number in history_html
    assert 'text-bg-danger">EXPIRED' in history_html and 'text-bg-success">VALID' not in history_html


def test_payment_cancel_and_failure_callbacks_are_owner_scoped(app, client):
    refs = seed_phase10_journey(app)
    other = User(username="phase10-other", full_name="Other Passenger", role="passenger")
    other.set_password("Phase10Pass!123")
    with app.app_context():
        db.session.add(other)
        db.session.commit()
        other_id = other.id
        payment = PaymentService.create_checkout("401M", refs["stop_ids"][0], refs["stop_ids"][1], refs["passenger_id"])
        reference = payment["payment_reference"]

    assert client.post(f"/api/v1/payments/{reference}/cancel").status_code == 401
    login(client, "phase10-other")
    assert client.post(f"/api/v1/payments/{reference}/cancel").status_code == 404
    assert client.post(f"/api/v1/payments/{reference}/failure", json={"reason": "forged"}).status_code == 404
    with app.app_context():
        assert Payment.query.filter_by(payment_reference=reference).one().status == "pending"
    client.get("/auth/logout")
    login(client, "phase10-passenger")
    cancelled = client.post(f"/api/v1/payments/{reference}/cancel")
    assert cancelled.status_code == 200 and cancelled.get_json()["payment_status"] == "cancelled"
    assert other_id != refs["passenger_id"]


def test_failed_ticket_issue_rolls_back_payment_activation(app, monkeypatch):
    refs = seed_phase10_journey(app)
    with app.app_context():
        pending = PaymentService.create_checkout("401M", refs["stop_ids"][0], refs["stop_ids"][1], refs["passenger_id"])
        reference = pending["payment_reference"]

        def fail_issue(_payment):
            raise RuntimeError("simulated database issuance failure")

        monkeypatch.setattr("app.services.ticket_service.TicketService.issue_for_paid_payment", fail_issue)
        with pytest.raises(RuntimeError, match="database issuance failure"):
            PaymentService.simulate(reference, "success")
        db.session.expire_all()
        payment = Payment.query.filter_by(payment_reference=reference).one()
        assert payment.status == "pending" and payment.ticket is None
