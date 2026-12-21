"""API controller handling JSON endpoints including health checks and route info."""

from flask import Blueprint, jsonify, request, abort
from datetime import datetime, timezone
from flask import current_app
from flask_login import current_user
from app.models.bus import Bus, BusLocationEvent
from app.models.route import Route, RouteStop
from app.models.ticket import Payment, Ticket
from app.services.system_service import SystemService
from app.services.bus_service import BusService
from app.services.fare_service import FareService, FareError, FareConfigurationError, paise_to_rupees
from app.services.payment_service import PaymentService, PaymentError
from app.extensions import csrf, db
from app.services.ticket_service import TicketService, TicketError
from app.utils.decorators import role_required
from app.services.location_service import LocationService, LocationError
from app.services.expiry_service import ExpiryService
from app.services.eligibility_service import EligibilityService, EligibilityError

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


@api_bp.route("/health", methods=["GET"])
@csrf.exempt
def health_check():
    """Health-check endpoint returning system diagnostics and database status."""
    health_data = SystemService.get_health_status()
    # 200 if database and app are healthy, 503 if degraded
    status_code = 200 if health_data["status"] == "healthy" else 503
    return jsonify(health_data), status_code


@api_bp.route("/bus-info", methods=["GET"])
@csrf.exempt
def bus_info():
    """Returns details for a configured demonstration route (401M by default)."""
    bus_number = request.args.get("bus_number", "401M").strip().upper()
    return jsonify({
        "route": BusService.get_route_details(bus_number),
        "stages": BusService.get_stages(bus_number),
        "demo_bus": BusService.get_demo_bus(bus_number),
    }), 200


def _bus_payload(bus):
    route = bus.current_route
    stops = []
    if route:
        stops = [{"id": rs.stop.id, "code": rs.stop.stop_code, "name": rs.stop.stop_name,
                  "sequence": rs.stop_sequence}
                 for rs in RouteStop.query.filter_by(route_id=route.id)
                 .join(RouteStop.stop).filter_by(is_active=True)
                 .order_by(RouteStop.stop_sequence).all()]
    return {"bus": {"id": bus.id, "number": bus.bus_number, "registration": bus.registration_number},
            "route": ({"id": route.id, "code": route.route_code, "name": route.route_name,
                       "origin": route.origin, "destination": route.destination} if route else None),
            "stops": stops}


def _active_bus(bus):
    return bus and bus.status.lower() in {"active", "in_service", "in-service"} and bus.current_route and bus.current_route.is_active


@api_bp.route("/bus-qr/<token>", methods=["GET"])
@csrf.exempt
def resolve_bus_qr(token):
    bus = Bus.query.filter_by(qr_token=token).first()
    if not bus:
        return jsonify({"error": "invalid_qr", "message": "This QR code is invalid or unknown."}), 404
    if not _active_bus(bus):
        return jsonify({"error": "inactive_bus", "message": "This bus is not currently active."}), 409
    return jsonify(_bus_payload(bus)), 200


@api_bp.route("/buses", methods=["GET"])
@csrf.exempt
def active_buses():
    buses = Bus.query.order_by(Bus.bus_number).all()
    timeout = max(1, int(current_app.config.get("TRACKER_TIMEOUT_SECONDS", 60)))
    now = datetime.now(timezone.utc)
    result = []
    for bus in buses:
        if not _active_bus(bus):
            continue
        event = (BusLocationEvent.query.filter_by(bus_id=bus.id)
                 .order_by(BusLocationEvent.timestamp.desc(), BusLocationEvent.id.desc()).first())
        seen = event.timestamp.replace(tzinfo=timezone.utc) if event and event.timestamp.tzinfo is None else (event.timestamp if event else None)
        age = (now - seen).total_seconds() if seen else None
        online = bool(age is not None and 0 <= age <= timeout)
        result.append({"id": bus.id, "number": bus.bus_number, "registration": bus.registration_number,
                       "route_id": bus.current_route_id, "route_code": bus.current_route.route_code,
                       "tracker_online": online, "last_seen": seen.isoformat() if seen else None,
                       "last_lat": event.latitude if event else None,
                       "last_lng": event.longitude if event else None})
    return jsonify({"buses": result})


