"""Server-side Shakti validation with last-four-only Aadhaar handling."""
import re
from app.models.bus import Bus
from app.models.eligibility import EligibilityRecord
from app.extensions import db


class EligibilityError(ValueError):
    pass


class EligibilityService:
    @staticmethod
    def verify(aadhaar_last4, name, bus_id):
        value = str(aadhaar_last4 or "").strip()
        person = str(name or "").strip()
        if not re.fullmatch(r"\d{4}", value):
            raise EligibilityError("Enter exactly the last four Aadhaar digits.")
        if not person or len(person) > 160:
            raise EligibilityError("Enter the name recorded in the eligibility registry.")
        try:
            bus = db.session.get(Bus, int(bus_id))
        except (TypeError, ValueError):
            bus = None
        if (not bus or bus.status.lower() not in {"active", "in_service", "in-service"}
                or not bus.current_route or not bus.current_route.is_active):
            raise EligibilityError("Choose a registered active bus.")
        if bus.current_route.is_ac:
            raise EligibilityError("Shakti passes are not valid on AC/Vajra buses.")
        matches = EligibilityRecord.query.filter(
            EligibilityRecord.aadhaar_last4 == value,
            EligibilityRecord.state.ilike("Karnataka"),
            EligibilityRecord.gender.in_(["Female", "Transgender"]),
        ).all()
        if not any(row.name.casefold() == person.casefold() for row in matches):
            raise EligibilityError("No eligible Karnataka Shakti record matched those details.")
        return {"eligible": True, "fare": 0, "is_zero_fare": True, "payment_id": "SHAKTI"}
