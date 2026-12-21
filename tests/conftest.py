"""Pytest test fixtures and application configuration."""

import pytest
from app import create_app
from app.extensions import db
from app.models import BusRoute, Bus, RouteStage


@pytest.fixture
def app():
    """Create and configure an isolated application instance for testing."""
    application = create_app("testing")

    with application.app_context():
        # Setup tables in isolated in-memory SQLite database
        db.create_all()

        # Seed sample BMTC 401M route and demo bus for test consistency
        demo_route = BusRoute(
            route_code="401M",
            route_name="Yeshwantpur TTMC to Kengeri TTMC",
            origin="Yeshwantpur TTMC",
            destination="Kengeri TTMC",
            total_stages=13,
            distance_km=26.5,
            is_active=True,
        )
        db.session.add(demo_route)
        db.session.commit()

        demo_bus = Bus(
            registration_number="KA-01-F-4010",
            fleet_number="BMTC-DEP08-401M",
            depot="Depot-08 (Yeshwantpur)",
            bus_model="BMTC Suvarna / Midi Standard",
            seating_capacity=42,
            standing_capacity=20,
            status="in_service",
            route_id=demo_route.id,
        )
        db.session.add(demo_bus)
        db.session.commit()

        yield application

        # Teardown
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """Test client for simulating HTTP requests."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """CLI runner for testing Flask CLI commands."""
    return app.test_cli_runner()
