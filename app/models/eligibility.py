"""Minimal Shakti eligibility registry; Aadhaar is stored as last four only."""
from app.extensions import db
from app.models.base import BaseModel


class EligibilityRecord(BaseModel):
    __tablename__ = "eligibility_records"

    aadhaar_last4 = db.Column(db.String(4), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False, index=True)
    gender = db.Column(db.String(24), nullable=False)
    state = db.Column(db.String(80), nullable=False, index=True)

    __table_args__ = (db.CheckConstraint("length(aadhaar_last4) = 4", name="chk_eligibility_aadhaar_last4"),)
