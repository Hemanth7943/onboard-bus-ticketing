"""Administrator controller providing oversight, metrics, and user management."""

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_required
from app.models.user import User
from app.models.bus import Bus, BusLocationEvent
from app.models.route import Route, RouteStop, Stop
from app.models.ticket import Ticket, Payment
from app.extensions import db
from app.services.fare_service import rupees_to_paise
from app.utils.decorators import admin_required
from app.services.location_service import LocationService, LocationError
from app.services.ticket_service import TicketService
import secrets

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    """Administrator metrics overview and management hub."""
    stats = {
        "total_users": User.query.count(),
        "total_passengers": User.query.filter_by(role="passenger").count(),
        "total_admins": User.query.filter_by(role="admin").count(),
        "total_conductors": User.query.filter_by(role="conductor").count(),
        "total_buses": Bus.query.count(),
        "total_routes": Route.query.count(),
        "total_tickets": Ticket.query.count(),
        "total_payments": Payment.query.count(),
        "paid_payments": Payment.query.filter_by(status="paid").count(),
    }
    demo_bus = Bus.query.filter_by(bus_number="401M").first()
    buses = Bus.query.order_by(Bus.bus_number).all()
    recent_users = User.query.order_by(User.created_at.desc()).limit(8).all()

    return render_template(
        "admin/dashboard.html",
        title="Admin Control Center",
        stats=stats,
        demo_bus=demo_bus,
        buses=buses,
        recent_users=recent_users,
    )


@admin_bp.route("/location", methods=["GET", "POST"])
@login_required
@admin_required
def bus_location():
    buses = Bus.query.order_by(Bus.bus_number).all()
    bus_number = request.values.get("bus_number", "401M").strip().upper()
    bus = Bus.query.filter_by(bus_number=bus_number).first()
    if request.method == "POST":
        try:
            result = LocationService.advance_simulated(request.form.get("steps", 1), bus_number=bus_number)
            flash(f"{bus_number} advanced to {', '.join(e['stop_name'] or 'route point' for e in result['events'])}.", "success")
        except LocationError as exc:
            flash(str(exc), "error")
        return redirect(url_for("admin.bus_location", bus_number=bus_number))
    recent_events = (BusLocationEvent.query.filter_by(bus_id=bus.id).order_by(
        BusLocationEvent.timestamp.desc(), BusLocationEvent.id.desc()).limit(20).all()) if bus else []
    return render_template("admin/location.html", title="Bus Location Control",
                           mode=LocationService.mode(), bus=bus, buses=buses, events=recent_events)


@admin_bp.route("/bus", methods=["GET", "POST"])
@login_required
@admin_required
def bus_management():
    bus_number = request.values.get("bus_number", "401M").strip().upper()
    bus = Bus.query.filter_by(bus_number=bus_number).first_or_404()
    routes = Route.query.order_by(Route.route_code).all()
    if request.method == "POST":
        registration = request.form.get("registration_number", "").strip().upper()
        model = request.form.get("bus_model", "").strip()
        depot = request.form.get("depot", "").strip()
        status = request.form.get("status", "").strip().lower()
        try:
            route_id = int(request.form.get("current_route_id", ""))
            seats = int(request.form.get("seating_capacity", ""))
            standing = int(request.form.get("standing_capacity", ""))
        except ValueError:
            flash("Choose a route and enter valid passenger capacities.", "error")
            return redirect(url_for("admin.bus_management", bus_number=bus_number))
        route = db.session.get(Route, route_id)
        duplicate = Bus.query.filter(Bus.registration_number == registration, Bus.id != bus.id).first()
        if (not registration or not model or not depot or not route or duplicate
                or status not in {"active", "in_service", "inactive", "maintenance"}
                or seats < 1 or standing < 0):
            flash("Check the registration, route, status and capacity fields.", "error")
            return redirect(url_for("admin.bus_management", bus_number=bus_number))
        bus.registration_number, bus.bus_model, bus.depot = registration, model, depot
        bus.status, bus.current_route_id = status, route.id
        bus.seating_capacity, bus.standing_capacity = seats, standing
        db.session.commit()
        flash(f"Bus {bus_number} details updated.", "success")
        return redirect(url_for("admin.bus_management", bus_number=bus_number))
    return render_template("admin/bus.html", title=f"Manage Bus {bus_number}", bus=bus, routes=routes)


@admin_bp.route("/bus/qr/rotate", methods=["POST"])
@login_required
@admin_required
def rotate_bus_qr():
    bus_number = request.form.get("bus_number", "401M").strip().upper()
    bus = Bus.query.filter_by(bus_number=bus_number).first_or_404()
    bus.qr_token = secrets.token_urlsafe(32)
    db.session.commit()
    flash("Bus QR credential rotated. Reprint the new code and replace old signage.", "success")
    return redirect(url_for("main.bus_qr_print", bus_number=bus.bus_number))


