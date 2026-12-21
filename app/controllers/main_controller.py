"""Main controller for web pages (Home, About, Prototype information)."""

from flask import Blueprint, render_template, current_app, abort, url_for, request
from app.models.bus import Bus
from app.models.route import Route
from app.services.bus_service import BusService
from app.services.system_service import SystemService

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Home view identifying the application as a BMTC 401M college prototype."""
    route_info = BusService.get_route_details()
    demo_bus = BusService.get_demo_bus()
    stages = BusService.get_stages()

    routes = Route.query.order_by(Route.route_code).all()
    return render_template(
        "main/index.html",
        title="BMTC 401M Digital Ticketing Prototype",
        route_info=route_info,
        demo_bus=demo_bus,
        stages=stages[:6],  # First 6 sample stages for clean home presentation
        total_stages_count=len(stages),
        routes=routes,
    )


@main_bp.route("/about")
def about():
    """About view explaining the college prototype architecture and goals."""
    route_info = BusService.get_route_details()
    return render_template(
        "main/about.html",
        title="About - College Prototype",
        route_info=route_info,
    )


@main_bp.route("/route")
def route_view():
    """Display the configured ordered stops for a selected demonstration route."""
    route_code = request.args.get("route_code", "401M").strip().upper()
    route = Route.query.filter_by(route_code=route_code).first()
    if not route:
        abort(404)
    route_info = BusService.get_route_details(route_code)
    stages = BusService.get_stages(route_code)
    demo_bus = BusService.get_demo_bus(route_code)

    return render_template(
        "main/route.html",
        title=f"Route {route_code} - Stops",
        route_info=route_info,
        stages=stages,
        demo_bus=demo_bus,
    )


@main_bp.route("/health")
def health():
    """Top-level health-check route alias."""
    from flask import jsonify
    health_data = SystemService.get_health_status()
    status_code = 200 if health_data["status"] == "healthy" else 503
    return jsonify(health_data), status_code


@main_bp.route("/board")
def passenger_boarding():
    return render_template("main/boarding.html", title="Select Bus and Journey")


@main_bp.route("/bus/<bus_number>/qr")
def bus_qr_print(bus_number):
    bus = Bus.query.filter_by(bus_number=bus_number).first()
    if not bus or not bus.qr_token:
        abort(404)
    return render_template("main/bus_qr.html", title=f"Bus {bus.bus_number} QR", bus=bus,
                           boarding_url=request_url_for_board(bus.qr_token))


def request_url_for_board(token):
    return url_for("main.passenger_boarding", token=token, _external=True)

