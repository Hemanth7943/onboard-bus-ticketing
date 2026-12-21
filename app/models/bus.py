"""Bus and BusLocationEvent domain models."""

from datetime import datetime, timezone
from app.extensions import db
from app.models.base import BaseModel


class Bus(BaseModel):
    """Bus fleet asset operating on transit routes."""

    __tablename__ = "buses"

    bus_number = db.Column(db.String(30), unique=True, nullable=False, index=True)
    registration_number = db.Column(db.String(30), unique=True, nullable=False, index=True)
    fleet_code = db.Column(db.String(50), nullable=True, index=True)
    depot = db.Column(db.String(80), default="Depot-08 (Yeshwantpur)", nullable=False)
    bus_model = db.Column(db.String(80), default="BMTC Suvarna / Midi Standard", nullable=False)
    seating_capacity = db.Column(db.Integer, default=42, nullable=False)
    standing_capacity = db.Column(db.Integer, default=20, nullable=False)
    status = db.Column(db.String(20), default="active", nullable=False, index=True)  # 'active', 'maintenance', 'inactive'
    qr_token = db.Column(db.String(64), unique=True, nullable=True, index=True)

    # Foreign key to Route
    current_route_id = db.Column(
        db.Integer,
        db.ForeignKey("routes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Relationships
    current_route = db.relationship("Route", back_populates="buses")
    location_events = db.relationship(
        "BusLocationEvent",
        back_populates="bus",
        cascade="all, delete-orphan",
        order_by="desc(BusLocationEvent.timestamp)",
    )
    tickets = db.relationship("Ticket", back_populates="bus")

    def __init__(self, **kwargs):
        # Support Phase 1 parameter names
        if "route_id" in kwargs and "current_route_id" not in kwargs:
            kwargs["current_route_id"] = kwargs.pop("route_id")
        if "bus_number" not in kwargs and "registration_number" in kwargs:
            kwargs["bus_number"] = kwargs["registration_number"]
        if "fleet_number" in kwargs and "fleet_code" not in kwargs:
            kwargs["fleet_code"] = kwargs.pop("fleet_number")
        super().__init__(**kwargs)

    @property
    def fleet_number(self):
        """Compatibility accessor for fleet_code."""
        return self.fleet_code

    @fleet_number.setter
    def fleet_number(self, value):
        self.fleet_code = value

    # Compatibility alias: bus.route -> bus.current_route
    @property
    def route(self):
        """Compatibility accessor matching current_route."""
        return self.current_route

    @route.setter
    def route(self, value):
        self.current_route = value

    @property
    def route_id(self):
        """Compatibility accessor matching current_route_id."""
        return self.current_route_id

    @route_id.setter
    def route_id(self, value):
        self.current_route_id = value

    def __repr__(self) -> str:
        return f"<Bus {self.bus_number} / {self.registration_number} ({self.status})>"

    def to_dict(self) -> dict:
        """Serialize public bus fields without exposing the private QR credential."""
        data = super().to_dict()
        data.pop("qr_token", None)
        return data


class BusLocationEvent(BaseModel):
    """GPS location telemetry and stop event recording for in-service buses."""

    __tablename__ = "bus_location_events"

    bus_id = db.Column(
        db.Integer,
        db.ForeignKey("buses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    route_id = db.Column(
        db.Integer,
        db.ForeignKey("routes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    current_stop_id = db.Column(
        db.Integer,
        db.ForeignKey("stops.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    speed_kmh = db.Column(db.Float, nullable=True)
    event_type = db.Column(
        db.String(40),
        default="gps_ping",
        nullable=False,
        index=True,
    )  # 'gps_ping', 'stop_arrival', 'stop_departure', 'terminal_start', 'terminal_end'
    timestamp = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    # Relationships
    bus = db.relationship("Bus", back_populates="location_events")
    route = db.relationship("Route", back_populates="location_events")
    current_stop = db.relationship("Stop")

    def __repr__(self) -> str:
        return f"<BusLocationEvent Bus:{self.bus_id} {self.event_type} @ {self.timestamp}>"
