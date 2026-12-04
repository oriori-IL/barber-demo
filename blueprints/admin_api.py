from flask import Blueprint, request, jsonify
from db import get_db
from utils.security import admin_required
from utils import availability as avail

bp = Blueprint("admin_api", __name__, url_prefix="/admin/api")

STATUS_COLORS = {
    "confirmed": "confirmed",
    "completed": "completed",
    "cancelled": "cancelled",
    "no_show": "no_show",
}


@bp.route("/appointments")
@admin_required
def appointments_range():
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    rows = get_db().execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.date >= ? AND a.date <= ? ORDER BY a.date, a.start_time",
        (start, end),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.route("/appointments/<int:appointment_id>")
@admin_required
def appointment_detail_json(appointment_id):
    row = get_db().execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone, c.email AS customer_email FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
        (appointment_id,),
    ).fetchone()
    if not row:
        return jsonify({"error": "not_found"}), 404
    return jsonify(dict(row))


@bp.route("/appointments/<int:appointment_id>/move", methods=["POST"])
@admin_required
def appointment_move(appointment_id):
    data = request.get_json(silent=True) or {}
    date_str = data.get("date")
    start_time = data.get("start_time")

    appt = get_db().execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
    if not appt:
        return jsonify({"ok": False, "error": "not_found"}), 404

    duration = avail.time_to_minutes(appt["end_time"]) - avail.time_to_minutes(appt["start_time"])
    try:
        avail.admin_update_appointment_atomic(
            appointment_id, appt["service_id"], appt["service_name"], appt["price"],
            date_str, start_time, duration,
        )
        return jsonify({"ok": True})
    except avail.SlotUnavailableError as e:
        return jsonify({"ok": False, "error": str(e)}), 409


@bp.route("/day-status")
@admin_required
def admin_day_status():
    date_str = request.args.get("date", "")
    return jsonify(avail.day_status(date_str))
