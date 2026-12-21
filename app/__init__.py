"""Application factory module for the On-Board Digital Bus Ticketing System.

Initializes Flask with MVC separation, service layers, extensions, and blueprints.
"""

from datetime import datetime
from flask import Flask
from config import get_config, Config
from app.extensions import db, migrate, login_manager, csrf
from app.controllers import (
    main_bp,
    api_bp,
    auth_bp,
    passenger_bp,
    admin_bp,
    register_error_handlers,
)
from app.commands import register_commands


def create_app(config_name: str | type[Config] | None = None) -> Flask:
    """Create and configure an instance of the Flask application.

    Args:
        config_name: Configuration mode name ('development', 'testing', 'production')
                     or a custom configuration class.

    Returns:
        Configured Flask application instance.
    """
    app = Flask(__name__, instance_relative_config=True)

    # 1. Resolve and load configuration
    if isinstance(config_name, type) and issubclass(config_name, Config):
        cfg = config_name
    elif isinstance(config_name, str):
        cfg = get_config(config_name)
    elif config_name is None:
        cfg = get_config()
    else:
        cfg = config_name

    app.config.from_object(cfg)

    # Validate environment-specific rules (e.g. fail-fast production secrets check)
    if hasattr(cfg, "init_app"):
        cfg.init_app(app)

    # 2. Initialize Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # 3. Register Blueprints (Controllers)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(passenger_bp)
    app.register_blueprint(admin_bp)

    @app.before_request
    def expire_due_tickets():
        # Persist arrival-based expiry on ordinary server traffic; operations may
        # also schedule the `expire-tickets` CLI command for quiet periods.
        from sqlalchemy.exc import SQLAlchemyError
        from app.services.expiry_service import ExpiryService
        try:
            ExpiryService.expire_due()
        except SQLAlchemyError:
            # Preserve diagnostics and normal routing during a temporary DB outage.
            db.session.rollback()

    # 4. Register Custom Error Handlers
    register_error_handlers(app)

    # 5. Register Custom CLI Commands
    register_commands(app)

    # 6. Global Template Context Processors
    @app.context_processor
    def inject_global_template_vars():
        return {
            "project_name": app.config.get("PROJECT_NAME", "On-Board Digital Bus Ticketing System"),
            "project_version": app.config.get("PROJECT_VERSION", "1.0.0"),
            "demo_bus_route": app.config.get("DEMO_BUS_ROUTE", "401M"),
            "demo_bus_name": app.config.get("DEMO_BUS_NAME", "BMTC Route 401M"),
            "college_prototype": app.config.get("COLLEGE_PROTOTYPE_MODE", True),
            "current_year": datetime.now().year,
        }

    return app
