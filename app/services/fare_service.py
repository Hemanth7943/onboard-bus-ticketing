"""Database-backed demonstration fare calculation, independent of payments."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.models.route import RouteStop, Stop


class FareError(ValueError):
    """A journey selection cannot be quoted."""


class FareConfigurationError(RuntimeError):
    """Fare data is missing or internally inconsistent."""


def rupees_to_paise(amount) -> int:
    """Convert a rupee value to paise using explicit half-up currency rounding."""
    try:
        value = Decimal(str(amount))
        if not value.is_finite() or value < 0:
            raise ValueError
        return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Fare must be a finite, non-negative amount.") from None


def paise_to_rupees(paise: int) -> str:
    return f"{Decimal(int(paise)) / Decimal(100):.2f}"


class FareService:
    """Quote validated journeys using cumulative per-stop sample fares in paise."""

    @staticmethod
    def quote(bus, source_stop_id, destination_stop_id) -> dict:
        if not bus or bus.status.lower() not in {"active", "in_service", "in-service"}:
            raise FareError("Choose a registered active bus.")
        route = bus.current_route
        if not route or not route.is_active:
            raise FareError("This bus has no active assigned route.")
        try:
            source_id, destination_id = int(source_stop_id), int(destination_stop_id)
        except (TypeError, ValueError):
            raise FareError("Choose valid source and destination stops.") from None

        rows = (RouteStop.query.filter_by(route_id=route.id)
                .join(RouteStop.stop)
                .filter(Stop.is_active.is_(True))
                .order_by(RouteStop.stop_sequence).all())
        positions = {row.stop_id: index for index, row in enumerate(rows)}
        if source_id not in positions or destination_id not in positions:
            raise FareError("Both stops must belong to this bus's assigned route.")
        if source_id == destination_id:
            raise FareError("Source and destination must be different.")
        if positions[destination_id] < positions[source_id]:
            raise FareError("Destination must come after the source in this route's direction.")

        if any(row.fare_from_origin_paise is None for row in rows):
            raise FareConfigurationError("Sample fare configuration is missing for this route.")
        fares = [row.fare_from_origin_paise for row in rows]
        if any(not isinstance(value, int) or value < 0 for value in fares):
            raise FareConfigurationError("Sample fare configuration must contain non-negative paise values.")
        if any(later < earlier for earlier, later in zip(fares, fares[1:])):
            raise FareConfigurationError("Cumulative sample fares must not decrease along the route.")

        source = rows[positions[source_id]]
        destination = rows[positions[destination_id]]
        amount_paise = destination.fare_from_origin_paise - source.fare_from_origin_paise
        return {
            "bus_number": bus.bus_number,
            "route_code": route.route_code,
            "route_name": route.route_name,
            "source_stop_id": source.stop_id,
            "source_stop": source.stop.stop_name,
            "destination_stop_id": destination.stop_id,
            "destination_stop": destination.stop.stop_name,
            "amount_paise": amount_paise,
            "amount_rupees": paise_to_rupees(amount_paise),
            "currency": "INR",
            "fare_label": "Sample/demo fare — for demonstration only",
        }
