import re
import calendar as calendar_mod
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify, session
from db import get_db, execute
from utils import availability as avail
from utils import waitlist
from utils.security import hash_password, current_customer_id, customer_required, login_customer

bp = Blueprint("api", __name__, url_prefix="/api")

PHONE_RE = re.compile(r"^0\d{8,9}$")


def normalize_phone(phone):
    return re.sub(r"[\s\-]", "", phone or "")


@bp.route("/services")
def services():
    rows = get_db().execute(
        "SELECT id, name, description, price, duration_minutes FROM services WHERE active = 1 ORDER BY sort_order, id"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.route("/availability")
def availability():
    date_str = request.args.get("date", "")
    service_id = request.args.get("service_id", "")
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "invalid_date"}), 400

    service = get_db().execute("SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)).fetchone()
    if not service:
        return jsonify({"error": "invalid_service"}), 400

    today = datetime.now().date()
    req_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    if req_date < today:
        return jsonify({"open": False, "reason": "past", "slots": []})
    if not avail.is_date_within_booking_window(date_str, today):
        return jsonify({"open": False, "reason": "too_far", "slots": []})

    status = avail.day_status(date_str)
    if not status["open"]:
        return jsonify({"open": False, "reason": status["reason"], "label": status.get("label", ""), "slots": []})

    slots = avail.available_slots(date_str, service["duration_minutes"])
    return jsonify({"open": True, "slots": slots})


@bp.route("/next-slot")
def next_slot():
    service = get_db().execute(
        "SELECT * FROM services WHERE id = ? AND active = 1", (request.args.get("service_id", ""),)
    ).fetchone()
    if not service:
        return jsonify({"error": "invalid_service"}), 400
    return jsonify({"slot": avail.next_available_slot(service["duration_minutes"])})


@bp.route("/waitlist", methods=["POST"])
@customer_required
def join_waitlist():
    data = request.get_json(silent=True) or {}
    service = get_db().execute(
        "SELECT * FROM services WHERE id = ? AND active = 1", (data.get("service_id"),)
    ).fetchone()
    if not service:
        return jsonify({"ok": False, "error": "שירות לא תקין"}), 400
    try:
        waitlist.join(current_customer_id(), service["id"], service["duration_minutes"], data.get("date"))
    except waitlist.WaitlistError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True})


@bp.route("/month-status")
def month_status():
    try:
        year = int(request.args.get("year"))
        month = int(request.args.get("month"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid"}), 400

    days_in_month = calendar_mod.monthrange(year, month)[1]
    today = datetime.now().date()
    result = {}
    for day in range(1, days_in_month + 1):
        d = datetime(year, month, day).date()
        date_str = d.strftime("%Y-%m-%d")
        if d < today:
            result[date_str] = {"open": False, "reason": "past"}
        elif not avail.is_date_within_booking_window(date_str, today):
            result[date_str] = {"open": False, "reason": "too_far"}
        else:
            status = avail.day_status(date_str)
            result[date_str] = status
    return jsonify(result)


@bp.route("/book", methods=["POST"])
def book():
    data = request.get_json(silent=True) or {}
    service_id = data.get("service_id")
    date_str = data.get("date", "")
    start_time = data.get("start_time", "")
    full_name = (data.get("full_name") or "").strip()
    phone = normalize_phone(data.get("phone") or "")
    email = (data.get("email") or "").strip()
    create_account = bool(data.get("create_account"))
    password = data.get("password") or ""

    service = get_db().execute("SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)).fetchone()
    if not service:
        return jsonify({"ok": False, "error": "שירות לא תקין"}), 400

    try:
        avail.validate_customer_slot(date_str, start_time, service["duration_minutes"])
    except avail.SlotUnavailableError as e:
        return jsonify({"ok": False, "error": str(e), "conflict": True}), 400

    cust_id = current_customer_id()
    if not cust_id:
        if len(full_name) < 2:
            return jsonify({"ok": False, "error": "נא להזין שם מלא", "field": "full_name"}), 400
        if not PHONE_RE.match(phone):
            return jsonify({"ok": False, "error": "מספר טלפון לא תקין", "field": "phone"}), 400
        if create_account and len(password) < 4:
            return jsonify({"ok": False, "error": "הסיסמה חייבת להכיל לפחות 4 תווים", "field": "password"}), 400

        existing = get_db().execute("SELECT * FROM customers WHERE phone = ?", (phone,)).fetchone()
        if existing:
            cust_id = existing["id"]
            execute("UPDATE customers SET full_name = ?, email = COALESCE(NULLIF(?, ''), email) WHERE id = ?",
                    (full_name, email, cust_id))
            if create_account and not existing["password_hash"]:
                execute("UPDATE customers SET password_hash = ?, is_guest = 0 WHERE id = ?",
                        (hash_password(password), cust_id))
                login_customer(cust_id)
        else:
            cust_id = execute(
                "INSERT INTO customers (full_name, phone, email, password_hash, is_guest) VALUES (?, ?, ?, ?, ?)",
                (full_name, phone, email, hash_password(password) if create_account else None, 0 if create_account else 1),
            )
            if create_account:
                login_customer(cust_id)

        if not create_account:
            guest_ids = session.get("guest_bookings", [])
            session["guest_bookings"] = guest_ids  # placeholder, appointment id appended below

    try:
        appointment_id = avail.create_appointment_atomic(
            customer_id=cust_id,
            service_id=service["id"],
            date_str=date_str,
            start_time=start_time,
            price=service["price"],
            service_name=service["name"],
            duration_minutes=service["duration_minutes"],
        )
    except avail.SlotUnavailableError as e:
        return jsonify({"ok": False, "error": str(e), "conflict": True}), 409

    waitlist.remove_for_day(cust_id, date_str)

    if not current_customer_id():
        guest_ids = session.get("guest_bookings", [])
        guest_ids.append(appointment_id)
        session["guest_bookings"] = guest_ids

    return jsonify({"ok": True, "appointment_id": appointment_id, "redirect": f"/book/confirmation/{appointment_id}"})