@api_bp.route("/verify-eligibility", methods=["POST"])
@csrf.exempt
def verify_shakti_eligibility():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(EligibilityService.verify(data.get("aadhaar_last4"), data.get("name"), data.get("bus_id"))), 200
    except EligibilityError as exc:
        return jsonify({"eligible": False, "error": "ineligible", "message": str(exc)}), 400


@api_bp.route("/tickets/zero-fare", methods=["GET"])
@csrf.exempt
@role_required("admin")
def zero_fare_report():
    """Aggregate Shakti issues without exposing registry or passenger details."""
    from sqlalchemy import func
    from collections import defaultdict
    from app.services.fare_service import FareService
    totals = defaultdict(lambda: {"passenger_count": 0, "subsidy_paise": 0})
    payments = (Payment.query.filter_by(checkout_mode="shakti", status="paid")
                .order_by(Payment.transaction_time).all())
    for payment in payments:
        route = db.session.get(Route, payment.route_id)
        tickets = list(payment.issued_tickets)
        try:
            fare = FareService.quote(payment.bus, payment.source_stop_id,
                                     payment.destination_stop_id)["amount_paise"]
        except (FareError, FareConfigurationError):
            fare = 0
        day = payment.transaction_time.date().isoformat()
        key = (payment.route_id, day)
        totals[key]["passenger_count"] += len(tickets)
        totals[key]["subsidy_paise"] += fare * len(tickets)
    return jsonify({"reports": [{"route_id": route_id,
        "route_code": (db.session.get(Route, route_id).route_code if db.session.get(Route, route_id) else None),
        "date": day, "passenger_count": result["passenger_count"],
        "subsidy_rupees": paise_to_rupees(result["subsidy_paise"])}
        for (route_id, day), result in sorted(totals.items())]})


@api_bp.route("/bus-selection", methods=["POST"])
@csrf.exempt
def select_bus():
    data = request.get_json(silent=True) or {}
    bus = Bus.query.filter_by(bus_number=data.get("bus_number", "")).first()
    if not bus:
        return jsonify({"error": "unknown_bus", "message": "Select a registered bus."}), 404
    if not _active_bus(bus):
        return jsonify({"error": "inactive_bus", "message": "This bus is not currently active."}), 409
    return jsonify(_bus_payload(bus)), 200


@api_bp.route("/route-selection/validate", methods=["POST"])
@csrf.exempt
def validate_route_selection():
    data = request.get_json(silent=True) or {}
    # Resolve route from the server's registered bus; ignore any browser-supplied route id/code.
    bus = Bus.query.filter_by(bus_number=data.get("bus_number", "")).first()
    if not bus or not _active_bus(bus):
        return jsonify({"error": "inactive_or_unknown_bus", "message": "Choose a registered active bus."}), 409
    try:
        source_id, destination_id = int(data.get("source_stop_id")), int(data.get("destination_stop_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_stops", "message": "Choose valid source and destination stops."}), 400
    rows = RouteStop.query.filter_by(route_id=bus.current_route_id).order_by(RouteStop.stop_sequence).all()
    positions = {rs.stop_id: rs.stop_sequence for rs in rows}
    if source_id not in positions or destination_id not in positions:
        return jsonify({"error": "stop_not_on_route", "message": "Both stops must belong to this bus's assigned route."}), 400
    if source_id == destination_id:
        return jsonify({"error": "same_stop", "message": "Source and destination must be different."}), 400
    if positions[destination_id] < positions[source_id]:
        return jsonify({"error": "wrong_direction", "message": "Destination must come after the source in this route's direction."}), 400
    return jsonify({"valid": True, "route_id": bus.current_route_id,
                    "source_sequence": positions[source_id], "destination_sequence": positions[destination_id]}), 200


