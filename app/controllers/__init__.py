"""Controllers package initialization exporting all route blueprints."""

from app.controllers.main_controller import main_bp
from app.controllers.api_controller import api_bp
from app.controllers.auth_controller import auth_bp
from app.controllers.passenger_controller import passenger_bp
from app.controllers.admin_controller import admin_bp
from app.controllers.errors import register_error_handlers

__all__ = [
    "main_bp",
    "api_bp",
    "auth_bp",
    "passenger_bp",
    "admin_bp",
    "register_error_handlers",
]
