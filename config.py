"""Configuration module for the On-Board Digital Bus Ticketing System.

Provides environment-specific configuration classes:
- DevelopmentConfig: Local development with MySQL 8.
- TestingConfig: Isolated in-memory SQLite database for automated unit tests.
- MySQLTestingConfig: Testing configuration targeting a local MySQL 8 test database.
- ProductionConfig: Strict configuration requiring explicit production secrets.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory of the application
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables from .env if present
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration with shared defaults."""

    PROJECT_NAME = "On-Board Digital Bus Ticketing System"
    PROJECT_VERSION = "2.0.0-phase2"
    DEMO_BUS_ROUTE = os.getenv("DEMO_BUS_ROUTE", "401M")
    DEMO_BUS_OPERATOR = os.getenv("DEMO_BUS_OPERATOR", "BMTC")
    DEMO_BUS_NAME = f"{DEMO_BUS_OPERATOR} Route {DEMO_BUS_ROUTE}"

    # Prototype flag
    COLLEGE_PROTOTYPE_MODE = os.getenv(
        "COLLEGE_PROTOTYPE_MODE", "True"
    ).lower() in ("true", "1", "yes")

    # Security
    SECRET_KEY = os.getenv("SECRET_KEY", "bmtc-prototype-dev-insecure-secret-key-change-me")
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # Razorpay must use test credentials. Without them the app stays in clearly
    # labelled simulation mode; secrets are read server-side only.
    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID")
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET")
    RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    BUS_LOCATION_MODE = os.getenv("BUS_LOCATION_MODE", "SIMULATED").upper()
    BUS_STOP_DISTANCE_THRESHOLD_METERS = float(os.getenv("BUS_STOP_DISTANCE_THRESHOLD_METERS", "100"))
    BUS_MAX_LOCATION_SPEED_KMH = float(os.getenv("BUS_MAX_LOCATION_SPEED_KMH", "120"))
    BUS_LOCATION_STALE_SECONDS = int(os.getenv("BUS_LOCATION_STALE_SECONDS", "300"))
    TICKET_ARRIVAL_GRACE_MINUTES = int(os.getenv("TICKET_ARRIVAL_GRACE_MINUTES", "5"))
    TRACKER_TIMEOUT_SECONDS = int(os.getenv("TRACKER_TIMEOUT_SECONDS", "60"))
    AVG_BUS_SPEED_KMPH = float(os.getenv("AVG_BUS_SPEED_KMPH", "15"))
    GEOFENCE_METERS = float(os.getenv("GEOFENCE_METERS", "100"))
    TICKET_SECRET = os.getenv("TICKET_SECRET", SECRET_KEY or "development-ticket-secret")
    INSPECTOR_PIN = os.getenv("INSPECTOR_PIN", "1234")
    GRACE_MINUTES = int(os.getenv("GRACE_MINUTES", "5"))
    PORT = int(os.getenv("PORT", "5000"))
    MAX_PASSENGERS_PER_BOOKING = int(os.getenv("MAX_PASSENGERS_PER_BOOKING", "6"))

    # Session Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = 7200  # 2 hours in seconds

    # SQLAlchemy
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_RECORD_QUERIES = False

    @staticmethod
    def init_app(app):
        """Hook for post-configuration initialization."""
        pass


class DevelopmentConfig(Config):
    """Configuration for local development with MySQL 8."""

    DEBUG = True
    TESTING = False

    # Default MySQL 8 connection parameters
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "root")
    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "bmtc_401m_ticketing")

    # If DATABASE_URL is set, use it; otherwise build MySQL 8 connection string
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}",
    )


class TestingConfig(Config):
    """Configuration for automated testing with isolated in-memory SQLite."""

    DEBUG = False
    TESTING = True
    WTF_CSRF_ENABLED = False  # Disabled during testing to facilitate test requests
    SECRET_KEY = "test-only-secret-key-isolated-from-production"

    # Always use an isolated in-memory SQLite database for test predictability & speed
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class MySQLTestingConfig(Config):
    """Configuration for integration tests running against local MySQL 8."""

    DEBUG = False
    TESTING = True
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "mysql-test-only-secret-key"

    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "root")
    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
    MYSQL_DATABASE = os.getenv("MYSQL_TEST_DATABASE", "bmtc_401m_test")

    SQLALCHEMY_DATABASE_URI = os.getenv(
        "MYSQL_TEST_DATABASE_URL",
        f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}",
    )


class ProductionConfig(Config):
    """Strict configuration for production deployments."""

    DEBUG = False
    TESTING = False

    # Production MUST load SECRET_KEY from environment and not use insecure defaults
    SECRET_KEY = os.getenv("SECRET_KEY")

    # Cookie Security in Production
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True

    # Production database URL
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")

    @classmethod
    def init_app(cls, app):
        """Validate production prerequisites to prevent silent failures with unsafe defaults."""
        super().init_app(app)

        if not cls.SECRET_KEY or cls.SECRET_KEY == "bmtc-prototype-dev-insecure-secret-key-change-me":
            raise ValueError(
                "CRITICAL SECURITY CONFIGURATION ERROR: A valid, unique SECRET_KEY "
                "environment variable must be explicitly defined in production."
            )

        if not cls.SQLALCHEMY_DATABASE_URI:
            raise ValueError(
                "CRITICAL DATABASE CONFIGURATION ERROR: DATABASE_URL environment "
                "variable must be explicitly defined in production (e.g. MySQL 8 connection string)."
            )


# Configuration registry mapping string names to config classes
config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "mysql_testing": MySQLTestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}


def get_config(config_name: str | None = None):
    """Retrieve configuration class by name or active environment.

    Raises:
        ValueError: If an unknown configuration name is specified.
    """
    if config_name is None:
        config_name = os.getenv("FLASK_ENV", "development").lower()

    if config_name not in config_by_name:
        valid_envs = ", ".join(f"'{k}'" for k in config_by_name.keys())
        raise ValueError(
            f"Invalid configuration environment '{config_name}'. Valid options are: {valid_envs}"
        )

    return config_by_name[config_name]
