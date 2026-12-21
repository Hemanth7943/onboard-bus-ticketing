"""Phase 5 server-side sample fare calculation and route validation."""
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.bus import Bus
from app.models.route import RouteStop, Stop
from app.models.user import User
from app.services.fare_service import (
    FareConfigurationError, FareError, FareService, paise_to_rupees, rupees_to_paise,
)


def fare_setup():
    bus = Bus.query.first()
    bus.bus_number = "401M"
    bus.status = "active"
    rows, stops = [], []
    for index, paise in enumerate((0, 650, 1250, 3000), start=1):
        stop = Stop(stop_code=f"P5-{index}", stop_name=f"Fare Stop {index}")
        db.session.add(stop)
        db.session.flush()
        row = RouteStop(route_id=bus.current_route_id, stop_id=stop.id, stop_sequence=index,
                        fare_from_origin_paise=paise)
        db.session.add(row)
        rows.append(row)
        stops.append(stop)
    db.session.commit()
    return bus, rows, stops


def test_multiple_journeys_use_cumulative_sample_fares_in_paise(app):
    with app.app_context():
        bus, _, stops = fare_setup()
        short = FareService.quote(bus, stops[0].id, stops[1].id)
        middle = FareService.quote(bus, stops[1].id, stops[2].id)
        long = FareService.quote(bus, stops[1].id, stops[3].id)
        assert [short["amount_paise"], middle["amount_paise"], long["amount_paise"]] == [650, 600, 2350]
        assert long["amount_rupees"] == "23.50"
        assert "Sample/demo" in long["fare_label"]


@pytest.mark.parametrize("source_index,destination_index", [(3, 0), (1, 1)])
def test_invalid_stop_pairs_are_rejected(app, source_index, destination_index):
    with app.app_context():
        bus, _, stops = fare_setup()
        if source_index == destination_index:
            with pytest.raises(FareError, match="different"):
                FareService.quote(bus, stops[source_index].id, stops[destination_index].id)
        elif source_index > destination_index:
            with pytest.raises(FareError, match="after the source"):
                FareService.quote(bus, stops[source_index].id, stops[destination_index].id)


def test_stops_outside_assigned_route_are_rejected(app):
    with app.app_context():
        bus, _, stops = fare_setup()
        foreign = Stop(stop_code="P5-OUT", stop_name="Not on route")
        db.session.add(foreign)
        db.session.commit()
        with pytest.raises(FareError, match="belong to this bus"):
            FareService.quote(bus, stops[0].id, foreign.id)


def test_quote_api_rejects_same_and_reverse_pairs_and_reports_missing_configuration(app, client):
    with app.app_context():
        bus, rows, stops = fare_setup()
        payload = {"bus_number": bus.bus_number, "source_stop_id": stops[0].id,
                   "destination_stop_id": stops[0].id}
        assert client.post("/api/v1/fare/quote", json=payload).status_code == 400
        payload["source_stop_id"], payload["destination_stop_id"] = stops[3].id, stops[1].id
        assert client.post("/api/v1/fare/quote", json=payload).status_code == 400
        rows[1].fare_from_origin_paise = None
        db.session.commit()
        payload["source_stop_id"], payload["destination_stop_id"] = stops[0].id, stops[3].id
        response = client.post("/api/v1/fare/quote", json=payload)
        assert response.status_code == 503
        assert response.get_json()["error"] == "fare_configuration"


def test_quote_endpoint_ignores_client_fare_and_route_manipulation(app, client):
    with app.app_context():
        bus, _, stops = fare_setup()
        response = client.post("/api/v1/fare/quote", json={
            "bus_number": bus.bus_number, "source_stop_id": stops[0].id,
            "destination_stop_id": stops[2].id, "fare_amount": 0.01,
            "amount_paise": 1, "route_id": -500,
        })
        assert response.status_code == 200
        assert response.get_json()["amount_paise"] == 1250
        assert response.get_json()["route_code"] == bus.current_route.route_code


@pytest.mark.parametrize("bad_values", [(None, 650, 1250, 3000), (0, -1, 1250, 3000), (0, 900, 800, 3000)])
def test_missing_or_invalid_fare_configuration_fails_closed(app, bad_values):
    with app.app_context():
        bus, rows, stops = fare_setup()
        for row, value in zip(rows, bad_values):
            row.fare_from_origin_paise = value
        db.session.commit()
        with pytest.raises(FareConfigurationError):
            FareService.quote(bus, stops[0].id, stops[3].id)


def test_currency_conversion_rounds_half_up_to_paise():
    assert rupees_to_paise(Decimal("1.005")) == 101
    assert rupees_to_paise("12.34") == 1234
    assert paise_to_rupees(1234) == "12.34"
    with pytest.raises(ValueError):
        rupees_to_paise("NaN")


def test_quote_page_uses_server_response_and_labels_sample_fare(app, client):
    with app.app_context():
        bus, _, stops = fare_setup()
        page = client.get("/board").get_data(as_text=True)
        script = client.get("/static/js/boarding.js").get_data(as_text=True)
        quote = client.post("/api/v1/fare/quote", json={"bus_number": bus.bus_number,
            "source_stop_id": stops[1].id, "destination_stop_id": stops[3].id}).get_json()
        assert "sample/demo fare" in page
        assert "api/v1/fare/quote" in script
        assert "quote.amount_rupees" in script
        assert quote["amount_paise"] == 2350 and quote["amount_rupees"] == "23.50"
        assert "fare_amount:" not in script and "amount_paise:" not in script


def test_admin_can_configure_sample_fares_and_reject_decreasing_values(app, client):
    with app.app_context():
        bus, rows, _ = fare_setup()
        admin = User(username="fare-admin", full_name="Fare Admin", role="admin", email="fareadmin@example.com")
        admin.set_password("FareAdminPassword123")
        db.session.add(admin)
        db.session.commit()
        admin_id = admin.id
        row_ids = [row.id for row in rows]
    with client.session_transaction() as session:
        session["_user_id"] = str(admin_id)
        session["_fresh"] = True
    page = client.get("/admin/fares")
    assert page.status_code == 200 and "sample/demo fares" in page.get_data(as_text=True)
    with app.app_context():
        from app.models.route import Route
        route_id = Route.query.first().id
    form = {"route_id": str(route_id), "csrf_token": "test"}
    form.update({f"fare_{row_id}": value for row_id, value in zip(row_ids, ("0.00", "7.00", "13.50", "31.25"))})
    saved = client.post("/admin/fares", data=form)
    assert saved.status_code == 302
    with app.app_context():
        assert [row.fare_from_origin_paise for row in RouteStop.query.order_by(RouteStop.stop_sequence).all()] == [0, 700, 1350, 3125]
        assert [row.stage_fare for row in RouteStop.query.order_by(RouteStop.stop_sequence).all()] == [0.0, 7.0, 13.5, 31.25]
    bad_form = dict(form)
    bad_form[f"fare_{row_ids[2]}"] = "1.00"
    rejected = client.post("/admin/fares", data=bad_form)
    assert rejected.status_code == 302
    with app.app_context():
        assert RouteStop.query.filter_by(id=row_ids[2]).one().fare_from_origin_paise == 1350
