"""Phase 9 administrator actions, interface navigation and responsive markup tests."""
import re

from app.extensions import db
from app.models.bus import Bus
from app.models.route import Route, RouteStop, Stop
from app.models.ticket import Payment
from app.models.user import User
from app.services.payment_service import PaymentService


def test_ticket_status_palette_and_mobile_styles_are_explicit():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")
    ticket = (root / "app" / "templates" / "passenger" / "ticket_detail.html").read_text(encoding="utf-8")
    assert ".ticket-status.valid { color: #16733b" in css
    assert ".ticket-status.expired { color: #b4232d" in css
    assert "@media (max-width: 480px)" in css
    assert "@media print" in css
    assert "Show QR to conductor" in ticket
def sign_in_admin(app, client):
    with app.app_context():
        demo_bus = Bus.query.first()
        if demo_bus:
            demo_bus.bus_number = "401M"
        admin = User(username="phase9-admin", full_name="Prototype Admin", role="admin")
        admin.set_password("Phase9Pass!123")
        db.session.add(admin)
        db.session.commit()
    client.post("/auth/login", data={"identifier": "phase9-admin", "password": "Phase9Pass!123"})


def test_admin_permissions_cover_management_and_records(app, client):
    protected = ["/admin/dashboard", "/admin/bus", "/admin/routes", "/admin/fares",
                 "/admin/location", "/admin/tickets", "/admin/payments"]
    for url in protected:
        assert client.get(url).status_code in {302, 401}
    with app.app_context():
        passenger = User(username="phase9-passenger", full_name="Passenger", role="passenger")
        passenger.set_password("PassengerPass!123")
        db.session.add(passenger)
        db.session.commit()
    client.post("/auth/login", data={"identifier": "phase9-passenger", "password": "PassengerPass!123"})
    assert client.get("/admin/dashboard").status_code == 403
    assert client.post("/admin/routes", data={"route_code": "BAD"}).status_code == 403
    client.get("/auth/logout")
    sign_in_admin(app, client)
    for url in ["/admin/dashboard", "/admin/bus", "/admin/routes", "/admin/fares",
                "/admin/location", "/admin/tickets", "/admin/payments"]:
        response = client.get(url)
        assert response.status_code == 200, (url, response.get_data(as_text=True))


def test_admin_can_manage_bus_generate_print_and_rotate_qr(app, client):
    sign_in_admin(app, client)
    with app.app_context():
        bus = Bus.query.first()
        bus_number, route_id, bus_id = "401M", bus.current_route_id, bus.id
        bus.registration_number = "KA-01-F-4010"
        db.session.commit()
    response = client.post("/admin/bus", data={"registration_number": "KA-01-F-4020",
        "bus_model": "Demo low-floor", "depot": "Prototype depot", "status": "active",
        "current_route_id": str(route_id), "seating_capacity": "45", "standing_capacity": "22"},
        follow_redirects=True)
    assert response.status_code == 200 and "Bus 401M details updated" in response.get_data(as_text=True)
    with app.app_context():
        bus = db.session.get(Bus, bus_id)
        assert bus.registration_number == "KA-01-F-4020" and bus.seating_capacity == 45
    printed = client.get("/admin/bus/qr", follow_redirects=True)
    assert printed.status_code == 200
    html = printed.get_data(as_text=True)
    assert "window.print()" in html and "401M" in html and "Not an official BMTC-issued QR" in html
    with app.app_context():
        old_token = db.session.get(Bus, bus_id).qr_token
        assert old_token
    rotated = client.post("/admin/bus/qr/rotate", follow_redirects=True)
    assert rotated.status_code == 200 and "Rotate" not in rotated.get_data(as_text=True)[:200]
    with app.app_context():
        assert db.session.get(Bus, bus_id).qr_token != old_token
    invalid = client.post("/admin/bus", data={"registration_number": "", "bus_model": "Model",
        "depot": "Depot", "status": "bad", "current_route_id": str(route_id),
        "seating_capacity": "1", "standing_capacity": "0"}, follow_redirects=True)
    assert "Check the registration" in invalid.get_data(as_text=True)


