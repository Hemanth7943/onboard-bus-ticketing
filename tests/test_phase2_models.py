"""Tests for Phase 2 domain models, relationships, and constraints."""

import pytest
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from app.models.route import Route, Stop, RouteStop
from app.models.bus import Bus, BusLocationEvent
from app.models.ticket import Ticket, Payment
from app.models.user import User


def test_creation_and_retrieval_of_bus_401m(app):
    """Test creation and retrieval of default demo bus 401M and its route."""
    # Ensure fresh state
    Bus.query.delete()
    Route.query.delete()
    db.session.commit()
    db.session.expunge_all()

    route = Route(
        route_code="401M-DEMO",
        route_name="Sample Route 401M Test",
        origin="Sample Stop 01 - Yeshwantpur",
        destination="Sample Stop 07 - Kengeri",
        total_distance_km=26.5,
    )
    db.session.add(route)
    db.session.commit()


    bus = Bus(
        bus_number="401M",
        registration_number="KA-01-F-4010",
        fleet_code="BMTC-401M-DEP08",
        depot="Sample Depot-08",
        bus_model="Sample Midi Transit",
        seating_capacity=42,
        standing_capacity=20,
        status="active",
        current_route_id=route.id,
    )
    db.session.add(bus)
    db.session.commit()

    # Query back by bus_number
    retrieved = Bus.query.filter_by(bus_number="401M").first()
    assert retrieved is not None
    assert retrieved.registration_number == "KA-01-F-4010"
    assert retrieved.bus_model == "Sample Midi Transit"
    assert retrieved.seating_capacity == 42
    assert retrieved.status == "active"
    assert retrieved.current_route.route_code == "401M-DEMO"
    assert retrieved.route.route_code == "401M-DEMO"


def test_relationships_between_buses_routes_and_stops(app):
    """Test full relational links between Routes, Stops, RouteStops, and Buses."""
    route = Route(
        route_code="ROUTE-TEST",
        route_name="Sample Route Relationship Test",
        origin="Sample Origin",
        destination="Sample Dest",
    )
    db.session.add(route)
    db.session.commit()

    stop1 = Stop(stop_code="SMP-S1", stop_name="Sample Stop 1")
    stop2 = Stop(stop_code="SMP-S2", stop_name="Sample Stop 2")
    db.session.add_all([stop1, stop2])
    db.session.commit()

    rs1 = RouteStop(
        route_id=route.id,
        stop_id=stop1.id,
        stop_sequence=1,
        distance_from_origin_km=0.0,
        stage_fare=0.0,
    )
    rs2 = RouteStop(
        route_id=route.id,
        stop_id=stop2.id,
        stop_sequence=2,
        distance_from_origin_km=5.0,
        stage_fare=10.0,
    )
    db.session.add_all([rs1, rs2])
    db.session.commit()

    bus = Bus(
        bus_number="TEST-BUS",
        registration_number="KA-01-F-1111",
        current_route_id=route.id,
    )
    db.session.add(bus)
    db.session.commit()

    # Verify relationships
    assert len(route.route_stops) == 2
    assert route.route_stops[0].stop.stop_name == "Sample Stop 1"
    assert route.route_stops[1].stop.stop_name == "Sample Stop 2"
    assert bus.current_route.route_code == "ROUTE-TEST"
    assert len(route.buses) == 1
    assert route.buses[0].bus_number == "TEST-BUS"


def test_ticket_and_payment_relationships(app):
    """Test Ticket issuance, relationships with Passenger, Conductor, Bus, Route, and Payment."""
    passenger = User(
        username="passenger_anita",
        email="anita@example.com",
        full_name="Anita Sharma",
        role="passenger",
    )
    conductor = User(
        username="conductor_manju",
        email="manju@example.com",
        full_name="Manjunath Gowda",
        role="conductor",
    )
    passenger.set_password("PassengerPass!123")
    conductor.set_password("ConductorPass!123")
    db.session.add_all([passenger, conductor])

    route = Route(
        route_code="401M-TKT",
        route_name="Sample Route for Ticket",
        origin="Sample Stop 1",
        destination="Sample Stop 2",
    )
    db.session.add(route)
    db.session.commit()

    stop1 = Stop(stop_code="SMP-TKT-S1", stop_name="Sample Stop 1")
    stop2 = Stop(stop_code="SMP-TKT-S2", stop_name="Sample Stop 2")
    db.session.add_all([stop1, stop2])
    db.session.commit()

    bus = Bus(
        bus_number="401M-TKT-BUS",
        registration_number="KA-01-F-2222",
        current_route_id=route.id,
    )
    db.session.add(bus)
    db.session.commit()

    ticket = Ticket(
        ticket_number="TKT-401M-0001",
        bus_id=bus.id,
        route_id=route.id,
        source_stop_id=stop1.id,
        destination_stop_id=stop2.id,
        passenger_id=passenger.id,
        conductor_id=conductor.id,
        fare_amount=15.0,
        passenger_count=1,
        status="issued",
    )
    db.session.add(ticket)
    db.session.commit()

    payment = Payment(
        payment_reference="PAY-401M-0001",
        ticket_id=ticket.id,
        amount=15.0,
        payment_method="upi",
        status="completed",
    )
    db.session.add(payment)
    db.session.commit()

    # Query and test bidirectional links
    retrieved_ticket = Ticket.query.filter_by(ticket_number="TKT-401M-0001").first()
    assert retrieved_ticket is not None
    assert retrieved_ticket.passenger.username == "passenger_anita"
    assert retrieved_ticket.conductor.username == "conductor_manju"
    assert retrieved_ticket.source_stop.stop_name == "Sample Stop 1"
    assert retrieved_ticket.destination_stop.stop_name == "Sample Stop 2"
    assert len(retrieved_ticket.payments) == 1
    assert retrieved_ticket.payments[0].payment_method == "upi"

    # Test serialization
    t_dict = retrieved_ticket.to_dict()
    assert t_dict["ticket_number"] == "TKT-401M-0001"
    assert t_dict["source_stop_name"] == "Sample Stop 1"


