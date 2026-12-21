"""Tests for application lifecycle: startup, context teardown, extensions, and CLI."""

from app import create_app
from app.extensions import db, migrate, login_manager, csrf
from sqlalchemy import text


def test_application_startup_and_shutdown():
    """Verify application boots cleanly, operates within app_context, and shuts down."""
    app = create_app("testing")

    # Enter application lifecycle
    ctx = app.app_context()
    ctx.push()

    try:
        # Check database engine is bound
        db.create_all()
        result = db.session.execute(text("SELECT 1")).scalar()
        assert result == 1
    finally:
        # Teardown and exit lifecycle
        db.session.remove()
        ctx.pop()


def test_extensions_bound_to_application(app):
    """Verify core extensions (SQLAlchemy, Migrate, LoginManager, CSRF) are registered."""
    assert "sqlalchemy" in app.extensions
    assert "migrate" in app.extensions
    assert login_manager is not None
    assert csrf is not None
    assert app.login_manager == login_manager


def test_cli_init_db_command(runner):
    """Verify flask init-db CLI command runs without errors."""
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0
    assert "Database tables initialized successfully" in result.output
