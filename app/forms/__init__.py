"""Forms package initialization."""

from app.forms.auth_forms import (
    PassengerRegistrationForm,
    LoginForm,
    PassengerProfileForm,
    normalize_mobile,
)

__all__ = [
    "PassengerRegistrationForm",
    "LoginForm",
    "PassengerProfileForm",
    "normalize_mobile",
]
