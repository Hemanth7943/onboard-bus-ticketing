"""Shakti privacy, eligibility, and zero-fare checkout regressions."""
from app.extensions import db
from app.models.bus import Bus
from app.models.eligibility import EligibilityRecord
from app.models.route import RouteStop, Stop
from app.models.user import User
from app.services.eligibility_service import EligibilityError, EligibilityService
from app.services.payment_service import PaymentService


def _journey(app):
    with app.app_context():
        bus = Bus.query.first()
        rows = []
        for sequence, fare in ((1, 0), (2, 500)):
            stop = Stop(stop_code=f"SHK-{sequence}", stop_name=f"Shakti Stop {sequence}")
            db.session.add(stop)
            db.session.flush()
            db.session.add(RouteStop(route_id=bus.current_route_id, stop_id=stop.id,
                stop_sequence=sequence, fare_from_origin_paise=fare))
            rows.append(stop)
        user = User(username="shakti-user", full_name="Shakti User", role="passenger")
        user.set_password("ShaktiPass!123")
        db.session.add_all([user, EligibilityRecord(aadhaar_last4="1234", name="Asha Citizen",
            gender="Female", state="Karnataka"), EligibilityRecord(aadhaar_last4="5678",
            name="Out of State", gender="Transgender", state="Tamil Nadu")])
        db.session.commit()
        return bus.id, bus.bus_number, rows[0].id, rows[1].id, user.id


def test_shakti_restrictions_and_zero_fare_checkout(app):
    bus_id, bus_number, source, destination, passenger_id = _journey(app)
    with app.app_context():
        assert EligibilityService.verify("1234", "asha citizen", bus_id)["eligible"]
        for credentials in (("5678", "Out of State", bus_id), ("123456789012", "Asha Citizen", bus_id)):
            try:
                EligibilityService.verify(*credentials)
                assert False, "ineligible or full Aadhaar input must be rejected"
            except EligibilityError:
                pass
        db.session.get(Bus, bus_id).current_route.is_ac = True
        db.session.flush()
        try:
            EligibilityService.verify("1234", "Asha Citizen", bus_id)
            assert False, "AC routes must be rejected"
        except EligibilityError:
            pass
        db.session.get(Bus, bus_id).current_route.is_ac = False
        checkout = PaymentService.create_checkout(bus_number, source, destination, passenger_id,
            shakti={"aadhaar_last4": "1234", "name": "Asha Citizen"})
        assert checkout["is_zero_fare"] is True
        assert checkout["payment_id"] == "SHAKTI"
        assert checkout["amount_paise"] == 0
        from app.models.ticket import Payment
        payment = Payment.query.filter_by(payment_reference=checkout["payment_reference"]).one()
        assert payment.status == "paid" and payment.checkout_mode == "shakti"
        assert payment.ticket.fare_amount_paise == 0 and payment.ticket.is_zero_fare is True
        assert not hasattr(payment, "aadhaar_last4")
