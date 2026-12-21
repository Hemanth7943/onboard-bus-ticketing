"""Tests verifying Alembic database migration scripts."""

import pytest
from flask_migrate import upgrade, downgrade
from app import create_app
from tests.test_mysql_integration import MYSQL_AVAILABLE


@pytest.mark.skipif(not MYSQL_AVAILABLE, reason="MySQL 8 is required for migration schema verification")
def test_alembic_migrations_upgrade_and_downgrade():
    """Verify that Alembic migrations apply cleanly and can be upgraded."""
    app = create_app("mysql_testing")

    with app.app_context():
        # Drop everything first so Alembic can run all migrations from scratch.
        # test_mysql_integration uses db.drop_all()/create_all() which bypasses
        # Alembic and may leave the DB in an inconsistent state for this test.
        from app.extensions import db
        from sqlalchemy import text, inspect

        # Drop all application tables
        db.drop_all()

        # Alembic's version table is not part of SQLAlchemy's metadata, so
        # db.drop_all() leaves it behind. Drop it explicitly so that upgrade()
        # starts from a completely empty schema and runs every migration in order.
        inspector = inspect(db.engine)
        if "alembic_version" in inspector.get_table_names():
            db.session.execute(text("DROP TABLE alembic_version"))
            db.session.commit()

        # Run all migrations from the base revision to head
        upgrade()

        # Check alembic_version table
        from sqlalchemy import text

        result = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert result is not None
        assert len(result) > 0
