"""Ticket and Payment domain models."""

from datetime import datetime, timezone
from app.extensions import db
from app.models.base import BaseModel


class Ticket(BaseModel):
    """Digital transit ticket issued to a passenger."""

    __tablename__ = "tickets"

    ticket_number = db.Column(db.String(64), unique=True, nullable=False, index=True)
    qr_token = db.Column(db.String(64), unique=True, nullable=True, index=True)
    bus_id = db.Column(
        db.Integer,
        db.ForeignKey("buses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    route_id = db.Column(
        db.Integer,
        db.ForeignKey("routes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_stop_id = db.Column(
        db.Integer,
        db.ForeignKey("stops.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    destination_stop_id = db.Column(
        db.Integer,
        db.ForeignKey("stops.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    passenger_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id", ondelete="SET NULL", use_alter=True,
                                                     name="fk_tickets_payment_id_payments"), nullable=True, index=True)
    conductor_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    fare_amount = db.Column(db.Float, nullable=False)
    fare_amount_paise = db.Column(db.Integer, nullable=True)
    is_zero_fare = db.Column(db.Boolean, default=False, nullable=False, server_default="0")
    passenger_count = db.Column(db.Integer, default=1, nullable=False)
    status = db.Column(
        db.String(20),
        default="issued",
        nullable=False,
        index=True,
    )  # Internal ticket state; passenger display is only VALID or EXPIRED.
    qr_code_payload = db.Column(db.Text, nullable=True)
    issued_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    expires_at = db.Column(
        db.DateTime,
        nullable=True,
    )
    destination_arrived_at = db.Column(
        db.DateTime,
        nullable=True,
    )

    __table_args__ = (
        db.CheckConstraint("fare_amount >= 0", name="chk_ticket_fare_positive"),
        db.CheckConstraint("passenger_count >= 1", name="chk_ticket_passengers_positive"),
    )

    # Relationships
    bus = db.relationship("Bus", back_populates="tickets")
    route = db.relationship("Route", back_populates="tickets")
    source_stop = db.relationship("Stop", foreign_keys=[source_stop_id])
    destination_stop = db.relationship("Stop", foreign_keys=[destination_stop_id])
    passenger = db.relationship("User", foreign_keys=[passenger_id], back_populates="tickets")
    conductor = db.relationship("User", foreign_keys=[conductor_id], back_populates="issued_tickets")
    payments = db.relationship(
        "Payment",
        back_populates="ticket",
        cascade="all, delete-orphan",
        foreign_keys="Payment.ticket_id",
    )
    booking_payment = db.relationship("Payment", back_populates="issued_tickets", foreign_keys=[payment_id])

    def to_dict(self) -> dict:
        """Serialize ticket details with embedded route and stop information."""
        data = super().to_dict()
        data["ticket_status"] = self.status
        if self.source_stop:
            data["source_stop_name"] = self.source_stop.stop_name
        if self.destination_stop:
            data["destination_stop_name"] = self.destination_stop.stop_name
        if self.route:
            data["route_code"] = self.route.route_code
        if self.bus:
            data["bus_number"] = self.bus.bus_number
            data["registration_number"] = self.bus.registration_number
        return data

    def __repr__(self) -> str:
        return f"<Ticket {self.ticket_number} (Fare: Rs.{self.fare_amount}, Status: {self.status})>"


class Payment(BaseModel):
    """Transaction payment recorded against an issued ticket."""

    __tablename__ = "payments"

    payment_reference = db.Column(db.String(64), unique=True, nullable=False, index=True)
    ticket_id = db.Column(
        db.Integer,
        db.ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    passenger_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    bus_id = db.Column(db.Integer, db.ForeignKey("buses.id", ondelete="RESTRICT"), nullable=True, index=True)
    route_id = db.Column(db.Integer, db.ForeignKey("routes.id", ondelete="RESTRICT"), nullable=True, index=True)
    source_stop_id = db.Column(db.Integer, db.ForeignKey("stops.id", ondelete="RESTRICT"), nullable=True, index=True)
    destination_stop_id = db.Column(db.Integer, db.ForeignKey("stops.id", ondelete="RESTRICT"), nullable=True, index=True)
    amount = db.Column(db.Float, nullable=False)
    amount_paise = db.Column(db.Integer, nullable=True)
    passenger_count = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    checkout_mode = db.Column(db.String(20), default="legacy", nullable=False)
    provider_order_id = db.Column(db.String(100), unique=True, nullable=True, index=True)
    provider_payment_id = db.Column(db.String(100), unique=True, nullable=True, index=True)
    provider_signature = db.Column(db.String(256), nullable=True)
    failure_reason = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(
        db.String(30),
        default="cash",
        nullable=False,
        index=True,
    )  # 'cash', 'upi', 'smart_card', 'qr_wallet'
    status = db.Column(
        db.String(20),
        default="completed",
        nullable=False,
        index=True,
    )  # payment status: 'pending', 'paid', 'failed', 'cancelled'
    transaction_time = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        db.CheckConstraint("amount >= 0", name="chk_payment_amount_positive"),
    )

    # Relationships
    ticket = db.relationship("Ticket", back_populates="payments", foreign_keys=[ticket_id], uselist=False)
    issued_tickets = db.relationship("Ticket", back_populates="booking_payment", foreign_keys="Ticket.payment_id", order_by="Ticket.id")
    passenger = db.relationship("User", foreign_keys=[passenger_id])
    bus = db.relationship("Bus", foreign_keys=[bus_id])
    route = db.relationship("Route", foreign_keys=[route_id])
    source_stop = db.relationship("Stop", foreign_keys=[source_stop_id])
    destination_stop = db.relationship("Stop", foreign_keys=[destination_stop_id])

    @property
    def payment_status(self):
        """Explicit alias clarifying this state is independent from Ticket.status."""
        return self.status

    @payment_status.setter
    def payment_status(self, value):
        self.status = value

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["payment_status"] = self.status
        data.pop("provider_signature", None)
        return data

    def __repr__(self) -> str:
        return f"<Payment {self.payment_reference}: Rs.{self.amount} via {self.payment_method} ({self.status})>"
