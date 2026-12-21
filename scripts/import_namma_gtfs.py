"""Import an offline Namma BMTC-derived GTFS zip into the demo route catalog.

The feed is unofficial and may be incomplete. It contains routes/stops, not
individual fleet registrations. Imported bus rows are clearly marked DEMO.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import math
import secrets
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import create_app
from app.extensions import db
from app.models.bus import Bus
from app.models.route import Route, RouteStop, Stop
from app.services.fare_service import rupees_to_paise


def _read_csv(archive: zipfile.ZipFile, filename: str) -> list[dict[str, str]]:
    try:
        member = next(name for name in archive.namelist() if Path(name).name.lower() == filename.lower())
    except StopIteration:
        raise ValueError(f"GTFS archive is missing {filename}.") from None
    info = archive.getinfo(member)
    if info.file_size > 100_000_000:
        raise ValueError(f"GTFS member {filename} is unexpectedly large.")
    with archive.open(member) as stream:
        text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
        return list(csv.DictReader(text))


def _safe_route_code(value: str, route_id: str) -> str:
    code = (value or route_id).strip()
    if len(code) > 20:
        suffix = hashlib.sha1(route_id.encode("utf-8")).hexdigest()[:5].upper()
        code = f"{code[:14]}-{suffix}"
    return code


def _stop_code(gtfs_stop_id: str) -> str:
    digest = hashlib.sha256(gtfs_stop_id.encode("utf-8")).hexdigest()[:20].upper()
    return f"GTFS-{digest}"


def _distance_km(a: dict, b: dict) -> float:
    try:
        lat1, lon1 = float(a["stop_lat"]), float(a["stop_lon"])
        lat2, lon2 = float(b["stop_lat"]), float(b["stop_lon"])
        if not all(map(math.isfinite, (lat1, lon1, lat2, lon2))):
            return 0.0
        dlat, dlon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
        if not (-90 <= lat1 <= 90 and -90 <= lat2 <= 90
                and -180 <= lon1 <= 180 and -180 <= lon2 <= 180):
            return 0.0
        haversine = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
        return 6371 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, haversine))))
    except (KeyError, TypeError, ValueError):
        return 0.0


def import_gtfs_archive(path: str | Path, app=None) -> dict[str, int]:
    """Import each feed route using its longest listed trip as the stop pattern.

    Existing route rows are left untouched, so this operation never overwrites
    the project's configured 401M route or administrator-edited records.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"GTFS zip not found: {path}")
    app = app or create_app()
    with zipfile.ZipFile(path) as archive, app.app_context():
        routes = _read_csv(archive, "routes.txt")
        stops = {row.get("stop_id", ""): row for row in _read_csv(archive, "stops.txt")}
        trips = _read_csv(archive, "trips.txt")
        stop_times = _read_csv(archive, "stop_times.txt")

        times_by_trip: dict[str, list[dict[str, str]]] = {}
        for row in stop_times:
            times_by_trip.setdefault(row.get("trip_id", ""), []).append(row)
        trips_by_route: dict[str, list[dict[str, str]]] = {}
        for trip in trips:
            trips_by_route.setdefault(trip.get("route_id", ""), []).append(trip)

        # If route short names repeat, qualify them with route_id to keep QR/bus
        # selectors unique while retaining the original feed label.
        short_name_counts: dict[str, int] = {}
        for row in routes:
            name = (row.get("route_short_name") or row.get("route_id") or "").strip()
            short_name_counts[name] = short_name_counts.get(name, 0) + 1

        added_routes = added_stops = added_buses = 0
        for feed_route in routes:
            route_id = (feed_route.get("route_id") or "").strip()
            if not route_id:
                continue
            short_name = (feed_route.get("route_short_name") or route_id).strip()
            if short_name_counts[short_name] > 1:
                route_code = _safe_route_code(f"{short_name}-{route_id}", route_id)
            else:
                route_code = _safe_route_code(short_name, route_id)
            if Route.query.filter_by(route_code=route_code).first():
                continue

            candidates = []
            for trip in trips_by_route.get(route_id, []):
                rows = sorted(times_by_trip.get(trip.get("trip_id", ""), []),
                              key=lambda item: int(item.get("stop_sequence", 0) or 0))
                if len(rows) > len(candidates):
                    candidates = rows
            ordered_stops = [stops[row.get("stop_id", "")] for row in candidates
                             if row.get("stop_id") in stops]
            if len(ordered_stops) < 2:
                continue

            origin = (ordered_stops[0].get("stop_name") or "Origin").strip()[:100]
            destination = (ordered_stops[-1].get("stop_name") or "Destination").strip()[:100]
            route_name = (feed_route.get("route_long_name") or f"BMTC route {short_name}").strip()[:150]
            distances = [0.0]
            for left, right in zip(ordered_stops, ordered_stops[1:]):
                segment = _distance_km(left, right)
                # GTFS coords can be missing or duplicated; preserve monotonicity.
                if segment <= 0:
                    segment = 1.0
                distances.append(distances[-1] + segment)
            route = Route(route_code=route_code, route_name=route_name, origin=origin,
                          destination=destination, total_distance_km=round(distances[-1], 2),
                          is_active=True)
            db.session.add(route)
            db.session.flush()

            cumulative_fare_paise = 0
            for index, stop_info in enumerate(ordered_stops):
                code = _stop_code(stop_info.get("stop_id", ""))
                stop = Stop.query.filter_by(stop_code=code).first()
                if not stop:
                    try:
                        lat, lon = float(stop_info.get("stop_lat", "")), float(stop_info.get("stop_lon", ""))
                    except (TypeError, ValueError):
                        lat = lon = None
                    stop = Stop(stop_code=code, stop_name=(stop_info.get("stop_name") or code)[:120],
                                latitude=lat, longitude=lon, is_active=True)
                    db.session.add(stop)
                    db.session.flush()
                    added_stops += 1
                if index:
                    # Clearly demo-only distance rule; never claim official fare data.
                    cumulative_fare_paise = rupees_to_paise(round(distances[index] * 0.8, 2))
                db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=index + 1,
                                         distance_from_origin_km=round(distances[index], 3),
                                         stage_fare=cumulative_fare_paise / 100,
                                         fare_from_origin_paise=cumulative_fare_paise))

            registration = f"DEMO-GTFS-{hashlib.sha1(route_code.encode()).hexdigest()[:12].upper()}"
            bus = Bus(bus_number=route_code, registration_number=registration,
                      fleet_code=f"GTFS-SAMPLE-{route_id[:30]}", depot="GTFS demo data (not real fleet)",
                      bus_model="Demonstration route service", seating_capacity=42,
                      standing_capacity=20, status="active", current_route_id=route.id,
                      qr_token=secrets.token_urlsafe(32))
            db.session.add(bus)
            added_routes += 1
            added_buses += 1
        db.session.commit()
        return {"routes_added": added_routes, "stops_added": added_stops,
                "demo_bus_services_added": added_buses,
                "routes_already_present": len(routes) - added_routes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import an unofficial Namma BMTC-derived GTFS zip for local demonstration.")
    parser.add_argument("gtfs_zip", help="Path to the downloaded GTFS zip archive")
    args = parser.parse_args()
    result = import_gtfs_archive(args.gtfs_zip)
    print("Imported demo route data (not official fleet or fare data):")
    for key, value in result.items():
        print(f"  {key}: {value}")