@admin_bp.route("/bus/qr", methods=["GET"])
@login_required
@admin_required
def generate_bus_qr():
    bus_number = request.args.get("bus_number", "401M").strip().upper()
    bus = Bus.query.filter_by(bus_number=bus_number).first_or_404()
    if not bus.qr_token:
        bus.qr_token = secrets.token_urlsafe(32)
        db.session.commit()
    return redirect(url_for("main.bus_qr_print", bus_number=bus.bus_number))


@admin_bp.route("/routes", methods=["GET", "POST"])
@login_required
@admin_required
def route_management():
    if request.method == "POST":
        code = request.form.get("route_code", "").strip().upper()
        name = request.form.get("route_name", "").strip()
        origin, destination = request.form.get("origin", "").strip(), request.form.get("destination", "").strip()
        if not code or not name or not origin or not destination or Route.query.filter_by(route_code=code).first():
            flash("Provide route code, name, origin and destination; the route code must be unique.", "error")
            return redirect(url_for("admin.route_management"))
        try:
            distance = float(request.form.get("total_distance_km", "0"))
            if distance < 0:
                raise ValueError()
        except ValueError:
            flash("Distance must be zero or greater.", "error")
            return redirect(url_for("admin.route_management"))
        route = Route(route_code=code, route_name=name, origin=origin, destination=destination,
                      total_distance_km=distance, is_active=request.form.get("is_active") == "on")
        db.session.add(route)
        db.session.commit()
        flash("Route created. Add its ordered stops to configure the journey.", "success")
        return redirect(url_for("admin.route_stops", route_id=route.id))
    routes = Route.query.order_by(Route.route_code).all()
    return render_template("admin/routes.html", title="Manage Routes", routes=routes)


@admin_bp.route("/routes/<int:route_id>/stops", methods=["GET", "POST"])
@login_required
@admin_required
def route_stops(route_id):
    route = db.session.get(Route, route_id) or abort(404)
    rows = list(RouteStop.query.filter_by(route_id=route.id).order_by(RouteStop.stop_sequence).all())
    if request.method == "POST":
        route_name = request.form.get("route_name", "").strip()
        origin = request.form.get("origin", "").strip()
        destination = request.form.get("destination", "").strip()
        try:
            distance_km = float(request.form.get("total_distance_km", ""))
            if not route_name or not origin or not destination or distance_km < 0:
                raise ValueError("Enter a route name, origin, destination and a non-negative distance.")
        except ValueError as exc:
            flash(str(exc) or "Enter a valid route distance.", "error")
            return redirect(url_for("admin.route_stops", route_id=route.id))
        code, name = request.form.get("new_stop_code", "").strip().upper(), request.form.get("new_stop_name", "").strip()
        new_requested = bool(code or name)
        new_sequence = new_fare = new_lat = new_lon = None
        parsed, sequences, cumulative_fares = [], [], []
        try:
            for row in rows:
                sequence = int(request.form.get(f"sequence_{row.id}", ""))
                stop_name = request.form.get(f"name_{row.id}", "").strip()
                latitude = request.form.get(f"latitude_{row.id}", "").strip()
                longitude = request.form.get(f"longitude_{row.id}", "").strip()
                fare = rupees_to_paise(request.form.get(f"fare_{row.id}", ""))
                if sequence < 1 or not stop_name:
                    raise ValueError("Each stop needs a name and a positive sequence number.")
                lat = float(latitude) if latitude else None
                lon = float(longitude) if longitude else None
                if (lat is not None and not -90 <= lat <= 90) or (lon is not None and not -180 <= lon <= 180):
                    raise ValueError("Stop coordinates are outside valid ranges.")
                if (lat is None) != (lon is None):
                    raise ValueError("Enter both coordinates or leave both blank.")
                parsed.append((row, sequence, stop_name, lat, lon, fare))
                sequences.append(sequence)
                cumulative_fares.append(fare)
            if new_requested:
                new_sequence = int(request.form.get("new_stop_sequence", ""))
                new_fare = rupees_to_paise(request.form.get("new_stop_fare", str((max(cumulative_fares) if cumulative_fares else 0) / 100)))
                lat_raw, lon_raw = request.form.get("new_stop_latitude", "").strip(), request.form.get("new_stop_longitude", "").strip()
                new_lat, new_lon = float(lat_raw) if lat_raw else None, float(lon_raw) if lon_raw else None
                if not code or not name or new_sequence < 1 or Stop.query.filter_by(stop_code=code).first():
                    raise ValueError("A new stop needs a unique code, name and positive sequence number.")
                if (new_lat is not None and not -90 <= new_lat <= 90) or (new_lon is not None and not -180 <= new_lon <= 180) or ((new_lat is None) != (new_lon is None)):
                    raise ValueError("Enter valid coordinates as a latitude/longitude pair.")
                sequences.append(new_sequence)
                cumulative_fares.append(new_fare)
            if len(set(sequences)) != len(sequences):
                raise ValueError("Stop order numbers must be unique.")
            ordered_fares = [fare for _, fare in sorted(zip(sequences, cumulative_fares))]
            if any(b < a for a, b in zip(ordered_fares, ordered_fares[1:])):
                raise ValueError("Cumulative demo fares cannot decrease along the configured route.")
        except (ValueError, TypeError) as exc:
            flash(str(exc) or "Enter valid stop order, coordinates and demo fares.", "error")
            return redirect(url_for("admin.route_stops", route_id=route.id))
        # Move all rows out of the active sequence range before applying reorderings.
        offset = max([row.stop_sequence for row in rows] + sequences + [0]) + len(rows) + 10
        for row in rows:
            row.stop_sequence += offset
        db.session.flush()
        for row, sequence, stop_name, lat, lon, fare in parsed:
            row.stop.stop_name, row.stop.latitude, row.stop.longitude = stop_name, lat, lon
            row.stop_sequence, row.fare_from_origin_paise, row.stage_fare = sequence, fare, fare / 100
        route.route_name, route.origin, route.destination = route_name, origin, destination
        route.total_distance_km = distance_km
        route.is_active = request.form.get("route_is_active") == "on"
        if new_requested:
            stop = Stop(stop_code=code, stop_name=name, latitude=new_lat, longitude=new_lon)
            db.session.add(stop)
            db.session.flush()
            db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=new_sequence,
                                     fare_from_origin_paise=new_fare, stage_fare=new_fare / 100))
        db.session.commit()
        flash("Route details and ordered stops saved.", "success")
        return redirect(url_for("admin.route_stops", route_id=route.id))
    return render_template("admin/route_stops.html", title=f"Manage {route.route_code} Stops", route=route, stops=rows)


