"""Service layer handling system health, diagnostics, and application status."""

from datetime import datetime, timezone
from sqlalchemy import text
from flask import current_app
from app.extensions import db


class SystemService:
    """Service encapsulating system diagnostic and health checks."""

    @classmethod
    def check_database_connection(cls) -> dict:
        """Verify database connectivity via lightweight ping query."""
        try:
            # Executes standard ping across SQLite or MySQL 8
            db.session.execute(text("SELECT 1"))
            dialect = db.engine.url.drivername if hasattr(db, "engine") and db.engine else "unknown"
            return {
                "status": "connected",
                "dialect": dialect,
                "error": None,
            }
        except Exception as exc:
            return {
                "status": "disconnected",
                "dialect": "unavailable",
                "error": str(exc),
            }

    @classmethod
    def get_health_status(cls) -> dict:
        """Aggregate health status of all core subsystems."""
        db_health = cls.check_database_connection()
        is_healthy = db_health["status"] == "connected"

        return {
            "status": "healthy" if is_healthy else "degraded",
            "project_name": current_app.config.get(
                "PROJECT_NAME", "On-Board Digital Bus Ticketing System"
            ),
            "version": current_app.config.get("PROJECT_VERSION", "1.0.0"),
            "demo_bus": current_app.config.get("DEMO_BUS_NAME", "BMTC Route 401M"),
            "route_code": current_app.config.get("DEMO_BUS_ROUTE", "401M"),
            "college_prototype": current_app.config.get("COLLEGE_PROTOTYPE_MODE", True),
            "environment": "testing" if current_app.config.get("TESTING") else ("development" if current_app.config.get("DEBUG") else "production"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "services": {
                "database": db_health,
                "ticketing_engine": {
                    "status": "active",
                    "mode": "college_demo_pilot",
                },
            },
        }
