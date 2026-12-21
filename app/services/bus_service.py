"""Service layer handling Bus and Route operations for BMTC 401M demo deployment."""

import json
from pathlib import Path
from flask import current_app
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus, BusLocationEvent
from app.extensions import db

CONFIG_FILE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "demo_route_config.json"


def load_route_config() -> dict:
    """Load configurable route and stop definitions from JSON file."""
    if CONFIG_FILE_PATH.exists():
        try:
            with open(CONFIG_FILE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    # Built-in fallback with explicitly labeled sample data
    return {
        "route": {
            "route_code": "401M",
            "route_name": "Sample Route 401M (College Prototype Pilot)",
            "origin": "Sample Stop 01 - Yeshwantpur Station",
            "destination": "Sample Stop 07 - Kengeri Terminal",
            "total_distance_km": 26.5,
            "is_active": True,
        },
        "demo_bus": {
            "bus_number": "401M",
            "registration_number": "KA-01-F-4010",
            "fleet_code": "BMTC-SAMPLE-DEP08-401M",
            "depot": "Sample BMTC Depot-08",
            "bus_model": "Sample Midi Transit",
            "seating_capacity": 42,
            "standing_capacity": 20,
            "status": "active",
        },
        "stops": [
            {
                "sequence": 1,
                "stop_code": "SMP-YPR-01",
                "stop_name": "Sample Stop 01 - Yeshwantpur Station",
                "distance_from_origin_km": 0.0,
                "stage_fare": 0.0,
            },
            {
                "sequence": 2,
                "stop_code": "SMP-GTP-02",
                "stop_name": "Sample Stop 02 - Goraguntepalya Jn",
                "distance_from_origin_km": 2.8,
                "stage_fare": 6.0,
            },
            {
                "sequence": 3,
                "stop_code": "SMP-JLH-03",
                "stop_name": "Sample Stop 03 - Jalahalli Cross",
                "distance_from_origin_km": 5.4,
                "stage_fare": 12.0,
            },
            {
                "sequence": 4,
                "stop_code": "SMP-PNY-04",
                "stop_name": "Sample Stop 04 - Peenya Industrial",
                "distance_from_origin_km": 8.0,
                "stage_fare": 16.0,
            },
            {
                "sequence": 5,
                "stop_code": "SMP-NGS-05",
                "stop_name": "Sample Stop 05 - Nagasandra Metro",
                "distance_from_origin_km": 11.5,
                "stage_fare": 20.0,
            },
            {
                "sequence": 6,
                "stop_code": "SMP-NGB-06",
                "stop_name": "Sample Stop 06 - Nagarabhavi Circle",
                "distance_from_origin_km": 18.0,
                "stage_fare": 25.0,
            },
            {
                "sequence": 7,
                "stop_code": "SMP-KNG-07",
                "stop_name": "Sample Stop 07 - Kengeri Terminal",
                "distance_from_origin_km": 26.5,
                "stage_fare": 30.0,
            },
        ],
    }


class BusService:
    """Service encapsulating business logic for BMTC 401M fleet and route."""

    @classmethod
    def get_route_details(cls, route_code: str = "401M") -> dict:
        """Fetch route details from database or configurable file."""
        try:
            db_route = Route.query.filter_by(route_code=route_code).first()
            if db_route:
                return {
                    "id": db_route.id,
                    "route_code": db_route.route_code,
                    "route_name": db_route.route_name,
                    "origin": db_route.origin,
                    "destination": db_route.destination,
                    "total_distance_km": db_route.total_distance_km,
                    "total_stages": len(db_route.route_stops),
                    "is_active": db_route.is_active,
                }
        except Exception:
            pass

        cfg = load_route_config()
        r = cfg.get("route", {})
        r["total_stages"] = len(cfg.get("stops", []))
        return r

    @classmethod
    def get_stages(cls, route_code: str = "401M") -> list[dict]:
        """Fetch ordered stages/stops for route from database or configurable file."""
        try:
            route_stops = (
                RouteStop.query.join(Route)
                .filter(Route.route_code == route_code)
                .order_by(RouteStop.stop_sequence)
                .all()
            )
            if route_stops:
                return [
                    {
                        "order": rs.stop_sequence,
                        "sequence": rs.stop_sequence,
                        "stop_code": rs.stop.stop_code,
                        "name": rs.stop.stop_name,
                        "stop_name": rs.stop.stop_name,
                        "distance_km": rs.distance_from_origin_km,
                        "fare": rs.stage_fare,
                        "base_fare": rs.stage_fare,
                        "fare_from_origin_paise": rs.fare_from_origin_paise,
                    }
                    for rs in route_stops
                ]
        except Exception:
            pass

        cfg = load_route_config()
        stops = []
        for s in cfg.get("stops", []):
            stops.append({
                "order": s.get("sequence", 1),
                "sequence": s.get("sequence", 1),
                "stop_code": s.get("stop_code", ""),
                "name": s.get("stop_name", ""),
                "stop_name": s.get("stop_name", ""),
                "distance_km": s.get("distance_from_origin_km", 0.0),
                "fare": s.get("stage_fare", 0.0),
                "base_fare": s.get("stage_fare", 0.0),
                "fare_from_origin_paise": round(float(s.get("stage_fare", 0.0)) * 100),
            })
        return stops

    @classmethod
    def get_demo_bus(cls, bus_number: str = "401M") -> dict:
        """Fetch demo bus hardware and metadata from database or configuration."""
        try:
            db_bus = Bus.query.filter_by(bus_number=bus_number).first()
            if not db_bus:
                db_bus = Bus.query.filter_by(registration_number="KA-01-F-4010").first()
            if db_bus:
                return {
                    "id": db_bus.id,
                    "bus_number": db_bus.bus_number,
                    "registration": db_bus.registration_number,
                    "registration_number": db_bus.registration_number,
                    "fleet_code": db_bus.fleet_code,
                    "depot": db_bus.depot,
                    "type": db_bus.bus_model,
                    "bus_model": db_bus.bus_model,
                    "capacity": db_bus.seating_capacity,
                    "seating_capacity": db_bus.seating_capacity,
                    "standing_capacity": db_bus.standing_capacity,
                    "status": db_bus.status,
                    "current_route_id": db_bus.current_route_id,
                }
        except Exception:
            pass

        cfg = load_route_config()
        bus_cfg = cfg.get("demo_bus", {})
        bus_cfg["registration"] = bus_cfg.get("registration_number", "KA-01-F-4010")
        bus_cfg["capacity"] = bus_cfg.get("seating_capacity", 42)
        bus_cfg["type"] = bus_cfg.get("bus_model", "Sample Midi Transit")
        return bus_cfg
