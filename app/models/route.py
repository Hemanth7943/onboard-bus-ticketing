"""Route, Stop, and RouteStop domain models."""

from app.extensions import db
from app.models.base import BaseModel


class Route(BaseModel):
    """Transit route model (e.g., BMTC 401M)."""

    __tablename__ = "routes"

    route_code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    route_name = db.Column(db.String(150), nullable=False)
    origin = db.Column(db.String(100), nullable=False)
    destination = db.Column(db.String(100), nullable=False)
    total_distance_km = db.Column(db.Float, default=0.0, nullable=False)
    is_ac = db.Column(db.Boolean, default=False, nullable=False, server_default="0")
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)

    # Relationships
    route_stops = db.relationship(
        "RouteStop",
        back_populates="route",
        order_by="RouteStop.stop_sequence",
        cascade="all, delete-orphan",
    )
    buses = db.relationship(
        "Bus",
        back_populates="current_route",
    )
    tickets = db.relationship(
        "Ticket",
        back_populates="route",
    )
    location_events = db.relationship(
        "BusLocationEvent",
        back_populates="route",
    )

    def __init__(self, **kwargs):
        # Support Phase 1 parameter names
        if "distance_km" in kwargs and "total_distance_km" not in kwargs:
            kwargs["total_distance_km"] = kwargs.pop("distance_km")
        if "total_stages" in kwargs:
            kwargs.pop("total_stages")
        super().__init__(**kwargs)

    @property
    def distance_km(self) -> float:
        """Alias for total_distance_km."""
        return self.total_distance_km

    @distance_km.setter
    def distance_km(self, value: float):
        self.total_distance_km = value

    @property
    def total_stages(self) -> int:
        """Dynamic count of stops configured on this route."""
        return len(self.route_stops)

    def get_stops_ordered(self) -> list["Stop"]:
        """Retrieve stops on this route ordered by sequence."""
        return [rs.stop for rs in self.route_stops]

    def __repr__(self) -> str:
        return f"<Route {self.route_code}: {self.origin} -> {self.destination}>"


class Stop(BaseModel):
    """Bus stop / station model along transit corridors."""

    __tablename__ = "stops"

    stop_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    stop_name = db.Column(db.String(120), nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)

    # Relationships
    route_stops = db.relationship(
        "RouteStop",
        back_populates="stop",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Stop {self.stop_code}: {self.stop_name}>"


class RouteStop(BaseModel):
    """Junction table associating Routes and Stops with sequence, distance, and fares."""

    __tablename__ = "route_stops"

    route_id = db.Column(
        db.Integer,
        db.ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stop_id = db.Column(
        db.Integer,
        db.ForeignKey("stops.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stop_sequence = db.Column(db.Integer, nullable=False)
    distance_from_origin_km = db.Column(db.Float, default=0.0, nullable=False)
    stage_fare = db.Column(db.Float, default=0.0, nullable=False)
    # Cumulative sample fare from the route origin, stored as integer paise.
    fare_from_origin_paise = db.Column(db.Integer, nullable=True)

    __table_args__ = (
        db.UniqueConstraint("route_id", "stop_id", name="uq_route_stop"),
        db.UniqueConstraint("route_id", "stop_sequence", name="uq_route_sequence"),
        db.CheckConstraint("stop_sequence >= 1", name="chk_stop_sequence_positive"),
        db.CheckConstraint("distance_from_origin_km >= 0", name="chk_distance_positive"),
        db.CheckConstraint("stage_fare >= 0", name="chk_stage_fare_positive"),
    )

    # Relationships
    route = db.relationship("Route", back_populates="route_stops")
    stop = db.relationship("Stop", back_populates="route_stops")

    def __init__(self, **kwargs):
        # Support Phase 1 parameter names
        if "stage_number" in kwargs and "stop_sequence" not in kwargs:
            kwargs["stop_sequence"] = kwargs.pop("stage_number")
        if "base_fare" in kwargs and "stage_fare" not in kwargs:
            kwargs["stage_fare"] = kwargs.pop("base_fare")
        super().__init__(**kwargs)

    @property
    def stage_number(self) -> int:
        """Alias for stop_sequence."""
        return self.stop_sequence

    @stage_number.setter
    def stage_number(self, value: int):
        self.stop_sequence = value

    @property
    def base_fare(self) -> float:
        """Alias for stage_fare."""
        return self.stage_fare

    @base_fare.setter
    def base_fare(self, value: float):
        self.stage_fare = value

    def to_dict(self) -> dict:
        """Serialize route stop including embedded stop details."""
        data = super().to_dict()
        if self.stop:
            data["stop_name"] = self.stop.stop_name
            data["stop_code"] = self.stop.stop_code
            data["name"] = self.stop.stop_name
        data["stage_number"] = self.stop_sequence
        data["order"] = self.stop_sequence
        data["fare"] = self.stage_fare
        data["base_fare"] = self.stage_fare
        return data

    def __repr__(self) -> str:
        stop_name = self.stop.stop_name if self.stop else f"StopId:{self.stop_id}"
        return f"<RouteStop seq={self.stop_sequence} {stop_name} (Fare: Rs.{self.stage_fare})>"
