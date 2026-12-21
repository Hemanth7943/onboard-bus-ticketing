"""Idempotent database seeding script for On-Board Digital Bus Ticketing System.

Seeds exactly one default demo bus (401M), its route, and clearly labeled sample stops.
Can be executed multiple times without creating duplicate records.
"""

import sys
import json
import argparse
import secrets
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import create_app
from app.extensions import db
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus
from app.services.fare_service import rupees_to_paise

DEFAULT_CONFIG_PATH = BASE_DIR / "data" / "demo_route_config.json"
SAMPLE_ROUTES_PATH = BASE_DIR / "data" / "sample_routes.json"


def load_seed_config(config_path: Path | str | None = None) -> dict:
    """Load configurable route, bus, and stops data from JSON file."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"Seeding configuration file not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def seed_demo_data(app=None, config_path: Path | str | None = None) -> dict:
    """Idempotently seed or update Route, Stops, RouteStops, and exactly one Demo Bus (401M).

    Returns:
        dict: Summary of seeded or updated entity counts.
    """
    if app is None:
        app = create_app()

    config = load_seed_config(config_path)
    route_info = config["route"]
    bus_info = config["demo_bus"]
    stops_info = config["stops"]

    with app.app_context():
        # Ensure database tables exist
        db.create_all()

        # 1. Idempotently Seed / Update Route
        route = Route.query.filter_by(route_code=route_info["route_code"]).first()
        if not route:
            route = Route(
                route_code=route_info["route_code"],
                route_name=route_info["route_name"],
                origin=route_info["origin"],
                destination=route_info["destination"],
                total_distance_km=route_info.get("total_distance_km", 26.5),
                is_active=route_info.get("is_active", True),
            )
            db.session.add(route)
            db.session.flush()
        else:
            route.route_name = route_info["route_name"]
            route.origin = route_info["origin"]
            route.destination = route_info["destination"]
            route.total_distance_km = route_info.get("total_distance_km", route.total_distance_km)
            route.is_active = route_info.get("is_active", route.is_active)
            db.session.flush()

        # 2. Idempotently Seed / Update Stops
        stops_by_code = {}
        for s in stops_info:
            stop_code = s["stop_code"]
            stop = Stop.query.filter_by(stop_code=stop_code).first()
            if not stop:
                stop = Stop(
                    stop_code=stop_code,
                    stop_name=s["stop_name"],
                    latitude=s.get("latitude"),
                    longitude=s.get("longitude"),
                    is_active=True,
                )
                db.session.add(stop)
                db.session.flush()
            else:
                stop.stop_name = s["stop_name"]
                stop.latitude = s.get("latitude", stop.latitude)
                stop.longitude = s.get("longitude", stop.longitude)
                db.session.flush()
            stops_by_code[stop_code] = stop

        # 3. Idempotently Seed / Update RouteStop Junctions
        for s in stops_info:
            stop = stops_by_code[s["stop_code"]]
            route_stop = RouteStop.query.filter_by(
                route_id=route.id,
                stop_id=stop.id,
            ).first()

            if not route_stop:
                # Also check by sequence to avoid uq_route_sequence conflicts
                route_stop = RouteStop.query.filter_by(
                    route_id=route.id,
                    stop_sequence=s["sequence"],
                ).first()

            if not route_stop:
                route_stop = RouteStop(
                    route_id=route.id,
                    stop_id=stop.id,
                    stop_sequence=s["sequence"],
                    distance_from_origin_km=s.get("distance_from_origin_km", 0.0),
                    stage_fare=s.get("stage_fare", 0.0),
                    fare_from_origin_paise=rupees_to_paise(s.get("stage_fare", 0.0)),
                )
                db.session.add(route_stop)
            else:
                route_stop.stop_id = stop.id
                route_stop.stop_sequence = s["sequence"]
                route_stop.distance_from_origin_km = s.get("distance_from_origin_km", route_stop.distance_from_origin_km)
                route_stop.stage_fare = s.get("stage_fare", route_stop.stage_fare)
                # Keep administrator-managed fares across subsequent idempotent demo seeds.
                if route_stop.fare_from_origin_paise is None:
                    route_stop.fare_from_origin_paise = rupees_to_paise(s.get("stage_fare", route_stop.stage_fare))

        db.session.flush()

        # 4. Idempotently Seed / Update Exactly One Default Demo Bus: 401M
        demo_bus = Bus.query.filter_by(bus_number=bus_info["bus_number"]).first()
        if not demo_bus:
            demo_bus = Bus.query.filter_by(registration_number=bus_info["registration_number"]).first()

        if not demo_bus:
            demo_bus = Bus(
                bus_number=bus_info["bus_number"],
                registration_number=bus_info["registration_number"],
                fleet_code=bus_info.get("fleet_code"),
                depot=bus_info.get("depot", "Sample Depot"),
                bus_model=bus_info.get("bus_model", "Sample Midi Transit"),
                seating_capacity=bus_info.get("seating_capacity", 42),
                standing_capacity=bus_info.get("standing_capacity", 20),
                status=bus_info.get("status", "active"),
                current_route_id=route.id,
            )
            db.session.add(demo_bus)
        else:
            demo_bus.bus_number = bus_info["bus_number"]
            demo_bus.registration_number = bus_info["registration_number"]
            demo_bus.fleet_code = bus_info.get("fleet_code", demo_bus.fleet_code)
            demo_bus.depot = bus_info.get("depot", demo_bus.depot)
            demo_bus.bus_model = bus_info.get("bus_model", demo_bus.bus_model)
            demo_bus.seating_capacity = bus_info.get("seating_capacity", demo_bus.seating_capacity)
            demo_bus.standing_capacity = bus_info.get("standing_capacity", demo_bus.standing_capacity)
            demo_bus.status = bus_info.get("status", demo_bus.status)
            demo_bus.current_route_id = route.id

        if not demo_bus.qr_token:
            demo_bus.qr_token = secrets.token_urlsafe(32)

        # Add small, explicitly illustrative route examples without overwriting any
        # administrator-managed route data or existing records.
        sample_routes = json.loads(SAMPLE_ROUTES_PATH.read_text(encoding="utf-8")).get("routes", [])
        sample_routes_added = 0
        for sample in sample_routes:
            info = sample["route"]
            if Route.query.filter_by(route_code=info["route_code"]).first():
                continue
            route = Route(**info)
            db.session.add(route)
            db.session.flush()
            for stop_info in sample["stops"]:
                stop = Stop.query.filter_by(stop_code=stop_info["stop_code"]).first()
                if not stop:
                    stop = Stop(stop_code=stop_info["stop_code"], stop_name=stop_info["stop_name"],
                                latitude=stop_info.get("latitude"), longitude=stop_info.get("longitude"),
                                is_active=True)
                    db.session.add(stop)
                    db.session.flush()
                db.session.add(RouteStop(
                    route_id=route.id, stop_id=stop.id, stop_sequence=stop_info["sequence"],
                    distance_from_origin_km=stop_info.get("distance_from_origin_km", 0.0),
                    stage_fare=stop_info.get("stage_fare", 0.0),
                    fare_from_origin_paise=rupees_to_paise(stop_info.get("stage_fare", 0.0)),
                ))
            bus_info = sample["bus"]
            bus = Bus.query.filter_by(bus_number=info["route_code"]).first()
            if not bus:
                bus = Bus(
                    bus_number=info["route_code"],
                    registration_number=bus_info["registration_number"],
                    fleet_code=bus_info.get("fleet_code"), depot=bus_info.get("depot", "Sample depot"),
                    bus_model=bus_info.get("bus_model", "Demonstration service"),
                    seating_capacity=bus_info.get("seating_capacity", 42),
                    standing_capacity=bus_info.get("standing_capacity", 20),
                    status=bus_info.get("status", "active"), current_route_id=route.id,
                    qr_token=secrets.token_urlsafe(32),
                )
                db.session.add(bus)
            sample_routes_added += 1

        db.session.commit()

        summary = {
            "status": "success",
            "route_code": route_info["route_code"],
            "route_name": route_info["route_name"],
            "demo_bus": demo_bus.bus_number,
            "registration": demo_bus.registration_number,
            "stops_seeded": len(stops_info),
            "total_routes": Route.query.count(),
            "total_buses": Bus.query.count(),
            "total_stops": Stop.query.count(),
            "sample_routes_added": sample_routes_added,
        }
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo BMTC 401M transit data.")
    parser.add_argument("--config", help="Path to custom JSON route configuration file")
    parser.add_argument("--env", default="development", help="Environment configuration to use")
    args = parser.parse_args()

    app_instance = create_app(args.env)
    print("=" * 70)
    print(" SEEDING DEMO DATA: BMTC ROUTE 401M (SAMPLE PROTOTYPE)")
    print("=" * 70)

    try:
        results = seed_demo_data(app=app_instance, config_path=args.config)
        print("Seeding completed successfully!")
        print(f" Route     : {results['route_code']} - {results['route_name']}")
        print(f" Sample routes added: {results['sample_routes_added']}")
        print(f" Demo Bus  : {results['demo_bus']} ({results['registration']})")
        print(f" Stops     : {results['stops_seeded']} sample stops configured")
        print(f" DB Totals : Buses={results['total_buses']}, Routes={results['total_routes']}, Stops={results['total_stops']}")
        print("=" * 70)
    except Exception as exc:
        print(f"Error during seeding: {exc}", file=sys.stderr)
        sys.exit(1)
