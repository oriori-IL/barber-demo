import re
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from db import get_db, execute
from utils.security import hash_password, login_customer, logout_customer, current_customer_id

bp = Blueprint("auth", __name__)

PHONE_RE = re.compile(r"^0\d{8,9}$")


def normalize_phone(phone):
    return re.sub(r"[\s\-]", "", phone or "")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_customer_id():
        return redirect(url_for("account.appointments"))

    errors = {}
    form = {"full_name": "", "phone": "", "email": ""}
    if request.method == "POST":
        form["full_name"] = request.form.get("full_name", "").strip()
        form["phone"] = normalize_phone(request.form.get("phone", ""))
        form["email"] = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if len(form["full_name"]) < 2:
            errors["full_name"] = "נא להזין שם מלא"
        if not PHONE_RE.match(form["phone"]):
            errors["phone"] = "מספר טלפון לא תקין (לדוגמה 0501234567)"
        if len(password) < 4:
            errors["password"] = "הסיסמה חייבת להכיל לפחות 4 תווים"

        if not errors:
            existing = get_db().execute(
                "SELECT id, password_hash FROM customers WHERE phone = ?", (form["phone"],)
            ).fetchone()
            if existing and existing["password_hash"]:
                errors["phone"] = "כבר קיים חשבון עם מספר הטלפון הזה. נסה/י להתחבר."
            elif existing and not existing["password_hash"]:
                # upgrade a former guest record into a full account
                execute(
                    "UPDATE customers SET full_name = ?, email = ?, password_hash = ?, is_guest = 0 WHERE id = ?",
                    (form["full_name"], form["email"], hash_password(password), existing["id"]),
                )
                login_customer(existing["id"])
                flash("החשבון נוצר בהצלחה!", "success")
                return redirect(request.args.get("next") or url_for("account.appointments"))
            else:
                new_id = execute(
                    "INSERT INTO customers (full_name, phone, email, password_hash, is_guest) VALUES (?, ?, ?, ?, 0)",
                    (form["full_name"], form["phone"], form["email"], hash_password(password)),
                )
                login_customer(new_id)
                flash("החשבון נוצר בהצלחה!", "success")
                return redirect(request.args.get("next") or url_for("account.appointments"))

    return render_template("public/register.html", errors=errors, form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Returning-customer login: phone number only, no password required."""
    if current_customer_id():
        return redirect(url_for("account.appointments"))

    error = None
    phone = request.args.get("phone", "")
    if request.method == "POST":
        phone = normalize_phone(request.form.get("phone", ""))
        if not PHONE_RE.match(phone):
            error = "מספר טלפון לא תקין (לדוגמה 0501234567)"
        else:
            row = get_db().execute("SELECT * FROM customers WHERE phone = ?", (phone,)).fetchone()
            if row:
                login_customer(row["id"])
                return redirect(request.args.get("next") or url_for("account.appointments"))
            error = "לא נמצא חשבון עם מספר הטלפון הזה. אפשר לקבוע תור כדי להירשם אוטומטית."

    return render_template("public/login.html", error=error, phone=phone)


@bp.route("/logout")
def logout():
    logout_customer()
    return redirect(url_for("public.home"))


@bp.route("/welcome", methods=["GET", "POST"])
def welcome():
    """Entry gate: every visitor identifies with name + phone before seeing the site."""
    next_url = request.args.get("next") or url_for("public.home")
    if current_customer_id():
        return redirect(next_url)

    errors = {}
    form = {"full_name": "", "phone": ""}
    if request.method == "POST":
        form["full_name"] = request.form.get("full_name", "").strip()
        form["phone"] = normalize_phone(request.form.get("phone", ""))

        if len(form["full_name"]) < 2:
            errors["full_name"] = "נא להזין שם מלא"
        if not PHONE_RE.match(form["phone"]):
            errors["phone"] = "מספר טלפון לא תקין (לדוגמה 0501234567)"

        if not errors:
            existing = get_db().execute(
                "SELECT id FROM customers WHERE phone = ?", (form["phone"],)
            ).fetchone()
            if existing:
                # returning customer - phone number alone is enough to recognize them
                execute("UPDATE customers SET full_name = ? WHERE id = ?", (form["full_name"], existing["id"]))
                login_customer(existing["id"])
            else:
                new_id = execute(
                    "INSERT INTO customers (full_name, phone, is_guest) VALUES (?, ?, 1)",
                    (form["full_name"], form["phone"]),
                )
                login_customer(new_id)
            return redirect(next_url)

    return render_template("public/welcome.html", errors=errors, form=form)