@admin_bp.route("/tickets")
@login_required
@admin_required
def ticket_records():
    records = (db.session.query(Ticket, Payment).join(Payment, Payment.ticket_id == Ticket.id)
               .order_by(Ticket.issued_at.desc()).limit(250).all())
    return render_template("admin/tickets.html", title="Ticket Records", records=records,
                           ticket_status=TicketService.display_status)


@admin_bp.route("/payments")
@login_required
@admin_required
def payment_records():
    payments = Payment.query.order_by(Payment.transaction_time.desc()).limit(250).all()
    return render_template("admin/payments.html", title="Payment Records", payments=payments)


@admin_bp.route("/users")
@login_required
@admin_required
def user_management():
    """Administrator view of registered transit users."""
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template(
        "admin/users.html",
        title="User Accounts Management",
        users=users,
    )


@admin_bp.route("/fares", methods=["GET", "POST"])
@login_required
@admin_required
def fare_configuration():
    """Edit cumulative sample fares at each route stop, in rupees."""
    if request.method == "POST":
        try:
            route_id = int(request.form.get("route_id", ""))
        except ValueError:
            flash("Choose a valid route.", "error")
            return redirect(url_for("admin.fare_configuration"))
        route = db.session.get(Route, route_id)
        if not route:
            flash("Route not found.", "error")
            return redirect(url_for("admin.fare_configuration"))
        route_stops = list(route.route_stops)
        converted = []
        try:
            for route_stop in route_stops:
                key = f"fare_{route_stop.id}"
                if key not in request.form:
                    raise ValueError("Enter a fare for every stop on the selected route.")
                converted.append(rupees_to_paise(request.form[key]))
            if any(right < left for left, right in zip(converted, converted[1:])):
                raise ValueError("Cumulative fares cannot decrease along the route.")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("admin.fare_configuration"))
        for route_stop, value in zip(route_stops, converted):
            route_stop.fare_from_origin_paise = value
            # Preserve the Phase 2 rupee field for legacy route displays; paise remains authoritative.
            route_stop.stage_fare = value / 100
        db.session.commit()
        flash("Sample fares updated. Passengers will see these values labeled as demo fares.", "success")
        return redirect(url_for("admin.fare_configuration"))

    routes = Route.query.order_by(Route.route_code).all()
    return render_template("admin/fares.html", title="Configure Sample Fares", routes=routes)
