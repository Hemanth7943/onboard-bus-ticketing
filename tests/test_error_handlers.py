"""Tests for custom error handlers (400, 403, 404, 500)."""


def test_404_html_response_for_web_routes(client):
    """Verify missing web page returns 404 and renders 404.html template."""
    response = client.get("/non-existent-page-url", headers={"Accept": "text/html"})
    assert response.status_code == 404
    html = response.get_data(as_text=True)
    assert "404" in html
    assert "Page or Route Not Found" in html


def test_404_json_response_for_api_routes(client):
    """Verify missing API route returns structured 404 JSON."""
    response = client.get("/api/v1/non-existent-endpoint", headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert response.is_json
    data = response.get_json()
    assert data["status_code"] == 404
    assert data["error"] == "Not Found"


def test_400_bad_request_handler(app):
    """Verify 400 Bad Request triggers custom error handlers."""
    from werkzeug.exceptions import BadRequest

    @app.route("/test-bad-request")
    def trigger_400():
        raise BadRequest("Invalid test parameter")

    client = app.test_client()

    # Web HTML request
    resp_html = client.get("/test-bad-request", headers={"Accept": "text/html"})
    assert resp_html.status_code == 400
    assert "400" in resp_html.get_data(as_text=True)

    # API JSON request
    resp_json = client.get("/test-bad-request", headers={"Accept": "application/json"})
    assert resp_json.status_code == 400
    assert resp_json.is_json
    assert resp_json.get_json()["error"] == "Bad Request"


def test_500_internal_server_error_handler(app):
    """Verify 500 Internal Server Error triggers custom error handlers."""
    from werkzeug.exceptions import InternalServerError

    @app.route("/test-internal-error")
    def trigger_500():
        raise InternalServerError("Simulated server failure")

    client = app.test_client()

    # Web HTML request
    resp_html = client.get("/test-internal-error", headers={"Accept": "text/html"})
    assert resp_html.status_code == 500
    assert "500" in resp_html.get_data(as_text=True)

    # API JSON request
    resp_json = client.get("/test-internal-error", headers={"Accept": "application/json"})
    assert resp_json.status_code == 500
    assert resp_json.is_json
    assert resp_json.get_json()["error"] == "Internal Server Error"

