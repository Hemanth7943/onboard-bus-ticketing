"""Tests for idempotent demo data seeding script."""

import json
from pathlib import Path
from seed_demo_data import seed_demo_data
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus


def test_seed_demo_data_idempotency_run_twice(app):
    """Run the seed script twice and confirm that it does not create duplicate records."""
    # First execution
    summary1 = seed_demo_data(app=app)
    assert summary1["status"] == "success"
    assert summary1["total_routes"] == 6
    assert summary1["total_buses"] == 6
    assert summary1["stops_seeded"] == 7

    buses_after_first = Bus.query.count()
    routes_after_first = Route.query.count()
    stops_after_first = Stop.query.count()
    route_stops_after_first = RouteStop.query.count()

    # Second execution
    summary2 = seed_demo_data(app=app)
    assert summary2["status"] == "success"

    # Confirm exactly identical counts (no duplicates created)
    assert Bus.query.count() == buses_after_first == summary1["total_buses"]
    assert Route.query.count() == routes_after_first == summary1["total_routes"]
    assert Stop.query.count() == stops_after_first == summary1["total_stops"]
    assert RouteStop.query.count() == route_stops_after_first


def test_seed_creates_default_bus_and_five_sample_services(app):
    """Confirm seeding creates the default 401M and documented sample services."""
    seed_demo_data(app=app)

    buses = Bus.query.all()
    assert len(buses) == 6
    demo_bus = next(bus for bus in buses if bus.bus_number == "401M")
    assert demo_bus.bus_number == "401M"
    assert demo_bus.registration_number == "KA-01-F-4010"
    assert demo_bus.status == "active"
    assert demo_bus.current_route is not None
    assert demo_bus.current_route.route_code == "401M"


def test_seed_data_labels_all_sample_stops_transparently(app):
    """Verify stops and routes are clearly labeled with 'Sample' to avoid inventing official data."""
    seed_demo_data(app=app)

    route = Route.query.filter_by(route_code="401M").first()
    assert route is not None
    assert "Sample" in route.route_name

    stops = Stop.query.all()
    assert len(stops) >= 5
    for s in stops:
        # Sample route stops retain realistic-looking labels, so the stable SMP-
        # code is the explicit marker that these are demonstration records.
        assert s.stop_code.startswith("SMP-")


def test_seed_data_is_configurable_via_custom_config(app, tmp_path):
    """Verify route names, stop sequences, and fares are configurable via custom JSON."""
    custom_config = {
        "route": {
            "route_code": "CUSTOM-401M",
            "route_name": "Sample Configurable Route 401M",
            "origin": "Sample Custom Origin",
            "destination": "Sample Custom Destination",
            "total_distance_km": 15.0,
            "is_active": True,
        },
        "demo_bus": {
            "bus_number": "CUSTOM-401M",
            "registration_number": "KA-01-F-9876",
            "fleet_code": "CUSTOM-DEPOT",
            "depot": "Sample Custom Depot",
            "bus_model": "Custom Prototype EV",
            "seating_capacity": 30,
            "standing_capacity": 15,
            "status": "active",
        },
        "stops": [
            {
                "sequence": 1,
                "stop_code": "SMP-CUST-01",
                "stop_name": "Sample Custom Stop 1",
                "distance_from_origin_km": 0.0,
                "stage_fare": 0.0,
            },
            {
                "sequence": 2,
                "stop_code": "SMP-CUST-02",
                "stop_name": "Sample Custom Stop 2",
                "distance_from_origin_km": 7.5,
                "stage_fare": 14.0,
            },
            {
                "sequence": 3,
                "stop_code": "SMP-CUST-03",
                "stop_name": "Sample Custom Stop 3",
                "distance_from_origin_km": 15.0,
                "stage_fare": 25.0,
            },
        ],
    }

    config_file = tmp_path / "custom_route.json"
    config_file.write_text(json.dumps(custom_config), encoding="utf-8")

    summary = seed_demo_data(app=app, config_path=config_file)
    assert summary["route_code"] == "CUSTOM-401M"
    assert summary["stops_seeded"] == 3

    route = Route.query.filter_by(route_code="CUSTOM-401M").first()
    assert route is not None
    assert route.total_distance_km == 15.0

    stages = RouteStop.query.filter_by(route_id=route.id).order_by(RouteStop.stop_sequence).all()
    assert len(stages) == 3
    assert stages[1].stage_fare == 14.0
    assert stages[2].stage_fare == 25.0
