"""Authentication helpers: password hashing + session-based login guards.

We use Flask's signed-cookie sessions (backed by itsdangerous, already a
Flask dependency) instead of hand-rolled JWTs - it gives us the same
"stateless, tamper-proof token" property with zero extra dependencies.
Two independent identities can be logged in at once (a customer session and
an admin session are stored under different session keys), matching the
requirement that customer accounts and the admin area are fully separate.
"""
from functools import wraps
from flask import session, redirect, url_for, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

hash_password = generate_password_hash
verify_password = check_password_hash


def login_customer(customer_id):
    session["customer_id"] = customer_id
    session.permanent = True


def logout_customer():
    session.pop("customer_id", None)


def current_customer_id():
    return session.get("customer_id")


def login_admin(admin_id):
    session["admin_id"] = admin_id
    session.permanent = True


def logout_admin():
    session.pop("admin_id", None)


def current_admin_id():
    return session.get("admin_id")


def customer_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_customer_id():
            if request.path.startswith("/api/"):
                return jsonify({"error": "authentication_required"}), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_admin_id():
            if request.path.startswith("/admin/api/"):
                return jsonify({"error": "authentication_required"}), 401
            return redirect(url_for("admin_auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped
