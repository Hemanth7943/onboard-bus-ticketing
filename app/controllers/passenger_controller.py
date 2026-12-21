"""Passenger controller handling dashboard, profile viewing, and profile updates."""

from flask import Blueprint, render_template, redirect, url_for, flash, abort, request
from flask_login import login_required, current_user
from datetime import timezone, timedelta
from app.extensions import db
from app.models.user import User
from app.models.ticket import Payment, Ticket
from app.forms.auth_forms import PassengerProfileForm, normalize_mobile
from app.utils.decorators import verify_user_access_or_admin, role_required
from app.services.ticket_service import TicketService

passenger_bp = Blueprint("passenger", __name__, url_prefix="/passenger")


@passenger_bp.route("/dashboard")
@login_required
@role_required("passenger")
def dashboard():
    """Passenger dashboard displaying quick actions, profile status, and ticket activity."""
    # Retrieve tickets issued for current passenger
    passenger_tickets = TicketService.owned_tickets(current_user.id)
    recent_tickets = passenger_tickets[:5]
    total_tickets_count = len(passenger_tickets)

    return render_template(
        "passenger/dashboard.html",
        title="Passenger Dashboard",
        user=current_user,
        recent_tickets=recent_tickets,
        total_tickets_count=total_tickets_count,
        ticket_status=TicketService.display_status,
    )


@passenger_bp.route("/tickets")
@login_required
@role_required("passenger")
def tickets():
    return render_template("passenger/tickets.html", title="My Tickets",
                           tickets=TicketService.owned_tickets(current_user.id),
                           ticket_status=TicketService.display_status)


@passenger_bp.route("/tickets/<int:ticket_id>")
@login_required
@role_required("passenger")
def ticket_detail(ticket_id):
    ticket = Ticket.query.filter_by(id=ticket_id, passenger_id=current_user.id).first_or_404()
    if not any(t.id == ticket.id for t in TicketService.owned_tickets(current_user.id)):
        abort(404)
    payment = ticket.booking_payment or (ticket.payments[0] if ticket.payments else None)
    if not payment or payment.status != "paid":
        abort(404)
    issued_at = ticket.issued_at
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    issued_local = issued_at.astimezone(timezone(timedelta(hours=5, minutes=30)))
    return render_template("passenger/ticket_detail.html", title="Digital Ticket",
                           ticket=ticket, payment=payment,
                           issued_local=issued_local,
                           ticket_status=TicketService.display_status(ticket))


@passenger_bp.route("/bookings/<payment_reference>")
@login_required
@role_required("passenger")
def booking_confirmation(payment_reference):
    payment = Payment.query.filter_by(payment_reference=payment_reference, passenger_id=current_user.id,
                                      status="paid").first_or_404()
    tickets = TicketService.owned_tickets(current_user.id)
    booking_tickets = [ticket for ticket in tickets if ticket.booking_payment and ticket.booking_payment.id == payment.id]
    if not booking_tickets and payment.ticket:
        booking_tickets = [payment.ticket]
    return render_template("passenger/booking_confirmation.html", title="Booking Confirmation",
                           payment=payment, tickets=booking_tickets,
                           ticket_status=TicketService.display_status)


@passenger_bp.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("passenger")
def profile():
    """View and update current authenticated passenger's profile."""
    form = PassengerProfileForm(original_user=current_user, obj=current_user)

    if form.validate_on_submit():
        current_user.full_name = form.full_name.data.strip()
        current_user.email = (
            form.email.data.strip().lower() if form.email.data and form.email.data.strip() else None
        )
        current_user.date_of_birth = form.date_of_birth.data
        current_user.gender = form.gender.data or None
        current_user.preferred_language = form.preferred_language.data or "en"
        current_user.emergency_contact = normalize_mobile(form.emergency_contact.data)

        db.session.commit()
        flash("Your profile information has been updated successfully.", "success")
        return redirect(url_for("passenger.profile"))

    return render_template(
        "passenger/profile.html",
        title="My Profile",
        user=current_user,
        form=form,
    )


@passenger_bp.route("/profile/<int:user_id>")
@login_required
def view_user_profile(user_id: int):
    """View specific profile record with strict cross-user authorization enforcement.

    Enforces Task 9: Passengers cannot access another user's profile.
    """
    verify_user_access_or_admin(user_id)

    target_user = db.session.get(User, user_id)
    if not target_user:
        abort(404)

    return render_template(
        "passenger/profile_view.html",
        title=f"Profile: {target_user.full_name}",
        user=target_user,
    )