@api_bp.route("/fare/quote", methods=["POST"])
@csrf.exempt
def fare_quote():
    """Calculate a sample fare from persisted route data; ignore browser fare/route values."""
    data = request.get_json(silent=True) or {}
    bus = Bus.query.filter_by(bus_number=data.get("bus_number", "")).first()
    try:
        quote = FareService.quote(bus, data.get("source_stop_id"), data.get("destination_stop_id"))
        try:
            count = int(data.get("passenger_count", 1))
        except (TypeError, ValueError):
            raise FareError("Passenger count must be a positive whole number.") from None
        maximum = max(1, int(current_app.config.get("MAX_PASSENGERS_PER_BOOKING", 6)))
        if isinstance(data.get("passenger_count", 1), bool) or str(data.get("passenger_count", 1)).strip() != str(count) or not 1 <= count <= maximum:
            raise FareError(f"Passenger count must be between 1 and {maximum}.")
        quote["fare_per_passenger_paise"] = quote["amount_paise"]
        quote["fare_per_passenger_rupees"] = quote["amount_rupees"]
        quote["passenger_count"] = count
        quote["amount_paise"] *= count
        quote["amount_rupees"] = paise_to_rupees(quote["amount_paise"])
        return jsonify(quote), 200
    except FareConfigurationError as exc:
        return jsonify({"error": "fare_configuration", "message": str(exc)}), 503
    except FareError as exc:
        return jsonify({"error": "invalid_journey", "message": str(exc)}), 400


@api_bp.route("/payments", methods=["POST"])
@csrf.exempt
def create_payment():
    """Create a pending ticket/payment from a fresh server-side fare quote."""
    data = request.get_json(silent=True) or {}
    if not current_user.is_authenticated or current_user.role != "passenger":
        return jsonify({"error": "authentication_required", "message": "Sign in as a passenger before purchasing."}), 401
    try:
        return jsonify(PaymentService.create_checkout(
            data.get("bus_number"), data.get("source_stop_id"), data.get("destination_stop_id"), current_user.id,
            passenger_count=data.get("passenger_count", 1),
            shakti=data.get("shakti"))), 201
    except FareConfigurationError as exc:
        return jsonify({"error": "fare_configuration", "message": str(exc)}), 503
    except (PaymentError, FareError, EligibilityError) as exc:
        return jsonify({"error": "payment_unavailable", "message": str(exc)}), 400


@api_bp.route("/tickets/validate", methods=["POST"])
@csrf.exempt
@role_required("conductor", "admin")
def validate_ticket_qr():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(TicketService.validate_qr(data.get("payload"))), 200
    except TicketError as exc:
        return jsonify({"error": "ticket_invalid", "message": str(exc)}), 400


@api_bp.route("/tickets/<int:ticket_id>/status", methods=["GET"])
@csrf.exempt
def passenger_ticket_status(ticket_id):
    """Return an owner's live ticket and destination-arrival grace status."""
    if not current_user.is_authenticated or current_user.role != "passenger":
        return jsonify({"error": "authentication_required", "message": "Sign in to view ticket status."}), 401
    ticket = Ticket.query.filter_by(id=ticket_id, passenger_id=current_user.id).first()
    if not ticket:
        return jsonify({"error": "ticket_not_found", "message": "Ticket was not found."}), 404
    status = TicketService.display_status(ticket)
    deadline = ExpiryService.grace_deadline(ticket)
    now = datetime.now(timezone.utc)
    remaining = max(0, int((deadline - now).total_seconds())) if deadline else None
    return jsonify({
        "ticket_number": ticket.ticket_number,
        "ticket_status": status,
        "destination_arrived_at": ticket.destination_arrived_at.isoformat() if ticket.destination_arrived_at else None,
        "expires_at": deadline.isoformat() if deadline else None,
        "grace_minutes": max(1, int(current_app.config.get("TICKET_ARRIVAL_GRACE_MINUTES", 5))),
        "remaining_seconds": remaining,
    }), 200


@api_bp.route("/payments/<payment_reference>/simulate", methods=["POST"])
@csrf.exempt
def simulate_payment(payment_reference):
    payment = Payment.query.filter_by(payment_reference=payment_reference).first()
    if (not current_user.is_authenticated or not payment
            or (current_user.role != "admin" and payment.passenger_id != current_user.id)):
        return jsonify({"error": "payment_access_denied", "message": "Sign in as the passenger who started this checkout."}), 403
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(PaymentService.simulate(payment_reference, data.get("outcome"), data.get("payment_method"))), 200
    except PaymentError as exc:
        return jsonify({"error": "simulation_rejected", "message": str(exc)}), 400


