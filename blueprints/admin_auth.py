from flask import Blueprint, render_template, request, redirect, url_for
from db import get_db
from utils.security import verify_password, login_admin, logout_admin, current_admin_id

bp = Blueprint("admin_auth", __name__, url_prefix="/admin")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_admin_id():
        return redirect(url_for("admin.dashboard"))

    error = None
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM admin_users WHERE username = ?", (username,)).fetchone()
        if row and verify_password(row["password_hash"], password):
            login_admin(row["id"])
            return redirect(request.args.get("next") or url_for("admin.dashboard"))
        error = "שם משתמש או סיסמה שגויים"

    return render_template("admin/login.html", error=error, username=username)


@bp.route("/logout")
def logout():
    logout_admin()
    return redirect(url_for("admin_auth.login"))
