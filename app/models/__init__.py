"""Models package initialization exporting all Phase 2 domain models."""

from app.models.base import BaseModel
from app.models.user import User, load_user
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus, BusLocationEvent
from app.models.ticket import Ticket, Payment
from app.models.eligibility import EligibilityRecord

# Backwards compatibility aliases for Phase 1 components
BusRoute = Route
RouteStage = RouteStop

__all__ = [
    "BaseModel",
    "User",
    "load_user",
    "Route",
    "Stop",
    "RouteStop",
    "Bus",
    "BusLocationEvent",
    "Ticket",
    "Payment",
    "EligibilityRecord",
    "BusRoute",
    "RouteStage",
]