def test_admin_can_create_edit_route_and_manage_ordered_stops_and_fares(app, client):
    sign_in_admin(app, client)
    created = client.post("/admin/routes", data={"route_code": "DEMO9", "route_name": "Demo 9",
        "origin": "First", "destination": "Last", "total_distance_km": "4.5", "is_active": "on"})
    assert created.status_code == 302
    with app.app_context():
        route = Route.query.filter_by(route_code="DEMO9").one()
        route_id = route.id
    first = client.post(f"/admin/routes/{route_id}/stops", data={"route_name": "Demo 9 Updated",
        "origin": "Start", "destination": "Finish", "total_distance_km": "5", "route_is_active": "on",
        "new_stop_code": "D9-A", "new_stop_name": "Stop A", "new_stop_sequence": "1",
        "new_stop_fare": "0"})
    assert first.status_code == 302
    with app.app_context():
        route = db.session.get(Route, route_id)
        row_a = RouteStop.query.filter_by(route_id=route_id).one()
        row_a_id = row_a.id
    second = client.post(f"/admin/routes/{route_id}/stops", data={"route_name": "Demo 9 Updated",
        "origin": "Start", "destination": "Finish", "total_distance_km": "5", "route_is_active": "on",
        f"sequence_{row_a_id}": "1", f"name_{row_a_id}": "Stop A", f"fare_{row_a_id}": "0",
        "new_stop_code": "D9-B", "new_stop_name": "Stop B", "new_stop_sequence": "2", "new_stop_fare": "2.50"})
    assert second.status_code == 302
    with app.app_context():
        rows = RouteStop.query.filter_by(route_id=route_id).order_by(RouteStop.stop_sequence).all()
        assert [r.stop.stop_code for r in rows] == ["D9-A", "D9-B"]
        row_a, row_b = rows
        a_id, b_id = row_a.id, row_b.id
    # Reorder the stops and adjust cumulative demonstration fares consistently.
    reordered = client.post(f"/admin/routes/{route_id}/stops", data={"route_name": "Demo 9 Updated",
        "origin": "Start", "destination": "Finish", "total_distance_km": "6", "route_is_active": "on",
        f"sequence_{a_id}": "2", f"name_{a_id}": "Stop A", f"fare_{a_id}": "2.50",
        f"sequence_{b_id}": "1", f"name_{b_id}": "Stop B", f"fare_{b_id}": "0"})
    assert reordered.status_code == 302
    with app.app_context():
        route = db.session.get(Route, route_id)
        rows = RouteStop.query.filter_by(route_id=route_id).order_by(RouteStop.stop_sequence).all()
        assert route.origin == "Start" and route.total_distance_km == 6
        assert [row.stop.stop_code for row in rows] == ["D9-B", "D9-A"]
        assert [row.fare_from_origin_paise for row in rows] == [0, 250]
    invalid = client.post(f"/admin/routes/{route_id}/stops", data={"route_name": "Demo",
        "origin": "A", "destination": "B", "total_distance_km": "1",
        f"sequence_{a_id}": "1", f"name_{a_id}": "A", f"fare_{a_id}": "5",
        f"sequence_{b_id}": "1", f"name_{b_id}": "B", f"fare_{b_id}": "1"}, follow_redirects=True)
    assert "Stop order numbers must be unique" in invalid.get_data(as_text=True)


def test_admin_ticket_and_payment_records_are_reachable_and_secrets_not_rendered(app, client):
    sign_in_admin(app, client)
    with app.app_context():
        bus = Bus.query.first()
        bus.bus_number = "401M"
        stops = []
        for seq, fare in ((1, 0), (2, 500)):
            stop = Stop(stop_code=f"p9-{seq}", stop_name=f"P9 Stop {seq}")
            db.session.add(stop)
            db.session.flush()
            db.session.add(RouteStop(route_id=bus.current_route_id, stop_id=stop.id,
                stop_sequence=seq, fare_from_origin_paise=fare))
            stops.append(stop)
        passenger = User(username="p9-buyer", full_name="Ticket owner", role="passenger")
        passenger.set_password("BuyerPass!123")
        db.session.add(passenger)
        db.session.commit()
        bus_number, stop_ids, passenger_id = bus.bus_number, [s.id for s in stops], passenger.id
    checkout = PaymentService.create_checkout(bus_number, stop_ids[0], stop_ids[1], passenger_id)
    PaymentService.simulate(checkout["payment_reference"], "success")
    with app.app_context():
        payment = Payment.query.one()
        payment.provider_signature = "must-not-render-secret-signature"
        db.session.commit()
    tickets = client.get("/admin/tickets")
    payments = client.get("/admin/payments")
    assert tickets.status_code == payments.status_code == 200
    assert "TKT-" in tickets.get_data(as_text=True) and "VALID" in tickets.get_data(as_text=True)
    payment_html = payments.get_data(as_text=True)
    assert "Ticket owner" in payment_html and "Paid" in payment_html
    assert "must-not-render-secret-signature" not in payment_html


def test_responsive_layout_and_navigation_links_are_present(app, client):
    sign_in_admin(app, client)
    for path in ["/", "/route", "/about", "/admin/dashboard", "/admin/bus", "/admin/routes",
                 "/admin/fares", "/admin/location", "/admin/tickets", "/admin/payments"]:
        response = client.get(path)
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert '<meta name="viewport" content="width=device-width, initial-scale=1.0">' in html
        # Bootstrap responsive grids and scrollable tables provide the mobile/tablet layout rules.
        assert "container" in html
    dashboard = client.get("/admin/dashboard").get_data(as_text=True)
    assert "row-cols-sm-2" in dashboard and "row-cols-xl-5" in dashboard
    assert "Admin tools" in dashboard and "Manage bus / QR" in dashboard
    route_page = client.get("/admin/routes").get_data(as_text=True)
    assert "col-lg-6" in route_page
    payment_page = client.get("/admin/payments").get_data(as_text=True)
    assert "table-responsive" in payment_page
    # Confirm internal navigation URLs rendered by url_for map to registered endpoints.
    hrefs = re.findall(r'href="(/[^"#?]*)', dashboard)
    for href in hrefs:
        if href.startswith("/static/") or href == "/":
            continue
        assert client.get(href).status_code != 404, href
