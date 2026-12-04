from flask import Blueprint, render_template, abort, session, Response
from db import get_db
from utils.security import current_customer_id
from utils.links import whatsapp_link, booking_whatsapp_message, build_ics, google_calendar_link, format_date_he

bp = Blueprint("booking", __name__)


@bp.route("/book")
def book():
    services = get_db().execute(
        "SELECT * FROM services WHERE active = 1 ORDER BY sort_order, id"
    ).fetchall()
    return render_template("public/book.html", services=services)


def _get_owned_appointment(appointment_id):
    appt = get_db().execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone "
        "FROM appointments a JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
        (appointment_id,),
    ).fetchone()
    if not appt:
        return None
    cust_id = current_customer_id()
    guest_ids = session.get("guest_bookings", [])
    if appt["customer_id"] == cust_id or appointment_id in guest_ids:
        return appt
    return None


@bp.route("/book/confirmation/<int:appointment_id>")
def confirmation(appointment_id):
    appt = _get_owned_appointment(appointment_id)
    if not appt:
        abort(404)

    biz = get_db().execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    wa_message = booking_whatsapp_message(appt["customer_name"], appt["service_name"], appt["date"], appt["start_time"])
    wa_link = whatsapp_link(biz["whatsapp_number"], wa_message)
    gcal_link = google_calendar_link(
        title=f"תור ל{appt['service_name']} - {biz['business_name']}",
        description=f"תור אצל {biz['business_name']}",
        location=biz["address"],
        date_str=appt["date"],
        start_time=appt["start_time"],
        end_time=appt["end_time"],
    )
    return render_template(
        "public/confirmation.html",
        appt=appt,
        biz=biz,
        date_he=format_date_he(appt["date"]),
        wa_link=wa_link,
        gcal_link=gcal_link,
    )


@bp.route("/book/confirmation/<int:appointment_id>/calendar.ics")
def confirmation_ics(appointment_id):
    appt = _get_owned_appointment(appointment_id)
    if not appt:
        abort(404)
    biz = get_db().execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    ics = build_ics(
        uid=str(appointment_id),
        title=f"תור ל{appt['service_name']} - {biz['business_name']}",
        description=f"תור אצל {biz['business_name']}",
        location=biz["address"],
        date_str=appt["date"],
        start_time=appt["start_time"],
        end_time=appt["end_time"],
    )
    return Response(
        ics,
        mimetype="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=appointment-{appointment_id}.ics"},
    )
