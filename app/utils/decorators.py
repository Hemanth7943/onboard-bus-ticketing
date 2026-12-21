"""Role-based access control and security decorators."""

from functools import wraps
from flask import abort, request, jsonify, redirect, url_for, flash
from flask_login import current_user


def admin_required(fn):
    """Ensure current user is authenticated and holds the 'admin' role."""
    @wraps(fn)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated:
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"error": "Unauthorized", "message": "Authentication required."}), 401
            flash("Please sign in as an administrator to access this area.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        if not current_user.is_admin():
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"error": "Forbidden", "message": "Administrator privileges required."}), 403
            abort(403)

        return fn(*args, **kwargs)

    return decorated_view


def role_required(*roles):
    """Ensure current user has at least one of the specified roles."""
    def decorator(fn):
        @wraps(fn)
        def decorated_view(*args, **kwargs):
            if not current_user.is_authenticated:
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify({"error": "Unauthorized", "message": "Authentication required."}), 401
                flash("Please sign in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            if current_user.role not in roles:
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify({"error": "Forbidden", "message": "Access denied for your role."}), 403
                abort(403)

            return fn(*args, **kwargs)

        return decorated_view

    return decorator


def verify_user_access_or_admin(target_user_id: int):
    """Verify that current user is accessing their own records or is an administrator.

    Raises:
        HTTP 403 Forbidden if an unauthorized user attempts to view another user's records.
    """
    if not current_user.is_authenticated:
        abort(401)
    if current_user.is_admin():
        return True
    if current_user.id != target_user_id:
        abort(403)
    return True