@api_bp.route("/payments/verify", methods=["POST"])
@csrf.exempt
def verify_payment():
    data = request.get_json(silent=True) or {}
    try:
        result = PaymentService.verify_callback(
            data.get("payment_reference"), data.get("razorpay_order_id"),
            data.get("razorpay_payment_id"), data.get("razorpay_signature"))
        return jsonify(result), 200
    except PaymentError as exc:
        return jsonify({"error": "verification_failed", "message": str(exc)}), 400


@api_bp.route("/payments/<payment_reference>/cancel", methods=["POST"])
@csrf.exempt
def cancel_payment(payment_reference):
    payment, error = _owned_passenger_payment(payment_reference)
    if error:
        return error
    try:
        return jsonify(PaymentService.cancel(payment_reference)), 200
    except PaymentError as exc:
        return jsonify({"error": "payment_not_found", "message": str(exc)}), 404


@api_bp.route("/payments/<payment_reference>/failure", methods=["POST"])
@csrf.exempt
def fail_payment(payment_reference):
    payment, error = _owned_passenger_payment(payment_reference)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(PaymentService.mark_provider_failure(payment_reference, data.get("reason"))), 200
    except PaymentError as exc:
        return jsonify({"error": "payment_failure_rejected", "message": str(exc)}), 400


def _owned_passenger_payment(payment_reference):
    """Require the signed-in passenger who owns a checkout for browser callbacks."""
    if not current_user.is_authenticated:
        return None, (jsonify({"error": "authentication_required", "message": "Sign in to manage this checkout."}), 401)
    if current_user.role != "passenger":
        return None, (jsonify({"error": "forbidden", "message": "Only the passenger who started checkout can manage it."}), 403)
    payment = Payment.query.filter_by(payment_reference=payment_reference).first()
    if not payment or payment.passenger_id != current_user.id:
        return None, (jsonify({"error": "payment_not_found", "message": "Checkout was not found."}), 404)
    return payment, None


@api_bp.route("/payments/webhook", methods=["POST"])
@csrf.exempt
def payment_webhook():
    signature = request.headers.get("X-Razorpay-Signature", "")
    try:
        return jsonify(PaymentService.verify_webhook(request.get_data(cache=False), signature)), 200
    except PaymentError as exc:
        return jsonify({"error": "webhook_rejected", "message": str(exc)}), 400


@api_bp.route("/location/live", methods=["POST"])
@csrf.exempt
@role_required("conductor", "admin")
def ingest_bus_location():
    """Accept bus-mounted/conductor location updates only in configured LIVE mode."""
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(LocationService.record_live_location(
            data.get("bus_number"), data.get("latitude"), data.get("longitude"),
            speed_kmh=data.get("speed_kmh"))), 201
    except LocationError as exc:
        return jsonify({"error": "location_rejected", "message": str(exc)}), 400


@api_bp.route("/buses/<bus_number>/location", methods=["GET"])
@csrf.exempt
def bus_location_status(bus_number):
    bus = Bus.query.filter_by(bus_number=bus_number).first()
    if not bus:
        return jsonify({"error": "unknown_bus", "message": "Bus not found."}), 404
    event = (BusLocationEvent.query.filter_by(bus_id=bus.id)
             .order_by(BusLocationEvent.timestamp.desc(), BusLocationEvent.id.desc()).first())
    if not event:
        return jsonify({"bus_number": bus.bus_number, "mode": LocationService.mode(),
                        "location_status": "unavailable", "location": None}), 200
    event_time = event.timestamp.replace(tzinfo=timezone.utc) if event.timestamp.tzinfo is None else event.timestamp
    stale_after = max(1, int(current_app.config.get("BUS_LOCATION_STALE_SECONDS", 300)))
    stale = (datetime.now(timezone.utc) - event_time).total_seconds() > stale_after
    return jsonify({"bus_number": bus.bus_number, "mode": LocationService.mode(),
                    "location_status": "stale" if stale else "available",
                    "location": LocationService._event_data(event)}), 200
