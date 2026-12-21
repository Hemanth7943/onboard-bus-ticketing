"""WTForms for passenger authentication, registration, and profile management."""

import re
from datetime import date
from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    PasswordField,
    BooleanField,
    DateField,
    SelectField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    Email,
    Optional,
    EqualTo,
    ValidationError,
    Regexp,
)
from app.models.user import User

# Indian 10-digit mobile regex pattern
MOBILE_REGEX = re.compile(r"^(?:\+91|91)?[6-9]\d{9}$")


def normalize_mobile(value: str | None) -> str | None:
    """Normalize Indian mobile number to canonical 10-digit string."""
    if not value:
        return None
    cleaned = re.sub(r"[\s\-]", "", value)
    if cleaned.startswith("+91"):
        cleaned = cleaned[3:]
    elif cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]
    return cleaned


class PassengerRegistrationForm(FlaskForm):
    """Registration form for new transit passengers."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Please enter your full name."),
            Length(min=2, max=100, message="Name must be between 2 and 100 characters."),
        ],
    )

    mobile_number = StringField(
        "Mobile Number",
        validators=[
            DataRequired(message="Mobile number is required for SMS and ticketing notifications."),
        ],
    )

    email = StringField(
        "Email Address (Optional)",
        validators=[
            Optional(),
            Regexp(
                r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$",
                message="Please provide a valid email address.",
            ),
            Length(max=120),
        ],
    )


    date_of_birth = DateField(
        "Date of Birth (Optional)",
        validators=[Optional()],
    )

    gender = SelectField(
        "Gender (Optional)",
        choices=[
            ("", "Select Gender (Optional)"),
            ("female", "Female"),
            ("male", "Male"),
            ("other", "Other"),
            ("prefer_not_to_say", "Prefer not to say"),
        ],
        validators=[Optional()],
    )

    preferred_language = SelectField(
        "Preferred Language",
        choices=[
            ("en", "English"),
            ("kn", "Kannada (ಕನ್ನಡ)"),
            ("hi", "Hindi (हिंदी)"),
        ],
        default="en",
    )

    emergency_contact = StringField(
        "Emergency Contact Number (Optional)",
        validators=[Optional()],
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, message="Password must be at least 8 characters long."),
        ],
    )

    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )

    submit = SubmitField("Create Passenger Account")

    def validate_mobile_number(self, field):
        """Validate mobile number format and uniqueness."""
        cleaned = normalize_mobile(field.data)
        if not cleaned or not re.match(r"^[6-9]\d{9}$", cleaned):
            raise ValidationError("Please enter a valid 10-digit Indian mobile number (e.g. 9876543210).")

        existing = User.query.filter_by(mobile_number=cleaned).first()
        if existing:
            raise ValidationError("This mobile number is already registered. Please log in.")

    def validate_email(self, field):
        """Validate email uniqueness if supplied."""
        if field.data and field.data.strip():
            email_val = field.data.strip().lower()
            existing = User.query.filter_by(email=email_val).first()
            if existing:
                raise ValidationError("This email address is already in use by another account.")

    def validate_date_of_birth(self, field):
        """Validate date of birth is not in the future and represents realistic age."""
        if field.data:
            today = date.today()
            if field.data > today:
                raise ValidationError("Date of birth cannot be in the future.")
            age = today.year - field.data.year - ((today.month, today.day) < (field.data.month, field.data.day))
            if age > 120 or age < 3:
                raise ValidationError("Please enter a realistic date of birth.")

    def validate_emergency_contact(self, field):
        """Validate emergency contact number format if supplied."""
        if field.data and field.data.strip():
            cleaned = normalize_mobile(field.data)
            if not cleaned or not re.match(r"^[6-9]\d{9}$", cleaned):
                raise ValidationError("Emergency contact must be a valid 10-digit mobile number.")


class LoginForm(FlaskForm):
    """Unified login form for passengers and administrators."""

    identifier = StringField(
        "Mobile Number or Username / Email",
        validators=[
            DataRequired(message="Please enter your mobile number, username, or email."),
        ],
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Please enter your password."),
        ],
    )

    remember_me = BooleanField("Remember Me")

    submit = SubmitField("Sign In")


class PassengerProfileForm(FlaskForm):
    """Profile editing form for authenticated passengers."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100),
        ],
    )

    email = StringField(
        "Email Address (Optional)",
        validators=[
            Optional(),
            Regexp(
                r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$",
                message="Please provide a valid email address.",
            ),
            Length(max=120),
        ],
    )


    date_of_birth = DateField(
        "Date of Birth (Optional)",
        validators=[Optional()],
    )

    gender = SelectField(
        "Gender (Optional)",
        choices=[
            ("", "Select Gender (Optional)"),
            ("female", "Female"),
            ("male", "Male"),
            ("other", "Other"),
            ("prefer_not_to_say", "Prefer not to say"),
        ],
        validators=[Optional()],
    )

    preferred_language = SelectField(
        "Preferred Language",
        choices=[
            ("en", "English"),
            ("kn", "Kannada (ಕನ್ನಡ)"),
            ("hi", "Hindi (हिंदी)"),
        ],
        default="en",
    )

    emergency_contact = StringField(
        "Emergency Contact (Optional)",
        validators=[Optional()],
    )

    submit = SubmitField("Save Profile Changes")

    def __init__(self, original_user=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.original_user = original_user

    def validate_email(self, field):
        """Ensure updated email is not claimed by another user."""
        if field.data and field.data.strip():
            email_val = field.data.strip().lower()
            existing = User.query.filter_by(email=email_val).first()
            if existing and (not self.original_user or existing.id != self.original_user.id):
                raise ValidationError("This email address is already claimed by another user.")

    def validate_date_of_birth(self, field):
        """Ensure date of birth is valid."""
        if field.data:
            today = date.today()
            if field.data > today:
                raise ValidationError("Date of birth cannot be in the future.")

    def validate_emergency_contact(self, field):
        """Validate emergency contact number format."""
        if field.data and field.data.strip():
            cleaned = normalize_mobile(field.data)
            if not cleaned or not re.match(r"^[6-9]\d{9}$", cleaned):
                raise ValidationError("Emergency contact must be a valid 10-digit mobile number.")
