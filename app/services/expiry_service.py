"""Server-side ticket expiry after confirmed bus arrival at destination."""
from datetime import datetime, timezone, timedelta

from flask import current_app
from app.extensions import db
from app.models.ticket import Ticket


class ExpiryService:
    @staticmethod
    def _aware(value):
        return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value

    @classmethod
    def grace_deadline(cls, ticket):
        if not ticket.destination_arrived_at:
            return None
        minutes = max(1, int(current_app.config.get("TICKET_ARRIVAL_GRACE_MINUTES", 5)))
        return cls._aware(ticket.destination_arrived_at) + timedelta(minutes=minutes)

    @classmethod
    def process_ticket(cls, ticket, now=None):
        """Mark a ticket expired once its persisted arrival-based grace period ends."""
        if ticket.status == "expired":
            return False
        deadline = cls.grace_deadline(ticket)
        now = cls._aware(now or datetime.now(timezone.utc))
        if deadline and now >= deadline:
            ticket.expires_at = deadline.replace(tzinfo=None)
            ticket.status = "expired"
            db.session.flush()
            return True
        if deadline:
            ticket.expires_at = deadline.replace(tzinfo=None)
        return False

    @classmethod
    def expire_due(cls, now=None):
        """Batch expiry task; safe to rerun and can be scheduled by a process manager."""
        now = cls._aware(now or datetime.now(timezone.utc))
        tickets = Ticket.query.filter(
            Ticket.destination_arrived_at.isnot(None), Ticket.status != "expired"
        ).all()
        expired = sum(1 for ticket in tickets if cls.process_ticket(ticket, now))
        if expired:
            db.session.commit()
        return expired
