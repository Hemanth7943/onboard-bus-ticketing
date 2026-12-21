"""Phase 4 bus QR lookup and route selection validation."""
import re

from app.extensions import db
from app.models.bus import Bus
from app.models.route import Route, RouteStop, Stop


def setup_route(client_app):
    bus = Bus.query.first()
    bus.bus_number = "401M"
    bus.status = "active"
    bus.qr_token = "secure_test_token_8Q4z"
    route = bus.current_route
    stops = []
    for index in range(3):
        stop = Stop(stop_code=f"P4-{index}", stop_name=f"Phase 4 Stop {index + 1}")
        db.session.add(stop)
        db.session.flush()
        db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=index + 1))
        stops.append(stop)
    db.session.commit()
    return bus, route, stops


def test_valid_bus_qr_resolves_database_route_and_ordered_stops(app, client):
    with app.app_context():
        bus, route, stops = setup_route(app)
        token = bus.qr_token
        response = client.get(f"/api/v1/bus-qr/{token}")
        assert response.status_code == 200
        data = response.get_json()
        assert data["bus"]["number"] == "401M"
        assert data["route"]["code"] == route.route_code
        assert [s["id"] for s in data["stops"]] == [s.id for s in stops]


def test_unknown_and_malformed_qr_tokens_are_rejected(app, client):
    with app.app_context():
        setup_route(app)
        for token in ("unknown-token", "bad token"):
            response = client.get(f"/api/v1/bus-qr/{token}")
            assert response.status_code in (400, 404)
            assert response.get_json()["error"] == "invalid_qr"


def test_inactive_bus_qr_is_rejected(app, client):
    with app.app_context():
        bus, _, _ = setup_route(app)
        bus.status = "inactive"
        db.session.commit()
        response = client.get(f"/api/v1/bus-qr/{bus.qr_token}")
        assert response.status_code == 409
        assert response.get_json()["error"] == "inactive_bus"


def test_route_selection_validation_checks_stop_membership_identity_and_direction(app, client):
    with app.app_context():
        bus, _, stops = setup_route(app)
        base = {"bus_number": bus.bus_number}
        valid = client.post("/api/v1/route-selection/validate", json={**base,
            "source_stop_id": stops[0].id, "destination_stop_id": stops[2].id})
        assert valid.status_code == 200 and valid.get_json()["valid"]
        same = client.post("/api/v1/route-selection/validate", json={**base,
            "source_stop_id": stops[0].id, "destination_stop_id": stops[0].id})
        assert same.status_code == 400 and same.get_json()["error"] == "same_stop"
        reverse = client.post("/api/v1/route-selection/validate", json={**base,
            "source_stop_id": stops[2].id, "destination_stop_id": stops[0].id})
        assert reverse.status_code == 400 and reverse.get_json()["error"] == "wrong_direction"
        foreign_stop = Stop(stop_code="P4-foreign", stop_name="Not on route")
        db.session.add(foreign_stop)
        db.session.commit()
        outside = client.post("/api/v1/route-selection/validate", json={**base,
            "source_stop_id": stops[0].id, "destination_stop_id": foreign_stop.id})
        assert outside.status_code == 400 and outside.get_json()["error"] == "stop_not_on_route"


def test_browser_cannot_override_assigned_route_and_manual_selection_is_backend_resolved(app, client):
    with app.app_context():
        bus, route, stops = setup_route(app)
        selected = client.post("/api/v1/bus-selection", json={"bus_number": "401M"})
        assert selected.status_code == 200
        assert selected.get_json()["route"]["id"] == route.id
        bad = client.post("/api/v1/route-selection/validate", json={"bus_number": "401M",
            "route_id": -1234, "source_stop_id": stops[0].id, "destination_stop_id": stops[1].id})
        assert bad.status_code == 200 and bad.get_json()["route_id"] == route.id


def test_printable_qr_and_browser_fallback_ui(app, client):
    with app.app_context():
        bus, _, _ = setup_route(app)
        response = client.get("/bus/401M/qr")
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "qrcode.min.js" in html and "401M" in html
        assert f"token={bus.qr_token}" in html
        board = client.get("/board")
        assert "Manual bus selection" in board.get_data(as_text=True)
        script = app.test_client().get("/static/js/boarding.js").get_data(as_text=True)
        assert "Camera permission or device unavailable" in script
        assert "QR code is invalid or unknown" in script
        assert "searchParams.get('token')" in script
        assert "html5-qrcode" in board.get_data(as_text=True)


def test_seeded_demo_bus_gets_unique_non_guessable_token(app):
    # Verify seeding creates a token with sufficient entropy instead of a bus-number-derived value.
    from seed_demo_data import seed_demo_data
    with app.app_context():
        seed_demo_data(app=app)
        bus = Bus.query.filter_by(bus_number="401M").first()
        assert bus.qr_token and len(bus.qr_token) >= 40
        assert not re.fullmatch(r"401M", bus.qr_token)
        assert Bus.query.filter_by(qr_token=bus.qr_token).count() == 1
        assert "qr_token" not in bus.to_dict()
