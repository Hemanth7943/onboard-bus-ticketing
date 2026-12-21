"""Comprehensive test suite for Phase 3: Authentication, passenger profiles, and RBAC."""

import re
from datetime import date, timedelta
import pytest
from flask import url_for
from app import create_app
from app.extensions import db
from app.models.user import User


def get_csrf_token(client, url):
    """Helper to extract CSRF token from rendered HTML form."""
    response = client.get(url)
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+type="hidden"\s+value="([^"]+)"', html)
    if not match:
        match = re.search(r'value="([^"]+)"\s+name="csrf_token"', html)
    return match.group(1) if match else None


def test_password_hashing_security(app):
    """Test that passwords are never stored in plaintext and require >= 8 characters."""
    user = User(
        username="secure_passenger",
        mobile_number="9876500001",
        full_name="Secure Passenger",
        role="passenger",
    )
    user.set_password("CorrectHorseBatteryStaple!123")

    assert user.password_hash != "CorrectHorseBatteryStaple!123"
    assert user.password_hash.startswith("scrypt:") or user.password_hash.startswith("pbkdf2:")
    assert user.check_password("CorrectHorseBatteryStaple!123") is True
    assert user.check_password("WrongPassword123") is False

    # Short password rejection
    with pytest.raises(ValueError) as exc:
        user.set_password("short")
    assert "at least 8 characters" in str(exc.value)


