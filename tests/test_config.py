"""Tests for application configuration environments and validation."""

import pytest
from flask import Flask
from config import (
    DevelopmentConfig,
    TestingConfig,
    ProductionConfig,
    get_config,
    config_by_name,
)
from app import create_app


def test_development_config():
    """Verify development configuration defaults."""
    app = create_app("development")
    assert app.config["DEBUG"] is True
    assert app.config["TESTING"] is False
    assert "SECRET_KEY" in app.config
    assert app.config["DEMO_BUS_ROUTE"] == "401M"


def test_testing_config_is_isolated():
    """Verify testing configuration uses isolated in-memory DB and testing mode."""
    app = create_app("testing")
    assert app.config["TESTING"] is True
    assert app.config["DEBUG"] is False
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert app.config["WTF_CSRF_ENABLED"] is False


def test_invalid_config_environment_fails_with_helpful_error():
    """Verify requesting an unknown configuration raises a clear ValueError."""
    with pytest.raises(ValueError) as exc_info:
        get_config("nonexistent_environment")

    error_message = str(exc_info.value)
    assert "Invalid configuration environment 'nonexistent_environment'" in error_message
    assert "Valid options are:" in error_message
    assert "'development'" in error_message
    assert "'testing'" in error_message
    assert "'production'" in error_message


def test_production_config_fails_on_missing_secret_key(monkeypatch):
    """Verify production environment refuses to boot without explicit SECRET_KEY."""
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://user:pass@localhost:3306/db")

    class TestProdConfig(ProductionConfig):
        SECRET_KEY = None
        SQLALCHEMY_DATABASE_URI = "mysql+pymysql://user:pass@localhost:3306/db"

    dummy_app = Flask("test_app")
    with pytest.raises(ValueError) as exc_info:
        TestProdConfig.init_app(dummy_app)

    assert "CRITICAL SECURITY CONFIGURATION ERROR" in str(exc_info.value)
    assert "SECRET_KEY" in str(exc_info.value)


def test_production_config_fails_on_missing_database_url(monkeypatch):
    """Verify production environment refuses to boot without explicit DATABASE_URL."""
    monkeypatch.setenv("SECRET_KEY", "super-secure-production-random-secret-key-12345")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    class TestProdConfig(ProductionConfig):
        SECRET_KEY = "super-secure-production-random-secret-key-12345"
        SQLALCHEMY_DATABASE_URI = None

    dummy_app = Flask("test_app")
    with pytest.raises(ValueError) as exc_info:
        TestProdConfig.init_app(dummy_app)

    assert "CRITICAL DATABASE CONFIGURATION ERROR" in str(exc_info.value)
    assert "DATABASE_URL" in str(exc_info.value)
