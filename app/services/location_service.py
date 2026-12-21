"""Bus location ingestion and reproducible route-stop simulation."""
from datetime import datetime, timezone, timedelta
from math import asin, cos, radians, sin, sqrt

from flask import current_app
from sqlalchemy import or_
from app.extensions import db
from app.models.bus import Bus, BusLocationEvent
from app.models.route import RouteStop
from app.models.ticket import Payment, Ticket
from app.services.expiry_service import ExpiryService


class LocationError(ValueError):
    pass


class LocationService:
    MODES = {"LIVE", "SIMULATED"}

    @staticmethod
    def mode():
        mode = str(current_app.config.get("BUS_LOCATION_MODE", "SIMULATED")).upper()
        if mode not in LocationService.MODES:
            raise LocationError("Bus location mode must be LIVE or SIMULATED.")
        return mode

    @staticmethod
    def _distance_m(lat1, lon1, lat2, lon2):
        earth_radius = 6_371_000
        dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
        a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
        return 2 * earth_radius * asin(sqrt(a))

    @classmethod
    def _route_stops(cls, bus):
        if (not bus
                or bus.status.lower() not in {"active", "in_service", "in-service"}
                or not bus.current_route_id or not bus.current_route or not bus.current_route.is_active):
            raise LocationError("This bus has no active assigned route.")
        rows = (RouteStop.query.filter_by(route_id=bus.current_route_id)
                .join(RouteStop.stop).filter_by(is_active=True)
                .order_by(RouteStop.stop_sequence).all())
        if not rows:
            raise LocationError("The assigned route has no active stops.")
        return rows

    @classmethod
    def _latest(cls, bus_id):
        return (BusLocationEvent.query.filter_by(bus_id=bus_id)
                .order_by(BusLocationEvent.timestamp.desc(), BusLocationEvent.id.desc()).first())

    @classmethod
    def _record(cls, bus, stop, event_type, *, lat=None, lon=None, speed=None, now=None):
        now = now or datetime.now(timezone.utc)
        latest = cls._latest(bus.id)
        if latest:
            previous = latest.timestamp.replace(tzinfo=timezone.utc) if latest.timestamp.tzinfo is None else latest.timestamp
            candidate = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now
            if candidate <= previous:
                raise LocationError("Location event is stale or repeated.")
            repeated = (latest.current_stop_id == (stop.id if stop else None)
                        and latest.event_type == event_type
                        and (event_type != "gps_ping" or (latest.latitude == lat and latest.longitude == lon)))
            if repeated:
                raise LocationError("Repeated location event was ignored.")
        event = BusLocationEvent(bus_id=bus.id, route_id=bus.current_route_id,
                                 current_stop_id=stop.id if stop else None,
                                 latitude=lat, longitude=lon, speed_kmh=speed,
                                 event_type=event_type, timestamp=now)
        db.session.add(event)
        db.session.flush()
        if event_type in {"stop_arrival", "simulated_stop_arrival"} and stop:
            cls._confirm_destination_arrivals(bus, stop, now)
        return event

    @classmethod
    def _confirm_destination_arrivals(cls, bus, stop, when):
        # Match all tickets on a paid booking through Ticket.payment_id. The
        # legacy Payment.ticket_id link points only at the first ticket in a
        # multi-passenger booking, so include it for older records as well.
        paid_journeys = Payment.query.filter(
            Payment.status == "paid",
            Payment.bus_id == bus.id,
            Payment.route_id == bus.current_route_id,
            Payment.destination_stop_id == stop.id,
        )
        paid_payment_ids = paid_journeys.with_entities(Payment.id)
        legacy_ticket_ids = paid_journeys.with_entities(Payment.ticket_id)
        tickets = Ticket.query.filter(
            Ticket.bus_id == bus.id,
            Ticket.route_id == bus.current_route_id,
            Ticket.destination_stop_id == stop.id,
            Ticket.destination_arrived_at.is_(None),
            Ticket.status != "expired",
            or_(Ticket.payment_id.in_(paid_payment_ids), Ticket.id.in_(legacy_ticket_ids)),
        ).all()
        for ticket in tickets:
            ticket.destination_arrived_at = when.replace(tzinfo=None)
            ExpiryService.process_ticket(ticket, when)

    @classmethod
    def advance_simulated(cls, steps=1, now=None, bus_number="401M"):
        """Advance the demo bus deterministically by configured route sequence."""
        if cls.mode() != "SIMULATED":
            raise LocationError("Simulated movement is disabled while location mode is LIVE.")
        try:
            steps = int(steps)
        except (TypeError, ValueError):
            raise LocationError("Movement steps must be a positive integer.") from None
        if steps < 1 or steps > 20:
            raise LocationError("Choose between 1 and 20 movement steps.")
        bus = Bus.query.filter_by(bus_number=bus_number).first()
        rows = cls._route_stops(bus)
        latest = cls._latest(bus.id)
        current_sequence = 0
        if latest and latest.current_stop_id:
            current = next((rs for rs in rows if rs.stop_id == latest.current_stop_id), None)
            current_sequence = current.stop_sequence if current else 0
        events = []
        base_time = now or datetime.now(timezone.utc)
        for offset in range(steps):
            index = current_sequence + offset
            if index >= len(rows):
                if not events:
                    raise LocationError("The bus has reached the end of its configured route.")
                break
            route_stop = rows[index]
            stop = route_stop.stop
            event = cls._record(bus, stop, "simulated_stop_arrival",
                                lat=stop.latitude, lon=stop.longitude,
                                now=base_time + timedelta(seconds=offset))
            events.append(event)
        db.session.commit()
        return {"mode": "SIMULATED", "bus_number": bus.bus_number,
                "events": [cls._event_data(e) for e in events]}

    @classmethod
    def record_live_location(cls, bus_number, latitude, longitude, *, speed_kmh=None, now=None):
        if cls.mode() != "LIVE":
            raise LocationError("Live GPS ingestion is disabled while location mode is SIMULATED.")
        bus = Bus.query.filter_by(bus_number=bus_number).first()
        rows = cls._route_stops(bus)
        try:
            lat, lon = float(latitude), float(longitude)
            speed = None if speed_kmh is None else float(speed_kmh)
        except (TypeError, ValueError):
            raise LocationError("Location coordinates are invalid.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise LocationError("Location coordinates are outside valid bounds.")
        if speed is not None and (speed < 0 or speed > float(current_app.config.get("BUS_MAX_LOCATION_SPEED_KMH", 120))):
            raise LocationError("Location speed is inaccurate or out of range.")
        threshold = float(current_app.config.get("BUS_STOP_DISTANCE_THRESHOLD_METERS", 100))
        maximum_speed = float(current_app.config.get("BUS_MAX_LOCATION_SPEED_KMH", 120))
        latest = cls._latest(bus.id)
        if latest and latest.latitude is not None and latest.longitude is not None:
            previous = latest.timestamp.replace(tzinfo=timezone.utc) if latest.timestamp.tzinfo is None else latest.timestamp
            candidate_time = now or datetime.now(timezone.utc)
            if candidate_time.tzinfo is None:
                candidate_time = candidate_time.replace(tzinfo=timezone.utc)
            elapsed = (candidate_time - previous).total_seconds()
            distance = cls._distance_m(lat, lon, latest.latitude, latest.longitude)
            if elapsed <= 0 or distance / elapsed * 3.6 > maximum_speed:
                raise LocationError("Location jump is inaccurate or exceeds the configured speed limit.")
        nearest = None
        distance = None
        for row in rows:
            stop = row.stop
            if stop.latitude is None or stop.longitude is None:
                continue
            measured = cls._distance_m(lat, lon, stop.latitude, stop.longitude)
            if distance is None or measured < distance:
                nearest, distance = row, measured
        stop = nearest.stop if nearest and distance <= threshold else None
        if stop and latest and latest.current_stop_id:
            previous_row = next((row for row in rows if row.stop_id == latest.current_stop_id), None)
            next_row = next((row for row in rows if row.stop_id == stop.id), None)
            if previous_row and next_row and next_row.stop_sequence < previous_row.stop_sequence:
                raise LocationError("Location conflicts with the configured route direction.")
        event_type = "stop_arrival" if stop else "gps_ping"
        event = cls._record(bus, stop, event_type, lat=lat, lon=lon, speed=speed, now=now)
        db.session.commit()
        return {"mode": "LIVE", **cls._event_data(event),
                "destination_detection": bool(stop)}

    @staticmethod
    def _event_data(event):
        return {"event_id": event.id, "event_type": event.event_type,
                "stop_id": event.current_stop_id,
                "stop_name": event.current_stop.stop_name if event.current_stop else None,
                "latitude": event.latitude, "longitude": event.longitude,
                "timestamp": event.timestamp.isoformat()}
