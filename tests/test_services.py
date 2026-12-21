"""Tests for isolated business service layers (BusService and SystemService)."""

from app.services.bus_service import BusService
from app.services.system_service import SystemService


def test_bus_service_route_details(app):
    """Verify BusService retrieves BMTC 401M route details."""
    details = BusService.get_route_details()
    assert details["route_code"] == "401M"
    assert "Yeshwantpur" in details["origin"] or "Yeshwantpur" in details["route_name"]
    assert "Kengeri" in details["destination"] or "Kengeri" in details["route_name"]


def test_bus_service_stages(app):
    """Verify BusService retrieves stages with valid ordering and fares."""
    stages = BusService.get_stages()
    assert len(stages) >= 5
    first_stage = stages[0]
    assert "name" in first_stage
    assert "fare" in first_stage or "base_fare" in first_stage


def test_system_service_health_status(app):
    """Verify SystemService aggregates system health status."""
    status = SystemService.get_health_status()
    assert status["status"] == "healthy"
    assert status["college_prototype"] is True
    assert status["route_code"] == "401M"
    assert status["services"]["database"]["status"] == "connected"
