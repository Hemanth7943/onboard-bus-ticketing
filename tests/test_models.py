"""Tests for SQLAlchemy domain models (User, BusRoute, Bus, RouteStage)."""

from app.models import User, BusRoute, Bus, RouteStage
from app.extensions import db


def test_user_password_hashing_and_verification(app):
    """Verify password hashing security and verification."""
    user = User(
        username="conductor_ramesh",
        email="ramesh@bmtc.karnataka.gov.in",
        full_name="Ramesh Kumar",
        role="conductor",
    )
    user.set_password("SecureConductorPass!123")

    assert user.password_hash is not None
    assert user.password_hash != "SecureConductorPass!123"
    assert user.check_password("SecureConductorPass!123") is True
    assert user.check_password("WrongPassword") is False
    assert user.is_active is True


def test_bus_route_and_bus_relationship(app):
    """Verify BusRoute and Bus relational linkage and serialization."""
    route = BusRoute(
        route_code="401M-TEST",
        route_name="Yeshwantpur to Kengeri Test",
        origin="Yeshwantpur",
        destination="Kengeri",
        distance_km=26.5,
    )
    db.session.add(route)
    db.session.commit()

    bus = Bus(
        registration_number="KA-01-F-9999",
        fleet_number="BMTC-TEST-01",
        bus_model="BMTC Standard",
        seating_capacity=45,
        route_id=route.id,
    )
    db.session.add(bus)
    db.session.commit()

    # Query back through relationship
    fetched_bus = Bus.query.filter_by(registration_number="KA-01-F-9999").first()
    assert fetched_bus is not None
    assert fetched_bus.route.route_code == "401M-TEST"

    # Verify BaseModel serialization
    bus_dict = fetched_bus.to_dict()
    assert bus_dict["registration_number"] == "KA-01-F-9999"
    assert "created_at" in bus_dict
    assert "updated_at" in bus_dict