def test_bus_location_event_telemetry(app):
    """Test BusLocationEvent recording and retrieval."""
    route = Route(route_code="401M-GPS", route_name="Sample GPS Route", origin="Orig", destination="Dest")
    stop = Stop(stop_code="SMP-GPS-01", stop_name="Sample GPS Stop")
    db.session.add_all([route, stop])
    db.session.commit()

    bus = Bus(bus_number="401M-GPS-BUS", registration_number="KA-01-F-3333", current_route_id=route.id)
    db.session.add(bus)
    db.session.commit()

    event = BusLocationEvent(
        bus_id=bus.id,
        route_id=route.id,
        current_stop_id=stop.id,
        latitude=13.0238,
        longitude=77.5503,
        speed_kmh=35.5,
        event_type="stop_arrival",
    )
    db.session.add(event)
    db.session.commit()

    assert len(bus.location_events) == 1
    assert bus.location_events[0].event_type == "stop_arrival"
    assert bus.location_events[0].speed_kmh == 35.5
    assert bus.location_events[0].current_stop.stop_name == "Sample GPS Stop"


def test_uniqueness_constraints(app):
    """Test unique constraints across Route, Stop, Bus, RouteStop, Ticket, and Payment."""
    route = Route(route_code="UQ-R1", route_name="Unique Route", origin="A", destination="B")
    db.session.add(route)
    db.session.commit()

    # 1. Duplicate route_code must fail
    dup_route = Route(route_code="UQ-R1", route_name="Duplicate Route", origin="A", destination="B")
    db.session.add(dup_route)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    # 2. Duplicate stop_code must fail
    stop = Stop(stop_code="UQ-S1", stop_name="Stop 1")
    db.session.add(stop)
    db.session.commit()

    dup_stop = Stop(stop_code="UQ-S1", stop_name="Duplicate Stop")
    db.session.add(dup_stop)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    # 3. Duplicate bus_number must fail
    bus = Bus(bus_number="UQ-B1", registration_number="KA-01-F-4444")
    db.session.add(bus)
    db.session.commit()

    dup_bus = Bus(bus_number="UQ-B1", registration_number="KA-01-F-5555")
    db.session.add(dup_bus)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    # 4. Duplicate (route_id, stop_sequence) in RouteStop must fail
    rs1 = RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=1, stage_fare=0.0)
    db.session.add(rs1)
    db.session.commit()

    stop2 = Stop(stop_code="UQ-S2", stop_name="Stop 2")
    db.session.add(stop2)
    db.session.commit()

    # Same sequence 1 on same route must fail
    rs_dup_seq = RouteStop(route_id=route.id, stop_id=stop2.id, stop_sequence=1, stage_fare=5.0)
    db.session.add(rs_dup_seq)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    # 5. Duplicate (route_id, stop_id) in RouteStop must fail
    rs_dup_stop = RouteStop(route_id=route.id, stop_id=stop.id, stop_sequence=2, stage_fare=5.0)
    db.session.add(rs_dup_stop)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_invalid_route_stop_relationships_rejected(app):
    """Test that invalid sequence numbers or negative fares are rejected by check constraints."""
    route = Route(route_code="CHK-R1", route_name="Check Route", origin="A", destination="B")
    stop = Stop(stop_code="CHK-S1", stop_name="Check Stop")
    db.session.add_all([route, stop])
    db.session.commit()

    # Sequence must be >= 1
    invalid_rs_seq = RouteStop(
        route_id=route.id,
        stop_id=stop.id,
        stop_sequence=0,  # Invalid: violating chk_stop_sequence_positive
        stage_fare=10.0,
    )
    db.session.add(invalid_rs_seq)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    # Fare cannot be negative
    invalid_rs_fare = RouteStop(
        route_id=route.id,
        stop_id=stop.id,
        stop_sequence=1,
        stage_fare=-5.0,  # Invalid: violating chk_stage_fare_positive
    )
    db.session.add(invalid_rs_fare)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
