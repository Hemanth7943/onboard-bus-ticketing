"""User model module for authentication, role management, and passenger profiles."""

from datetime import date
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db, login_manager
from app.models.base import BaseModel


class User(UserMixin, BaseModel):
    """User account model for passengers, conductors, and administrators."""

    __tablename__ = "users"

    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=True, index=True)
    mobile_number = db.Column(db.String(15), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(
        db.String(20),
        nullable=False,
        default="passenger",
        index=True,
    )  # 'passenger', 'conductor', 'admin'
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), nullable=True)  # 'male', 'female', 'other', 'prefer_not_to_say'
    preferred_language = db.Column(db.String(10), default="en", nullable=False)  # 'en', 'kn', 'hi'
    emergency_contact = db.Column(db.String(15), nullable=True)
    is_active_account = db.Column(db.Boolean, default=True, nullable=False)

    # Relationships
    tickets = db.relationship(
        "Ticket",
        foreign_keys="Ticket.passenger_id",
        back_populates="passenger",
        lazy="dynamic",
    )
    issued_tickets = db.relationship(
        "Ticket",
        foreign_keys="Ticket.conductor_id",
        back_populates="conductor",
        lazy="dynamic",
    )

    def __init__(self, **kwargs):
        # Backwards compatibility: phone_number -> mobile_number
        if "phone_number" in kwargs and "mobile_number" not in kwargs:
            kwargs["mobile_number"] = kwargs.pop("phone_number")
        # If username not provided, fallback to mobile_number or email
        if "username" not in kwargs or not kwargs["username"]:
            kwargs["username"] = kwargs.get("mobile_number") or kwargs.get("email")

        super().__init__(**kwargs)
        if "is_active_account" not in kwargs:
            self.is_active_account = True

    # Compatibility alias for phone_number
    @property
    def phone_number(self) -> str | None:
        """Alias for mobile_number."""
        return self.mobile_number

    @phone_number.setter
    def phone_number(self, value: str | None):
        self.mobile_number = value

    def set_password(self, password: str) -> None:
        """Hash and store user password using Werkzeug's secure hashing."""
        if not password or len(password.strip()) == 0:
            raise ValueError("Password cannot be empty.")
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify candidate password against stored secure hash."""
        if not self.password_hash or not password:
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:
        """Flask-Login active status hook."""
        return bool(self.is_active_account if self.is_active_account is not None else True)

    def is_admin(self) -> bool:
        """Check if user holds administrative privileges."""
        return self.role == "admin"

    def is_conductor(self) -> bool:
        """Check if user is a BMTC conductor."""
        return self.role == "conductor"

    def is_passenger(self) -> bool:
        """Check if user is a registered transit passenger."""
        return self.role == "passenger"

    def to_dict(self, include_sensitive: bool = False) -> dict:
        """Serialize user data, excluding password hashes by default."""
        data = super().to_dict()
        if not include_sensitive:
            data.pop("password_hash", None)
        if self.date_of_birth and isinstance(self.date_of_birth, date):
            data["date_of_birth"] = self.date_of_birth.isoformat()
        return data

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    """Flask-Login user loader callback."""
    if not user_id:
        return None
    try:
        return db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None
