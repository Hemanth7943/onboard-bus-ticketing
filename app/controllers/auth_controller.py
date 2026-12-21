"""Authentication controller handling passenger registration, login, and logout."""

from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, current_user, login_required
from urllib.parse import urlsplit
from app.extensions import db
from app.models.user import User
from app.forms.auth_forms import (
    PassengerRegistrationForm,
    LoginForm,
    normalize_mobile,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def is_safe_redirect_url(target: str | None) -> bool:
    """Validate that redirect target stays on the current host to prevent open redirect vulnerabilities."""
    if not target:
        return False
    host_url = urlsplit(request.host_url)
    target_url = urlsplit(target)
    return target_url.scheme in ("", host_url.scheme) and (
        target_url.netloc == "" or target_url.netloc == host_url.netloc
    )


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Passenger self-registration view."""
    if current_user.is_authenticated:
        return redirect(url_for("passenger.dashboard" if not current_user.is_admin() else "admin.dashboard"))

    form = PassengerRegistrationForm()
    if form.validate_on_submit():
        cleaned_mobile = normalize_mobile(form.mobile_number.data)
        cleaned_email = form.email.data.strip().lower() if form.email.data and form.email.data.strip() else None

        user = User(
            username=cleaned_mobile,
            mobile_number=cleaned_mobile,
            email=cleaned_email,
            full_name=form.full_name.data.strip(),
            role="passenger",
            date_of_birth=form.date_of_birth.data,
            gender=form.gender.data or None,
            preferred_language=form.preferred_language.data or "en",
            emergency_contact=normalize_mobile(form.emergency_contact.data),
            is_active_account=True,
        )
        user.set_password(form.password.data)

        db.session.add(user)
        db.session.commit()

        login_user(user)
        session.permanent = True
        flash("Welcome to BMTC Digital Bus Ticketing! Your account has been created successfully.", "success")
        return redirect(url_for("passenger.dashboard"))

    return render_template("auth/register.html", title="Passenger Registration", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Unified login for passengers and administrators."""
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.is_admin() else "passenger.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        raw_identifier = form.identifier.data.strip()
        cleaned_mobile = normalize_mobile(raw_identifier)

        # Support login via mobile number, email, or username
        query_conditions = [
            User.username == raw_identifier,
            User.email == raw_identifier.lower(),
        ]
        if cleaned_mobile:
            query_conditions.append(User.mobile_number == cleaned_mobile)

        user = User.query.filter(db.or_(*query_conditions)).first()

        # Safe error message: do not reveal whether user exists or password was wrong
        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash("Your account has been deactivated. Please contact transit support.", "danger")
                return render_template("auth/login.html", title="Sign In", form=form)

            login_user(user, remember=form.remember_me.data)
            session.permanent = True
            flash(f"Welcome back, {user.full_name}!", "success")

            next_page = request.args.get("next")
            if next_page and is_safe_redirect_url(next_page):
                return redirect(next_page)

            if user.is_admin():
                return redirect(url_for("admin.dashboard"))
            return redirect(url_for("passenger.dashboard"))
        else:
            flash("Invalid credentials. Please verify your mobile number/username and password.", "danger")

    return render_template("auth/login.html", title="Sign In", form=form)


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    """Sign out user and invalidate active session."""
    if current_user.is_authenticated:
        logout_user()
        session.clear()
        flash("You have been signed out securely.", "info")
    return redirect(url_for("main.index"))
