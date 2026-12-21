"""Tests for health-check and API endpoints."""

from app.services.system_service import SystemService


def test_api_health_check_endpoint(client):
    """Verify /api/v1/health returns HTTP 200 and healthy JSON diagnostics."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.is_json

    data = response.get_json()
    assert data["status"] == "healthy"
    assert "project_name" in data
    assert data["route_code"] == "401M"
    assert data["college_prototype"] is True
    assert data["services"]["database"]["status"] == "connected"
    assert data["services"]["ticketing_engine"]["status"] == "active"


def test_top_level_health_check_alias(client):
    """Verify root /health alias also returns HTTP 200 and consistent diagnostics."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.is_json

    data = response.get_json()
    assert data["status"] == "healthy"
    assert data["route_code"] == "401M"


def test_api_bus_info_endpoint(client):
    """Verify /api/v1/bus-info returns BMTC 401M data."""
    response = client.get("/api/v1/bus-info")
    assert response.status_code == 200
    assert response.is_json

    data = response.get_json()
    assert "route" in data
    assert data["route"]["route_code"] == "401M"
    assert "stages" in data
    assert len(data["stages"]) > 0
    assert "demo_bus" in data


def test_health_check_reports_degraded_when_db_down(app, client, monkeypatch):
    """Verify health endpoint reports degraded status when database is unreachable."""
    def broken_connection():
        return {
            "status": "disconnected",
            "dialect": "unavailable",
            "error": "Simulated connection refused",
        }

    monkeypatch.setattr(SystemService, "check_database_connection", broken_connection)

    response = client.get("/api/v1/health")
    assert response.status_code == 503
    data = response.get_json()
    assert data["status"] == "degraded"
    assert data["services"]["database"]["status"] == "disconnected"
