"""Integration tests verifying the MySQL 8 database configuration separately."""

import pytest
import pymysql
from app import create_app
from app.extensions import db
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus
from seed_demo_data import seed_demo_data


def is_mysql_available() -> bool:
    """Check if local MySQL 8 server is reachable for integration testing."""
    try:
        conn = pymysql.connect(
            host="127.0.0.1",
            user="root",
            password="root",
            port=3306,
            database="bmtc_401m_test",
            connect_timeout=2,
        )
        conn.close()
        return True
    except Exception:
        return False


MYSQL_AVAILABLE = is_mysql_available()


@pytest.fixture(scope="module")
def mysql_app():
    """Fixture providing an application instance connected to MySQL 8 test database."""
    if not MYSQL_AVAILABLE:
        pytest.skip("MySQL 8 service or bmtc_401m_test database is not available on 127.0.0.1:3306.")

    application = create_app("mysql_testing")

    with application.app_context():
        # Ensure fresh tables on MySQL
        db.drop_all()
        db.create_all()

        yield application

        # Teardown
        db.session.remove()
        db.drop_all()


@pytest.mark.skipif(not MYSQL_AVAILABLE, reason="MySQL 8 is not available locally")
def test_mysql_initialization_and_bus_creation(mysql_app):
    """Test creating and retrieving Bus 401M on actual MySQL 8 InnoDB engine."""
    with mysql_app.app_context():
        route = Route(
            route_code="401M-MYSQL",
            route_name="Sample MySQL 8 Route 401M",
            origin="Sample Origin",
            destination="Sample Dest",
            total_distance_km=26.5,
        )
        db.session.add(route)
        db.session.commit()

        bus = Bus(
            bus_number="401M-MYSQL-BUS",
            registration_number="KA-01-F-8888",
            fleet_code="BMTC-MYSQL-01",
            current_route_id=route.id,
            status="active",
        )
        db.session.add(bus)
        db.session.commit()

        retrieved = Bus.query.filter_by(registration_number="KA-01-F-8888").first()
        assert retrieved is not None
        assert retrieved.bus_number == "401M-MYSQL-BUS"
        assert retrieved.current_route.route_code == "401M-MYSQL"


@pytest.mark.skipif(not MYSQL_AVAILABLE, reason="MySQL 8 is not available locally")
def test_mysql_seed_demo_data_idempotency(mysql_app):
    """Test running seed_demo_data on MySQL 8 twice without duplicate records."""
    with mysql_app.app_context():
        # Clean before test
        db.session.query(RouteStop).delete()
        db.session.query(Bus).delete()
        db.session.query(Route).delete()
        db.session.query(Stop).delete()
        db.session.commit()

        # Seed 1st time
        res1 = seed_demo_data(app=mysql_app)
        assert res1["status"] == "success"
        buses_count_1 = Bus.query.count()
        routes_count_1 = Route.query.count()
        stops_count_1 = Stop.query.count()

        assert buses_count_1 == 1
        assert routes_count_1 == 1
        assert stops_count_1 == 7

        # Seed 2nd time
        res2 = seed_demo_data(app=mysql_app)
        assert res2["status"] == "success"
        assert Bus.query.count() == 1
        assert Route.query.count() == 1
        assert Stop.query.count() == 7
