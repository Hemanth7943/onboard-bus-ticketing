"""Phase 8 reproducible bus movement and arrival-based ticket expiry tests."""
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models.bus import Bus, BusLocationEvent
from app.models.route import Route, RouteStop, Stop
from app.models.ticket import Payment, Ticket
from app.models.user import User
from app.services.expiry_service import ExpiryService
from app.services.location_service import LocationError, LocationService
from app.services.payment_service import PaymentService
from config import TestingConfig
from flask_migrate import upgrade
from sqlalchemy import inspect


def seeded_bus_and_stops(prefix="p8"):
    route = Route(route_code=f"{prefix}-route", route_name="Test Route", origin="Origin",
                  destination="Terminal", is_active=True)
    db.session.add(route)
    db.session.flush()
    stops = []
    for seq in range(1, 5):
        stop = Stop(stop_code=f"{prefix}-{seq}", stop_name=f"{prefix} Stop {seq}",
                    latitude=12.0 + seq * 0.001, longitude=77.0 + seq * 0.001)
        db.session.add(stop)
        db.session.flush()
        db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=seq,
                                 fare_from_origin_paise=(seq - 1) * 500))
        stops.append(stop)
    bus = Bus(bus_number="401M", registration_number=f"KA-P8-{prefix}",
              status="active", current_route_id=route.id)
    db.session.add(bus)
    db.session.commit()
    return bus, route, stops


def paid_ticket(bus, stops, suffix, destination=2):
    user = User(username=f"p8-{suffix}", full_name="P8 Passenger", password_hash="unused", role="passenger")
    db.session.add(user)
    db.session.commit()
    checkout = PaymentService.create_checkout("401M", stops[0].id, stops[destination].id, user.id)
    PaymentService.simulate(checkout["payment_reference"], "success")
    return Payment.query.filter_by(payment_reference=checkout["payment_reference"]).one().ticket


def test_simulated_movement_follows_ordered_route_and_persists_events(app):
    with app.app_context():
        bus, _, stops = seeded_bus_and_stops("movement")
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = LocationService.advance_simulated(steps=2, now=now)
        assert [e["stop_id"] for e in first["events"]] == [stops[0].id, stops[1].id]
        assert BusLocationEvent.query.count() == 2
        with pytest.raises(LocationError, match="stale or repeated"):
            LocationService.advance_simulated(steps=1, now=now)
        later = LocationService.advance_simulated(steps=1, now=now + timedelta(minutes=1))
        assert later["events"][0]["stop_id"] == stops[2].id
        assert later["events"][0]["event_type"] == "simulated_stop_arrival"


def test_destination_arrival_starts_grace_and_expires_at_five_minutes(app):
    with app.app_context():
        _, _, stops = seeded_bus_and_stops("grace")
        ticket = paid_ticket(Bus.query.filter_by(bus_number="401M").one(), stops, "grace", destination=2)
        start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        LocationService.advance_simulated(1, now=start)
        LocationService.advance_simulated(1, now=start + timedelta(seconds=1))
        assert ticket.destination_arrived_at is None  # unrelated earlier stop
        assert TicketServiceStatus(ticket, start + timedelta(minutes=4, seconds=59)) == "VALID"
        LocationService.advance_simulated(1, now=start + timedelta(seconds=2))
        assert ticket.destination_arrived_at.replace(tzinfo=timezone.utc) == start + timedelta(seconds=2)
        assert ticket.expires_at.replace(tzinfo=timezone.utc) == start + timedelta(minutes=5, seconds=2)
        assert ExpiryService.expire_due(now=start + timedelta(minutes=5, seconds=1)) == 0
        assert TicketServiceStatus(ticket, start + timedelta(minutes=5, seconds=1)) == "VALID"
        assert ExpiryService.expire_due(now=start + timedelta(minutes=5, seconds=2)) == 1
        assert TicketServiceStatus(ticket, start + timedelta(minutes=5, seconds=2)) == "EXPIRED"


def TicketServiceStatus(ticket, now=None):
    from app.services.ticket_service import TicketService
    return TicketService.display_status(ticket, now=now)


def test_multiple_destinations_expire_only_after_each_bus_arrival(app):
    with app.app_context():
        _, _, stops = seeded_bus_and_stops("multi")
        bus = Bus.query.filter_by(bus_number="401M").one()
        near = paid_ticket(bus, stops, "near", destination=1)
        far = paid_ticket(bus, stops, "far", destination=3)
        start = datetime(2026, 1, 2, tzinfo=timezone.utc)
        LocationService.advance_simulated(1, now=start)
        LocationService.advance_simulated(1, now=start + timedelta(minutes=1))
        assert near.destination_arrived_at and far.destination_arrived_at is None
        assert TicketServiceStatus(near, start + timedelta(minutes=1)) == TicketServiceStatus(far, start + timedelta(minutes=1)) == "VALID"
        LocationService.advance_simulated(2, now=start + timedelta(minutes=2))
        assert far.destination_arrived_at is not None
        ExpiryService.expire_due(now=start + timedelta(minutes=7))
        assert TicketServiceStatus(near, start + timedelta(minutes=7)) == "EXPIRED"
        assert TicketServiceStatus(far, start + timedelta(minutes=7)) == "VALID"


