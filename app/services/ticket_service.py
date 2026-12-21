"""Ticket issuance, ownership, expiry and QR validation rules."""
from datetime import datetime, timezone
import secrets
import uuid

from app.extensions import db
from app.models.bus import Bus
from app.models.route import RouteStop
from app.models.ticket import Payment, Ticket
from app.services.qr_service import QRService, TicketQRError


class TicketError(ValueError):
    pass


class TicketService:
    @staticmethod
    def _route_position(route_id, stop_id):
        return RouteStop.query.filter_by(route_id=route_id, stop_id=stop_id).first()

    @classmethod
    def issue_for_paid_payment(cls, payment):
        if payment.status != "paid":
            raise TicketError("A ticket can only be issued for a verified paid payment.")
        existing = list(payment.issued_tickets or []) or ([payment.ticket] if payment.ticket else [])
        expected_count = max(1, int(payment.passenger_count or 1))
        if len(existing) == expected_count:
            return existing[0]
        if existing:
            raise TicketError("Payment has a partial ticket set; refusing duplicate issuance.")
        if not all((payment.passenger_id, payment.bus_id, payment.route_id,
                    payment.source_stop_id, payment.destination_stop_id, payment.amount_paise is not None)):
            raise TicketError("Payment journey is incomplete; ticket cannot be issued.")
        bus = db.session.get(Bus, payment.bus_id)
        source = cls._route_position(payment.route_id, payment.source_stop_id)
        destination = cls._route_position(payment.route_id, payment.destination_stop_id)
        if (not bus or bus.status.lower() not in {"active", "in_service", "in-service"}
                or bus.current_route_id != payment.route_id or not bus.current_route
                or not bus.current_route.is_active or not source or not destination
                or destination.stop_sequence <= source.stop_sequence):
            raise TicketError("Payment journey no longer matches the assigned route.")
        count = expected_count
        if payment.amount_paise % count:
            raise TicketError("Payment total cannot be evenly assigned to passengers.")
        per_passenger_paise = payment.amount_paise // count
        tickets = []
        for _ in range(count):
            token = QRService.new_token()
            ticket = Ticket(
                ticket_number=f"TKT-{uuid.uuid4().hex.upper()}", qr_token=token,
                qr_code_payload=QRService.encode(token), bus_id=payment.bus_id,
                route_id=payment.route_id, source_stop_id=payment.source_stop_id,
                destination_stop_id=payment.destination_stop_id, passenger_id=payment.passenger_id,
                payment_id=payment.id, passenger_count=1,
                fare_amount_paise=per_passenger_paise, fare_amount=per_passenger_paise / 100,
                is_zero_fare=payment.checkout_mode == "shakti",
                status="valid", issued_at=datetime.now(timezone.utc),
            )
            db.session.add(ticket)
            tickets.append(ticket)
        db.session.flush()
        # Preserve the legacy scalar link for callers and historical records.
        payment.ticket = tickets[0]
        db.session.flush()
        return tickets[0]

    @staticmethod
    def display_status(ticket, now=None):
        from app.services.expiry_service import ExpiryService
        if ExpiryService.process_ticket(ticket, now=now):
            db.session.commit()
        return "EXPIRED" if ticket.status == "expired" else "VALID"

    @classmethod
    def owned_tickets(cls, passenger_id):
        from sqlalchemy import or_
        paid_ids = Payment.query.filter_by(passenger_id=passenger_id, status="paid").with_entities(Payment.id)
        legacy_ids = Payment.query.filter_by(passenger_id=passenger_id, status="paid").with_entities(Payment.ticket_id)
        tickets = (Ticket.query.filter(Ticket.passenger_id == passenger_id,
                   or_(Ticket.payment_id.in_(paid_ids), Ticket.id.in_(legacy_ids)))
                   .order_by(Ticket.issued_at.desc(), Ticket.id.desc()).all())
        # Backfill secure credentials for tickets issued by earlier Phase 6 builds.
        changed = False
        for ticket in tickets:
            if not ticket.qr_token:
                ticket.qr_token = QRService.new_token()
                ticket.qr_code_payload = QRService.encode(ticket.qr_token)
                changed = True
        if changed:
            db.session.commit()
        return tickets

    @classmethod
    def validate_qr(cls, payload):
        try:
            token = QRService.decode(payload)
        except TicketQRError as exc:
            raise TicketError(str(exc)) from exc
        ticket = Ticket.query.filter_by(qr_token=token).first()
        if not ticket:
            raise TicketError("This QR code is invalid or unknown.")
        payment = ticket.booking_payment or Payment.query.filter_by(ticket_id=ticket.id, status="paid").first()
        if payment and payment.status != "paid":
            payment = None
        bus = db.session.get(Bus, ticket.bus_id)
        source = cls._route_position(ticket.route_id, ticket.source_stop_id)
        destination = cls._route_position(ticket.route_id, ticket.destination_stop_id)
        if (not payment or not ticket.passenger_id or payment.passenger_id != ticket.passenger_id
                or payment.bus_id != ticket.bus_id or payment.route_id != ticket.route_id
                or payment.source_stop_id != ticket.source_stop_id
                or payment.destination_stop_id != ticket.destination_stop_id
                or payment.amount_paise != ticket.fare_amount_paise * max(1, payment.passenger_count or 1)
                or len(payment.issued_tickets or [payment.ticket]) != max(1, payment.passenger_count or 1)
                or not bus or bus.status.lower() not in {"active", "in_service", "in-service"}
                or bus.current_route_id != ticket.route_id
                or not bus.current_route or not bus.current_route.is_active or not source or not destination
                or destination.stop_sequence <= source.stop_sequence):
            raise TicketError("Ticket could not be verified against its paid journey.")
        status = cls.display_status(ticket)
        if status == "EXPIRED":
            raise TicketError("This ticket has expired and cannot be reused.")
        return {"ticket_number": ticket.ticket_number, "bus_number": bus.bus_number,
                "route_code": bus.current_route.route_code,
                "source": ticket.source_stop.stop_name, "destination": ticket.destination_stop.stop_name,
                "payment_status": "paid", "ticket_status": status,
                "expires_at": ticket.expires_at.isoformat() if ticket.expires_at else None}
