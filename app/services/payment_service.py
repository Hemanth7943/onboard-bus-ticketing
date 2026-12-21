"""Payment lifecycle; payment verification is deliberately separate from fare quoting."""

import hashlib
import hmac
import json
import uuid

from flask import current_app

from app.extensions import db
from app.models.bus import Bus
from app.models.ticket import Payment, Ticket
from app.services.fare_service import FareService, FareError, FareConfigurationError, paise_to_rupees


class PaymentError(ValueError):
    """Payment request or provider evidence was invalid."""


class PaymentService:
    VALID_FINAL_STATES = {"paid", "failed", "cancelled"}

    @staticmethod
    def mode() -> str:
        key_id = current_app.config.get("RAZORPAY_KEY_ID")
        secret = current_app.config.get("RAZORPAY_KEY_SECRET")
        if bool(key_id) != bool(secret):
            raise PaymentError("Configure both Razorpay test keys or leave both blank for simulation.")
        if not key_id:
            return "simulated"
        if not str(key_id).startswith("rzp_test_"):
            raise PaymentError("Only Razorpay TEST MODE keys (rzp_test_...) are accepted.")
        return "razorpay_test"

    @staticmethod
    def _client():
        try:
            import razorpay
        except ImportError as exc:
            raise PaymentError("Razorpay SDK is not installed. Install project requirements.") from exc
        return razorpay.Client(auth=(current_app.config["RAZORPAY_KEY_ID"], current_app.config["RAZORPAY_KEY_SECRET"]))

    @staticmethod
    def _safe_payment(payment: Payment) -> dict:
        data = {
            "payment_reference": payment.payment_reference,
            "payment_status": payment.status,
            "amount_paise": payment.amount_paise,
            "amount_rupees": paise_to_rupees(payment.amount_paise),
            "currency": "INR",
            "checkout_mode": payment.checkout_mode,
            "payment_method": payment.payment_method,
            "simulated": payment.checkout_mode == "simulated",
            "passenger_count": payment.passenger_count or 1,
            "fare_per_passenger_paise": payment.amount_paise // max(1, payment.passenger_count or 1),
            "fare_per_passenger_rupees": paise_to_rupees(payment.amount_paise // max(1, payment.passenger_count or 1)),
        }
        tickets = list(payment.issued_tickets or []) or ([payment.ticket] if payment.ticket else [])
        if tickets:
            from app.services.ticket_service import TicketService
            data["ticket_number"] = tickets[0].ticket_number
            data["ticket_status"] = TicketService.display_status(tickets[0])
            data["booking_reference"] = payment.payment_reference
            data["tickets"] = [{"id": ticket.id, "ticket_number": ticket.ticket_number,
                                "ticket_status": TicketService.display_status(ticket),
                                "ticket_url": f"/passenger/tickets/{ticket.id}"} for ticket in tickets]
        return data

    @classmethod
    def create_checkout(cls, bus_number, source_stop_id, destination_stop_id, passenger_id=None, passenger_count=1,
                        shakti=None) -> dict:
        if not passenger_id:
            raise PaymentError("Sign in before purchasing a ticket.")
        mode = cls.mode()
        try:
            count = int(passenger_count)
        except (TypeError, ValueError):
            raise PaymentError("Passenger count must be a positive whole number.") from None
        maximum = max(1, int(current_app.config.get("MAX_PASSENGERS_PER_BOOKING", 6)))
        if isinstance(passenger_count, bool) or str(passenger_count).strip() != str(count) or count < 1 or count > maximum:
            raise PaymentError(f"Passenger count must be between 1 and {maximum}.")
        bus = Bus.query.filter_by(bus_number=bus_number).first()
        quote = FareService.quote(bus, source_stop_id, destination_stop_id)
        shakti_pass = bool(shakti)
        if shakti_pass:
            from app.services.eligibility_service import EligibilityService
            EligibilityService.verify(shakti.get("aadhaar_last4"), shakti.get("name"), bus.id if bus else None)
            total_paise = 0
            mode = "shakti"
        else:
            total_paise = quote["amount_paise"] * count
        ref = uuid.uuid4().hex
        payment = Payment(
            payment_reference=ref, passenger_id=passenger_id, bus_id=bus.id,
            route_id=bus.current_route_id, source_stop_id=quote["source_stop_id"],
            destination_stop_id=quote["destination_stop_id"],
            amount=total_paise / 100,
            amount_paise=total_paise, passenger_count=count,
            payment_method="shakti" if shakti_pass else ("razorpay" if mode == "razorpay_test" else "simulated"),
            checkout_mode=mode, status="paid" if shakti_pass else "pending",
        )
        db.session.add(payment)
        db.session.flush()
        if shakti_pass:
            from app.services.ticket_service import TicketService
            TicketService.issue_for_paid_payment(payment)
        db.session.commit()  # Persist journey before opening checkout.

        result = cls._safe_payment(payment)
        result.update({"route_code": quote["route_code"], "source_stop": quote["source_stop"],
                       "destination_stop": quote["destination_stop"], "fare_label": quote["fare_label"],
                       "fare_per_passenger_paise": quote["amount_paise"],
                       "fare_per_passenger_rupees": quote["amount_rupees"]})
        if mode == "shakti":
            result.update({"payment_id": "SHAKTI", "payment_status": "paid", "is_zero_fare": True})
        elif mode == "razorpay_test":
            try:
                order = cls._client().order.create({
                    "amount": payment.amount_paise, "currency": "INR", "receipt": payment.payment_reference,
                    "notes": {"payment_reference": payment.payment_reference},
                })
                if int(order.get("amount", -1)) != payment.amount_paise or order.get("currency") != "INR":
                    raise PaymentError("Razorpay returned an order with an unexpected amount or currency.")
                payment.provider_order_id = order["id"]
                db.session.commit()
            except Exception as exc:
                payment.status = "failed"
                payment.failure_reason = "Provider order creation failed"
                db.session.commit()
                if isinstance(exc, PaymentError):
                    raise
                raise PaymentError("Could not create the Razorpay test order.") from exc
            result.update({"provider_order_id": payment.provider_order_id,
                           "razorpay_key_id": current_app.config["RAZORPAY_KEY_ID"]})
        else:
            result["simulation_notice"] = "SIMULATED PAYMENT — no money will be collected."
        return result

    @staticmethod
    def _by_reference(payment_reference, lock=False):
        query = Payment.query.filter_by(payment_reference=payment_reference)
        if lock:
            query = query.with_for_update()
        payment = query.first()
        if not payment:
            raise PaymentError("Payment was not found.")
        return payment

    @classmethod
    def _set_status(cls, payment: Payment, status: str, payment_id=None, signature=None, reason=None):
        if payment.status == "paid":
            return payment
        if status == "paid":
            payment.status = "paid"
            payment.provider_payment_id = payment_id or payment.provider_payment_id
            payment.provider_signature = signature or payment.provider_signature
            payment.failure_reason = None
            from app.services.ticket_service import TicketService
            try:
                TicketService.issue_for_paid_payment(payment)
            except Exception:
                # Payment verification and ticket issuance are one transaction.
                # A ticket validation/constraint failure must leave the payment pending.
                db.session.rollback()
                raise
        elif payment.status == "pending":
            payment.status = status
            payment.failure_reason = reason[:255] if reason else None
        db.session.commit()
        return payment

    @classmethod
    def simulate(cls, payment_reference, outcome, payment_method=None):
        payment = cls._by_reference(payment_reference, lock=True)
        if payment.checkout_mode != "simulated":
            raise PaymentError("Simulation is unavailable for Razorpay orders.")
        if payment_method is not None:
            if payment_method not in {"upi", "smart_card", "qr_wallet"}:
                raise PaymentError("Choose a supported demo payment method.")
            payment.payment_method = payment_method
        if outcome not in {"success", "failure", "cancel"}:
            raise PaymentError("Choose success, failure, or cancel.")
        target_status = {"success": "paid", "failure": "failed", "cancel": "cancelled"}[outcome]
        if payment.status in cls.VALID_FINAL_STATES:
            if payment.status != target_status:
                raise PaymentError("This simulated payment already has a different final result.")
            return cls._safe_payment(payment)
        if outcome == "success":
            cls._set_status(payment, "paid", reason="SIMULATED — no funds collected")
        elif outcome == "failure":
            cls._set_status(payment, "failed", reason="SIMULATED payment failure")
        else:
            cls._set_status(payment, "cancelled", reason="SIMULATED checkout cancelled")
        return cls._safe_payment(payment)

    @staticmethod
    def _verify_hmac(message: bytes, supplied: str, secret: str) -> bool:
        expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
        return bool(supplied) and hmac.compare_digest(expected, supplied)

    @classmethod
    def verify_callback(cls, payment_reference, order_id, payment_id, signature, provider_payment=None):
        payment = cls._by_reference(payment_reference, lock=True)
        if payment.checkout_mode != "razorpay_test" or not payment.provider_order_id:
            raise PaymentError("This payment is not a Razorpay test checkout.")
        if not hmac.compare_digest(payment.provider_order_id, str(order_id or "")):
            raise PaymentError("Payment order does not match this checkout.")
        secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
        if not cls._verify_hmac(f"{order_id}|{payment_id}".encode(), signature, secret):
            raise PaymentError("Razorpay payment signature is invalid.")
        if payment.status == "paid":
            if payment.provider_payment_id != payment_id:
                raise PaymentError("This order was already completed with a different payment.")
            return cls._safe_payment(payment)
        try:
            details = provider_payment or cls._client().payment.fetch(payment_id)
        except Exception as exc:
            raise PaymentError("Unable to verify the Razorpay payment with the provider.") from exc
        cls._verify_provider_amount(payment, details, order_id)
        if details.get("status") != "captured":
            raise PaymentError("Razorpay payment is not captured; ticket remains unpaid.")
        cls._ensure_payment_id_available(payment, payment_id)
        cls._set_status(payment, "paid", payment_id=payment_id, signature=signature)
        return cls._safe_payment(payment)

    @staticmethod
    def _verify_provider_amount(payment, details, expected_order_id):
        try:
            amount = int(details.get("amount", -1))
        except (TypeError, ValueError):
            amount = -1
        if (str(details.get("order_id")) != str(expected_order_id)
                or amount != payment.amount_paise
                or details.get("currency") != "INR"):
            raise PaymentError("Provider payment amount, currency, or order does not match the pending record.")

    @staticmethod
    def _ensure_payment_id_available(payment, payment_id):
        other = Payment.query.filter_by(provider_payment_id=payment_id).first()
        if other and other.id != payment.id:
            raise PaymentError("Razorpay payment is already linked to another checkout.")

    @classmethod
    def verify_webhook(cls, raw_body: bytes, signature: str) -> dict:
        if cls.mode() != "razorpay_test":
            raise PaymentError("Razorpay webhooks require Razorpay TEST MODE credentials.")
        webhook_secret = current_app.config.get("RAZORPAY_WEBHOOK_SECRET")
        if not webhook_secret:
            raise PaymentError("Razorpay webhooks are not enabled.")
        if not cls._verify_hmac(raw_body, signature, webhook_secret):
            raise PaymentError("Razorpay webhook signature is invalid.")
        try:
            event = json.loads(raw_body)
            entity = event["payload"]["payment"]["entity"]
            order_id = entity["order_id"]
            payment_id = entity["id"]
        except (ValueError, KeyError, TypeError):
            raise PaymentError("Razorpay webhook payload is malformed.") from None
        payment = Payment.query.filter_by(provider_order_id=order_id).with_for_update().first()
        if not payment:
            raise PaymentError("Webhook order is not associated with a payment.")
        kind = event.get("event")
        if kind == "payment.captured":
            PaymentService._verify_provider_amount(payment, entity, order_id)
            if entity.get("status") != "captured":
                raise PaymentError("Webhook payment is not captured.")
            PaymentService._ensure_payment_id_available(payment, payment_id)
            PaymentService._set_status(payment, "paid", payment_id=payment_id)
        elif kind == "payment.failed":
            PaymentService._verify_provider_amount(payment, entity, order_id)
            PaymentService._set_status(payment, "failed", reason="Razorpay reported payment failure")
        else:
            return {"received": True, "ignored": True, "payment_status": payment.status}
        return {"received": True, "ignored": False, **PaymentService._safe_payment(payment)}

    @classmethod
    def cancel(cls, payment_reference):
        payment = cls._by_reference(payment_reference, lock=True)
        if payment.status == "pending":
            cls._set_status(payment, "cancelled", reason="Checkout cancelled")
        return cls._safe_payment(payment)

    @classmethod
    def mark_provider_failure(cls, payment_reference, reason=None):
        payment = cls._by_reference(payment_reference, lock=True)
        if payment.checkout_mode != "razorpay_test":
            raise PaymentError("This is not a Razorpay test payment.")
        if payment.status == "pending":
            cls._set_status(payment, "failed", reason=reason or "Razorpay checkout reported failure")
        return cls._safe_payment(payment)