def test_successful_passenger_registration(client, app):
    """Test valid passenger registration creates account and logs user in."""
    data = {
        "full_name": "Kavitha Murthy",
        "mobile_number": "9876543210",
        "email": "kavitha@example.com",
        "date_of_birth": "1995-05-15",
        "gender": "female",
        "preferred_language": "kn",
        "emergency_contact": "9876500000",
        "password": "Password!12345",
        "confirm_password": "Password!12345",
    }
    response = client.post("/auth/register", data=data, follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    # Verify redirected to passenger dashboard
    assert "Passenger Dashboard" in html
    assert "Kavitha Murthy" in html

    # Check database
    with app.app_context():
        user = User.query.filter_by(mobile_number="9876543210").first()
        assert user is not None
        assert user.full_name == "Kavitha Murthy"
        assert user.role == "passenger"
        assert user.email == "kavitha@example.com"
        assert user.preferred_language == "kn"
        assert user.gender == "female"
        assert user.date_of_birth == date(1995, 5, 15)


def test_unsuccessful_registration_invalid_inputs(client, app):
    """Test registration rejects invalid mobile number, short passwords, and future DOB."""
    # 1. Invalid mobile number format (less than 10 digits)
    res1 = client.post(
        "/auth/register",
        data={
            "full_name": "Test User",
            "mobile_number": "12345",
            "password": "ValidPassword!123",
            "confirm_password": "ValidPassword!123",
        },
    )
    assert res1.status_code == 200
    assert "valid 10-digit Indian mobile number" in res1.get_data(as_text=True)

    # 2. Password mismatch
    res2 = client.post(
        "/auth/register",
        data={
            "full_name": "Test User",
            "mobile_number": "9876500002",
            "password": "Password!123",
            "confirm_password": "DifferentPassword!123",
        },
    )
    assert res2.status_code == 200
    assert "Passwords must match" in res2.get_data(as_text=True)

    # 3. Future date of birth
    future_date = (date.today() + timedelta(days=365)).isoformat()
    res3 = client.post(
        "/auth/register",
        data={
            "full_name": "Test User",
            "mobile_number": "9876500003",
            "date_of_birth": future_date,
            "password": "ValidPassword!123",
            "confirm_password": "ValidPassword!123",
        },
    )
    assert res3.status_code == 200
    assert "cannot be in the future" in res3.get_data(as_text=True)


def test_duplicate_account_prevention(client, app):
    """Test duplicate mobile numbers and email addresses are rejected."""
    with app.app_context():
        user = User(
            username="9876511111",
            mobile_number="9876511111",
            email="existing@bmtc.test",
            full_name="Existing User",
            role="passenger",
        )
        user.set_password("Password!123")
        db.session.add(user)
        db.session.commit()

    # Try registering duplicate mobile number
    res_mobile = client.post(
        "/auth/register",
        data={
            "full_name": "New User",
            "mobile_number": "9876511111",
            "password": "Password!123",
            "confirm_password": "Password!123",
        },
    )
    assert "already registered" in res_mobile.get_data(as_text=True)

    # Try registering duplicate email
    res_email = client.post(
        "/auth/register",
        data={
            "full_name": "New User",
            "mobile_number": "9876522222",
            "email": "existing@bmtc.test",
            "password": "Password!123",
            "confirm_password": "Password!123",
        },
    )
    assert "already in use" in res_email.get_data(as_text=True)


def test_successful_and_failed_login(client, app):
    """Test login with mobile number/email, and verify safe generic error messages on failure."""
    with app.app_context():
        user = User(
            username="9876533333",
            mobile_number="9876533333",
            email="passenger3@bmtc.test",
            full_name="Passenger Three",
            role="passenger",
        )
        user.set_password("SecretPassword!123")
        db.session.add(user)
        db.session.commit()

    # Failed login: wrong password
    res_fail = client.post(
        "/auth/login",
        data={"identifier": "9876533333", "password": "WrongPassword!"},
    )
    assert res_fail.status_code == 200
    # Safe error message: does not reveal user existence
    assert "Invalid credentials" in res_fail.get_data(as_text=True)

    # Failed login: non-existent account
    res_fail2 = client.post(
        "/auth/login",
        data={"identifier": "9999999999", "password": "AnyPassword!123"},
    )
    assert "Invalid credentials" in res_fail2.get_data(as_text=True)

    # Successful login via mobile number
    res_success_mobile = client.post(
        "/auth/login",
        data={"identifier": "9876533333", "password": "SecretPassword!123"},
        follow_redirects=True,
    )
    assert res_success_mobile.status_code == 200
    assert "Passenger Dashboard" in res_success_mobile.get_data(as_text=True)
    assert "Passenger Three" in res_success_mobile.get_data(as_text=True)

    # Logout
    client.get("/auth/logout")

    # Successful login via email
    res_success_email = client.post(
        "/auth/login",
        data={"identifier": "passenger3@bmtc.test", "password": "SecretPassword!123"},
        follow_redirects=True,
    )
    assert res_success_email.status_code == 200
    assert "Passenger Dashboard" in res_success_email.get_data(as_text=True)


def test_logout_and_session_invalidation(client, app):
    """Test logout clears session and prevents access to authenticated pages."""
    with app.app_context():
        user = User(
            username="9876544444",
            mobile_number="9876544444",
            full_name="Logout User",
            role="passenger",
        )
        user.set_password("LogoutPassword!123")
        db.session.add(user)
        db.session.commit()

    # Log in
    client.post(
        "/auth/login",
        data={"identifier": "9876544444", "password": "LogoutPassword!123"},
    )

    # Can access dashboard
    assert client.get("/passenger/dashboard").status_code == 200

    # Log out
    logout_res = client.get("/auth/logout", follow_redirects=True)
    assert logout_res.status_code == 200
    assert "signed out securely" in logout_res.get_data(as_text=True)

    # Dashboard now redirects to login
    dash_after_logout = client.get("/passenger/dashboard")
    assert dash_after_logout.status_code == 302
    assert "/auth/login" in dash_after_logout.headers["Location"]


def test_unauthenticated_access_to_protected_pages(client):
    """Verify protected endpoints redirect unauthenticated users to login."""
    # Passenger dashboard
    r1 = client.get("/passenger/dashboard")
    assert r1.status_code == 302
    assert "/auth/login" in r1.headers["Location"]

    # Passenger profile
    r2 = client.get("/passenger/profile")
    assert r2.status_code == 302
    assert "/auth/login" in r2.headers["Location"]

    # Admin dashboard
    r3 = client.get("/admin/dashboard")
    assert r3.status_code == 302
    assert "/auth/login" in r3.headers["Location"]


def test_passengers_cannot_access_administrator_pages(client, app):
    """Verify regular passengers are blocked with HTTP 403 from admin endpoints."""
    with app.app_context():
        passenger = User(
            username="regular_commuter",
            mobile_number="9876555555",
            full_name="Regular Commuter",
            role="passenger",
        )
        passenger.set_password("CommuterPass!123")
        db.session.add(passenger)
        db.session.commit()

    # Log in as passenger
    client.post(
        "/auth/login",
        data={"identifier": "9876555555", "password": "CommuterPass!123"},
    )

    # Attempting to access admin dashboard returns 403 Forbidden
    res_admin_dash = client.get("/admin/dashboard")
    assert res_admin_dash.status_code == 403
    assert "403" in res_admin_dash.get_data(as_text=True)
    assert "Access Forbidden" in res_admin_dash.get_data(as_text=True)

    # Attempting to access admin user management returns 403 Forbidden
    res_admin_users = client.get("/admin/users")
    assert res_admin_users.status_code == 403


def test_passenger_cannot_access_another_passengers_profile(client, app):
    """Enforce Task 9: Passengers cannot view or modify another user's profile."""
    with app.app_context():
        p1 = User(
            username="passenger_one",
            mobile_number="9876566661",
            full_name="Passenger One",
            role="passenger",
        )
        p2 = User(
            username="passenger_two",
            mobile_number="9876566662",
            full_name="Passenger Two",
            role="passenger",
        )
        admin = User(
            username="super_admin_user",
            email="admin_user@bmtc.test",
            full_name="Admin User",
            role="admin",
        )
        p1.set_password("PassOne!123")
        p2.set_password("PassTwo!123")
        admin.set_password("AdminPass!123")
        db.session.add_all([p1, p2, admin])
        db.session.commit()

        p1_id = p1.id
        p2_id = p2.id

    # 1. Log in as Passenger One
    client.post("/auth/login", data={"identifier": "9876566661", "password": "PassOne!123"})

    # Passenger One accessing own profile -> 200 OK
    res_own = client.get(f"/passenger/profile/{p1_id}")
    assert res_own.status_code == 200
    assert "Passenger One" in res_own.get_data(as_text=True)

    # Passenger One attempting to access Passenger Two's profile -> 403 Forbidden!
    res_other = client.get(f"/passenger/profile/{p2_id}")
    assert res_other.status_code == 403

    # 2. Log out and log in as Administrator
    client.get("/auth/logout")
    client.post("/auth/login", data={"identifier": "admin_user@bmtc.test", "password": "AdminPass!123"})

    # Administrator can access Passenger Two's profile -> 200 OK
    res_admin_view = client.get(f"/passenger/profile/{p2_id}")
    assert res_admin_view.status_code == 200
    assert "Passenger Two" in res_admin_view.get_data(as_text=True)


def test_csrf_protection_enforcement(monkeypatch):
    """Test CSRF enforcement rejects POST requests without valid CSRF token."""
    csrf_app = create_app("testing")
    csrf_app.config["WTF_CSRF_ENABLED"] = True

    with csrf_app.app_context():
        db.create_all()
        client = csrf_app.test_client()

        # POST without CSRF token must return 400 Bad Request
        res = client.post(
            "/auth/login",
            data={"identifier": "9876500000", "password": "SomePassword123"},
        )
        assert res.status_code == 400

        db.session.remove()
        db.drop_all()


def test_no_aadhaar_or_identity_document_fields_collected(app):
    """Verify that no Aadhaar or government identity fields are collected or stored."""
    user_columns = [col.name.lower() for col in User.__table__.columns]
    forbidden_terms = ["aadhaar", "aadhar", "identity_card", "id_proof", "voter", "pan_card", "passport"]

    for col in user_columns:
        for term in forbidden_terms:
            assert term not in col, f"Forbidden identity field found in User model: {col}"

    from app.forms.auth_forms import PassengerRegistrationForm, PassengerProfileForm

    with app.app_context():
        reg_fields = [f.name.lower() for f in PassengerRegistrationForm()]
        for field in reg_fields:
            for term in forbidden_terms:
                assert term not in field, f"Forbidden identity field found in registration form: {field}"



def test_passenger_profile_editing(client, app):
    """Test passenger profile updates (name, email, language, emergency contact)."""
    with app.app_context():
        user = User(
            username="9876577777",
            mobile_number="9876577777",
            full_name="Original Name",
            role="passenger",
        )
        user.set_password("ValidPassword!123")
        db.session.add(user)
        db.session.commit()

    # Log in
    client.post("/auth/login", data={"identifier": "9876577777", "password": "ValidPassword!123"})

    # Update profile
    update_data = {
        "full_name": "Updated Name",
        "email": "updated@example.com",
        "date_of_birth": "1990-10-20",
        "gender": "male",
        "preferred_language": "hi",
        "emergency_contact": "9876588888",
    }
    res = client.post("/passenger/profile", data=update_data, follow_redirects=True)
    assert res.status_code == 200
    assert "profile information has been updated" in res.get_data(as_text=True)

    with app.app_context():
        updated_user = User.query.filter_by(mobile_number="9876577777").first()
        assert updated_user.full_name == "Updated Name"
        assert updated_user.email == "updated@example.com"
        assert updated_user.preferred_language == "hi"
        assert updated_user.gender == "male"
        assert updated_user.date_of_birth == date(1990, 10, 20)
        assert updated_user.emergency_contact == "9876588888"