def test_live_gps_detects_only_near_configured_stop_and_rejects_repeats(app):
    with app.app_context():
        _, _, stops = seeded_bus_and_stops("gps")
        app.config.update(BUS_LOCATION_MODE="LIVE", BUS_STOP_DISTANCE_THRESHOLD_METERS=50)
        now = datetime(2026, 1, 3, tzinfo=timezone.utc)
        ping = LocationService.record_live_location("401M", 11.999, 76.999, now=now)
        assert ping["event_type"] == "gps_ping" and not ping["destination_detection"]
        arrived = LocationService.record_live_location("401M", stops[1].latitude, stops[1].longitude,
                                                        now=now + timedelta(seconds=60))
        assert arrived["event_type"] == "stop_arrival" and arrived["stop_id"] == stops[1].id
        with pytest.raises(LocationError, match="Repeated|stale"):
            LocationService.record_live_location("401M", stops[1].latitude, stops[1].longitude,
                                                  now=now + timedelta(seconds=120))
        with pytest.raises(LocationError, match="invalid"):
            LocationService.record_live_location("401M", None, None, now=now + timedelta(seconds=2))


def test_passenger_phone_location_cannot_submit_as_bus_location(app, client):
    with app.app_context():
        bus, _, stops = seeded_bus_and_stops("phone")
        passenger = User(username="phone-passenger", full_name="Phone user", role="passenger")
        passenger.set_password("Password123!")
        db.session.add(passenger)
        db.session.commit()
        app.config["BUS_LOCATION_MODE"] = "LIVE"
        latitude, longitude = stops[0].latitude, stops[0].longitude
    client.post("/auth/login", data={"identifier": "phone-passenger", "password": "Password123!"})
    response = client.post("/api/v1/location/live", json={"bus_number": "401M",
        "latitude": latitude, "longitude": longitude})
    assert response.status_code == 403


def test_admin_location_page_advances_simulation_and_live_updates_reject_implausible_speed(app, client):
    with app.app_context():
        _, _, stops = seeded_bus_and_stops("admin-control")
        admin = User(username="p8-admin", full_name="Admin", role="admin")
        admin.set_password("Password123!")
        db.session.add(admin)
        db.session.commit()
        app.config["BUS_LOCATION_MODE"] = "SIMULATED"
    client.post("/auth/login", data={"identifier": "p8-admin", "password": "Password123!"})
    assert client.get("/admin/location").status_code == 200
    advanced = client.post("/admin/location", data={"steps": "1"}, follow_redirects=True)
    with app.app_context():
        assert advanced.status_code == 200 and BusLocationEvent.query.count() == 1
        app.config.update(BUS_LOCATION_MODE="LIVE", BUS_MAX_LOCATION_SPEED_KMH=80)
        with pytest.raises(LocationError, match="speed limit"):
            LocationService.record_live_location("401M", -30, 150, speed_kmh=5,
                now=datetime.now(timezone.utc) + timedelta(days=1))


def test_movement_mode_recovery_and_application_restart_persistence(tmp_path):
    class PersistentConfig(TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'persist.db').as_posix()}"
        BUS_LOCATION_MODE = "SIMULATED"

    first_app = create_app(PersistentConfig)
    with first_app.app_context():
        db.create_all()
        bus, route, stops = seeded_bus_and_stops("restart")
        ticket = paid_ticket(bus, stops, "restart", destination=1)
        start = datetime(2026, 1, 4, tzinfo=timezone.utc)
        result = LocationService.advance_simulated(steps=1, now=start)
        stop_one = result["events"][0]["stop_id"]
        assert stop_one == stops[0].id
        app_data = (bus.id, route.id, [stop.id for stop in stops], ticket.id)
        db.session.remove()
    second_app = create_app(PersistentConfig)
    with second_app.app_context():
        bus_id, _, stop_ids, ticket_id = app_data
        next_event = LocationService.advance_simulated(steps=1, now=datetime(2026, 1, 4, 0, 1, tzinfo=timezone.utc))
        assert next_event["events"][0]["stop_id"] == stop_ids[1]
        assert BusLocationEvent.query.filter_by(bus_id=bus_id).count() == 2
        assert db.session.get(Ticket, ticket_id).destination_arrived_at is not None
        ExpiryService.expire_due(now=datetime(2026, 1, 4, 0, 6, tzinfo=timezone.utc))
        assert db.session.get(Ticket, ticket_id).status == "expired"
        second_app.config["BUS_LOCATION_MODE"] = "LIVE"
        with pytest.raises(LocationError, match="disabled"):
            LocationService.advance_simulated(steps=1)


def test_all_schema_migrations_upgrade_on_sqlite(tmp_path):
    class MigrationConfig(TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'migrations.db').as_posix()}"

    migration_app = create_app(MigrationConfig)
    with migration_app.app_context():
        upgrade(directory="migrations")
        inspector = inspect(db.engine)
        assert "destination_arrived_at" in {c["name"] for c in inspector.get_columns("tickets")}
        payment_columns = {c["name"] for c in inspector.get_columns("payments")}
        assert {"passenger_id", "bus_id", "route_id", "source_stop_id", "destination_stop_id"} <= payment_columns

