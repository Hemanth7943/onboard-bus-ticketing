"""Tests for administrator provisioning service and setup command."""

import pytest
from app.services.user_service import UserService
from app.models.user import User


def test_create_admin_service(app):
    """Test administrative user provisioning without hardcoded credentials."""
    admin = UserService.create_admin_user(
        username="super_admin",
        email="superadmin@bmtc.internal",
        password="SuperAdminSecretPass!99",
        full_name="Chief Administrator",
    )
    assert admin is not None
    assert admin.username == "super_admin"
    assert admin.role == "admin"
    assert admin.check_password("SuperAdminSecretPass!99") is True
    assert admin.check_password("wrong_password") is False


def test_create_admin_validation(app):
    """Verify administrator creation rejects empty or insecure passwords."""
    with pytest.raises(ValueError) as exc:
        UserService.create_admin_user(username="adm", email="invalid-email", password="123")
    assert "at least 8 characters" in str(exc.value) or "valid email" in str(exc.value)

    with pytest.raises(ValueError) as exc:
        UserService.create_admin_user(username="valid_adm", email="admin@test.com", password="short")
    assert "at least 8 characters" in str(exc.value)


def test_create_admin_cli_command(runner):
    """Test flask create-admin CLI command execution with options."""
    result = runner.invoke(
        args=[
            "create-admin",
            "--username",
            "cli_admin",
            "--email",
            "cli_admin@bmtc.test",
            "--full-name",
            "CLI Admin User",
            "--password",
            "ComplexPassword!2026",
        ]
    )
    assert result.exit_code == 0
    assert "created/updated successfully" in result.output

    # Verify user exists in database with admin role
    admin_user = User.query.filter_by(username="cli_admin").first()
    assert admin_user is not None
    assert admin_user.role == "admin"
    assert admin_user.check_password("ComplexPassword!2026") is True
