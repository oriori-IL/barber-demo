from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, abort
from db import get_db, execute
from utils.security import customer_required, current_customer_id
from utils import availability as avail
from utils import waitlist

bp = Blueprint("account", __name__, url_prefix="/account")


@bp.route("/appointments")
@customer_required
def appointments():
    cust_id = current_customer_id()
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    now_time = now.strftime("%H:%M")

    upcoming = get_db().execute(
        "SELECT * FROM appointments WHERE customer_id = ? AND status = 'confirmed' "
        "AND (date > ? OR (date = ? AND start_time >= ?)) ORDER BY date, start_time",
        (cust_id, today_str, today_str, now_time),
    ).fetchall()

    history = get_db().execute(
        "SELECT * FROM appointments WHERE customer_id = ? AND "
        "(status != 'confirmed' OR date < ? OR (date = ? AND start_time < ?)) "
        "ORDER BY date DESC, start_time DESC LIMIT 50",
        (cust_id, today_str, today_str, now_time),
    ).fetchall()

    customer = get_db().execute("SELECT * FROM customers WHERE id = ?", (cust_id,)).fetchone()
    return render_template("account/appointments.html", upcoming=upcoming, history=history, customer=customer,
                           waiting=waitlist.upcoming(cust_id))


@bp.route("/waitlist/<int:entry_id>/leave", methods=["POST"])
@customer_required
def leave_waitlist(entry_id):
    execute("DELETE FROM waitlist WHERE id = ? AND customer_id = ?", (entry_id, current_customer_id()))
    flash("יצאת מרשימת ההמתנה", "success")
    return redirect(url_for("account.appointments"))


@bp.route("/appointments/<int:appointment_id>/cancel", methods=["POST"])
@customer_required
def cancel(appointment_id):
    cust_id = current_customer_id()
    appt = get_db().execute(
        "SELECT * FROM appointments WHERE id = ? AND customer_id = ?", (appointment_id, cust_id)
    ).fetchone()
    if not appt:
        abort(404)
    if appt["status"] == "confirmed":
        execute("UPDATE appointments SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?", (appointment_id,))
        avail._calendar_notify(appointment_id)
        flash("התור בוטל בהצלחה", "success")
    return redirect(url_for("account.appointments"))


@bp.route("/appointments/<int:appointment_id>/reschedule", methods=["GET", "POST"])
@customer_required
def reschedule(appointment_id):
    cust_id = current_customer_id()
    appt = get_db().execute(
        "SELECT * FROM appointments WHERE id = ? AND customer_id = ? AND status = 'confirmed'",
        (appointment_id, cust_id),
    ).fetchone()
    if not appt:
        abort(404)

    service = get_db().execute("SELECT * FROM services WHERE id = ?", (appt["service_id"],)).fetchone()

    if request.method == "POST":
        date_str = request.form.get("date", "")
        start_time = request.form.get("start_time", "")
        try:
            avail.validate_customer_slot(date_str, start_time, service["duration_minutes"])
            avail.reschedule_appointment_atomic(appointment_id, date_str, start_time, service["duration_minutes"])
            waitlist.remove_for_day(cust_id, date_str)
            flash("התור עודכן בהצלחה", "success")
            return redirect(url_for("account.appointments"))
        except avail.SlotUnavailableError as e:
            flash(str(e), "error")

    return render_template("account/reschedule.html", appt=appt, service=service)
