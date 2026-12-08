import os
import re
import calendar as calendar_mod
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, current_app
from werkzeug.utils import secure_filename
from db import get_db, execute
from utils.security import admin_required
from utils import availability as avail
from utils import waitlist
from utils.links import whatsapp_link, customer_whatsapp_link, to_international_il, format_date_he

bp = Blueprint("admin", __name__, url_prefix="/admin")

MONTH_NAMES_HE = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני",
                   "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]


def normalize_phone(phone):
    return re.sub(r"[\s\-]", "", phone or "")


def _next_open_day_slots(db):
    """Finds the nearest upcoming open business day (today, if there's still
    time left in it - otherwise the next open day) and counts how many
    bookable start times remain, using the shortest active service as the
    finest-grained yardstick (matches what a customer would actually see)."""
    service = db.execute(
        "SELECT duration_minutes FROM services WHERE active = 1 ORDER BY duration_minutes ASC LIMIT 1"
    ).fetchone()
    if not service:
        return None
    duration = service["duration_minutes"]
    now = datetime.now()
    for offset in range(0, 14):
        d = now + timedelta(days=offset)
        date_str = d.strftime("%Y-%m-%d")
        status = avail.day_status(date_str)
        if not status["open"]:
            continue
        slots = avail.available_slots(date_str, duration, now=now)
        if offset == 0 and not slots:
            # Today is open but nothing bookable is left in it - keep looking.
            continue
        is_today = offset == 0
        is_tomorrow = offset == 1
        if is_today:
            day_label = "היום"
        elif is_tomorrow:
            day_label = "מחר"
        else:
            weekday_idx = avail.python_weekday_to_app_weekday(d.weekday())
            day_label = f"יום {avail.WEEKDAY_NAMES_HE[weekday_idx]} ({d.day}/{d.month})"
        return {"date": date_str, "free_slots": len(slots), "day_label": day_label}
    return None


# =============================== DASHBOARD ===============================

@bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    today = datetime.now().strftime("%Y-%m-%d")
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    week_end = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
    now_time = datetime.now().strftime("%H:%M")

    todays = db.execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.date = ? AND a.status = 'confirmed' ORDER BY a.start_time",
        (today,),
    ).fetchall()
    tomorrows = db.execute(
        "SELECT a.*, c.full_name AS customer_name FROM appointments a JOIN customers c ON c.id = a.customer_id "
        "WHERE a.date = ? AND a.status = 'confirmed' ORDER BY a.start_time",
        (tomorrow,),
    ).fetchall()
    week_count = db.execute(
        "SELECT COUNT(*) c FROM appointments WHERE date >= ? AND date <= ? AND status = 'confirmed'",
        (today, week_end),
    ).fetchone()["c"]
    customers_count = db.execute("SELECT COUNT(*) c FROM customers").fetchone()["c"]
    week_revenue = db.execute(
        "SELECT COALESCE(SUM(price), 0) s FROM appointments WHERE date >= ? AND date <= ? AND status IN ('confirmed','completed')",
        (today, week_end),
    ).fetchone()["s"]
    next_appt = db.execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.status = 'confirmed' "
        "AND (a.date > ? OR (a.date = ? AND a.start_time >= ?)) ORDER BY a.date, a.start_time LIMIT 1",
        (today, today, now_time),
    ).fetchone()
    next_day_slots = _next_open_day_slots(db)

    # Revenue per day for the last 14 days (completed visits) - drives the dashboard chart.
    start14 = (datetime.now() - timedelta(days=13)).strftime("%Y-%m-%d")
    rows = {r["date"]: r["s"] for r in db.execute(
        "SELECT date, COALESCE(SUM(price), 0) s FROM appointments WHERE date >= ? AND date <= ? "
        "AND status = 'completed' GROUP BY date", (start14, today)).fetchall()}
    chart = []
    for i in range(13, -1, -1):
        d = datetime.now() - timedelta(days=i)
        key = d.strftime("%Y-%m-%d")
        chart.append({"label": f"{d.day}/{d.month}", "value": int(rows.get(key, 0)),
                      "weekday": avail.WEEKDAY_NAMES_HE[avail.python_weekday_to_app_weekday(d.weekday())]})
    chart_max = max([c["value"] for c in chart] + [1])
    chart_total = sum(c["value"] for c in chart)

    return render_template(
        "admin/dashboard.html", chart=chart, chart_max=chart_max, chart_total=chart_total,
        todays=todays, tomorrows=tomorrows, week_count=week_count,
        customers_count=customers_count, week_revenue=week_revenue, next_appt=next_appt,
        next_day_slots=next_day_slots, waiting=waitlist.upcoming(),
    )


# =============================== INCOME / REVENUE ===============================

@bp.route("/income")
@admin_required
def income_report():
    db = get_db()
    today = datetime.now()

    month_param = request.args.get("month", "").strip()
    m = re.match(r"^(\d{4})-(\d{2})$", month_param)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        month = max(1, min(12, month))
    else:
        year, month = today.year, today.month

    days_in_month = calendar_mod.monthrange(year, month)[1]
    first_day = datetime(year, month, 1)
    last_day = datetime(year, month, days_in_month)
    start_str = first_day.strftime("%Y-%m-%d")
    end_str = last_day.strftime("%Y-%m-%d")

    prev_month_date = first_day - timedelta(days=1)
    next_month_date = last_day + timedelta(days=1)
    prev_month = prev_month_date.strftime("%Y-%m")
    next_month = next_month_date.strftime("%Y-%m")
    is_current_month = (year == today.year and month == today.month)
    # Don't offer navigating into future months beyond the current one - there's
    # nothing to show there yet.
    next_month_disabled = (year, month) >= (today.year, today.month)

    completed = db.execute(
        "SELECT COALESCE(SUM(price), 0) s, COUNT(*) c FROM appointments "
        "WHERE date >= ? AND date <= ? AND status = 'completed'",
        (start_str, end_str),
    ).fetchone()
    confirmed = db.execute(
        "SELECT COALESCE(SUM(price), 0) s, COUNT(*) c FROM appointments "
        "WHERE date >= ? AND date <= ? AND status = 'confirmed'",
        (start_str, end_str),
    ).fetchone()
    cancelled_count = db.execute(
        "SELECT COUNT(*) c FROM appointments WHERE date >= ? AND date <= ? AND status = 'cancelled'",
        (start_str, end_str),
    ).fetchone()["c"]
    no_show_count = db.execute(
        "SELECT COUNT(*) c FROM appointments WHERE date >= ? AND date <= ? AND status = 'no_show'",
        (start_str, end_str),
    ).fetchone()["c"]

    by_service = db.execute(
        "SELECT service_name, COUNT(*) c, COALESCE(SUM(price), 0) s FROM appointments "
        "WHERE date >= ? AND date <= ? AND status = 'completed' "
        "GROUP BY service_name ORDER BY s DESC",
        (start_str, end_str),
    ).fetchall()

    ledger = db.execute(
        "SELECT a.*, c.full_name AS customer_name FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id "
        "WHERE a.date >= ? AND a.date <= ? AND a.status IN ('completed', 'confirmed') "
        "ORDER BY a.date, a.start_time",
        (start_str, end_str),
    ).fetchall()

    avg_per_appt = (completed["s"] / completed["c"]) if completed["c"] else 0

    return render_template(
        "admin/income.html",
        year=year, month=month, month_label=f"{MONTH_NAMES_HE[month - 1]} {year}",
        completed_revenue=completed["s"], completed_count=completed["c"],
        confirmed_revenue=confirmed["s"], confirmed_count=confirmed["c"],
        cancelled_count=cancelled_count, no_show_count=no_show_count,
        by_service=by_service, ledger=ledger, avg_per_appt=avg_per_appt,
        prev_month=prev_month, next_month=next_month,
        is_current_month=is_current_month, next_month_disabled=next_month_disabled,
    )


@bp.route("/income/add-manual", methods=["POST"])
@admin_required
def income_add_manual():
    """One-click way to log cash/off-system income (e.g. a walk-in haircut
    that was never booked through the site) so it's reflected in the
    monthly totals above. Creates a real appointment row - already marked
    'completed' - under one shared placeholder customer, using a neutral
    "תספורת" service as the default price. It's inserted directly (not
    through create_appointment_atomic) and timed late at night, outside the
    calendar's visible hours, so it never takes up a real booking slot or
    shows up as if a customer had actually booked something."""
    db = get_db()
    placeholder_phone = "0000000000"
    customer = db.execute("SELECT * FROM customers WHERE phone = ?", (placeholder_phone,)).fetchone()
    if customer:
        cust_id = customer["id"]
    else:
        cust_id = execute(
            "INSERT INTO customers (full_name, phone, is_guest) VALUES (?, ?, 1)",
            ("הכנסה ידנית (ללא לקוח)", placeholder_phone),
        )

    service = db.execute(
        "SELECT * FROM services WHERE active = 1 AND name = 'תספורת' ORDER BY id LIMIT 1"
    ).fetchone()
    if not service:
        service = db.execute(
            "SELECT * FROM services WHERE active = 1 ORDER BY sort_order, id LIMIT 1"
        ).fetchone()
    if not service:
        flash("אין שירותים פעילים - יש להוסיף שירות לפני הוספת הכנסה ידנית", "error")
        return redirect(url_for("admin.income_report"))

    today_str = datetime.now().strftime("%Y-%m-%d")
    execute(
        "INSERT INTO appointments (customer_id, service_id, date, start_time, end_time, price, service_name, status) "
        "VALUES (?, ?, ?, '23:45', '23:59', ?, ?, 'completed')",
        (cust_id, service["id"], today_str, service["price"], service["name"]),
    )
    flash(f"נוספה הכנסה ידנית של ₪{int(service['price'])} ({service['name']})", "success")
    return redirect(url_for("admin.income_report"))


# =============================== CALENDAR ===============================

@bp.route("/calendar")
@admin_required
def calendar_view():
    return render_template("admin/calendar.html")


# =============================== APPOINTMENTS ===============================

@bp.route("/appointments")
@admin_required
def appointments_list():
    db = get_db()
    date_filter = request.args.get("date", "")
    service_filter = request.args.get("service_id", "")
    status_filter = request.args.get("status", "")
    q = request.args.get("q", "").strip()
    view = request.args.get("view", "upcoming")

    sql = ("SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
           "JOIN customers c ON c.id = a.customer_id WHERE 1=1")
    params = []

    if date_filter:
        sql += " AND a.date = ?"
        params.append(date_filter)
    elif view == "today":
        sql += " AND a.date = ?"
        params.append(datetime.now().strftime("%Y-%m-%d"))
    elif view == "upcoming":
        sql += " AND a.date >= ? AND a.status = 'confirmed'"
        params.append(datetime.now().strftime("%Y-%m-%d"))

    if service_filter:
        sql += " AND a.service_id = ?"
        params.append(service_filter)
    if status_filter == "not_completed":
        # "not completed" means still pending - a confirmed appointment that
        # hasn't happened/been marked yet - not "anything but completed",
        # so cancelled and no-show appointments are intentionally excluded.
        sql += " AND a.status = 'confirmed'"
    elif status_filter:
        sql += " AND a.status = ?"
        params.append(status_filter)
    if q:
        sql += " AND (c.full_name LIKE ? OR c.phone LIKE ?)"
        params.extend([f"%{q}%", f"%{q}%"])

    # Upcoming / today read best in chronological order; history (all) newest first.
    ascending = bool(date_filter) or view in ("upcoming", "today")
    order = "ASC" if ascending else "DESC"
    sql += f" ORDER BY a.date {order}, a.start_time {order} LIMIT 300"
    rows = db.execute(sql, params).fetchall()
    services = db.execute("SELECT * FROM services ORDER BY sort_order, id").fetchall()

    # Group appointments by day so the list reads like a diary.
    today_str = datetime.now().strftime("%Y-%m-%d")
    tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    days = []
    for r in rows:
        if not days or days[-1]["date"] != r["date"]:
            try:
                label = format_date_he(r["date"])
            except ValueError:
                label = r["date"]
            if r["date"] == today_str:
                label = "היום · " + label
            elif r["date"] == tomorrow_str:
                label = "מחר · " + label
            days.append({"date": r["date"], "label": label, "items": [], "total": 0,
                         "is_past": r["date"] < today_str})
        days[-1]["items"].append(r)
        if r["status"] in ("confirmed", "completed"):
            days[-1]["total"] += r["price"] or 0

    return render_template(
        "admin/appointments_list.html", appointments=rows, days=days, services=services, today=today_str,
        date_filter=date_filter, service_filter=service_filter, status_filter=status_filter,
        q=q, view=view,
    )


@bp.route("/appointments/new", methods=["GET", "POST"])
@admin_required
def appointment_new():
    db = get_db()
    services = db.execute("SELECT * FROM services WHERE active = 1 ORDER BY sort_order, id").fetchall()
    error = None
    form = {"full_name": "", "phone": "", "service_id": "", "date": "", "start_time": ""}

    if request.method == "POST":
        form["full_name"] = request.form.get("full_name", "").strip()
        form["phone"] = normalize_phone(request.form.get("phone", ""))
        form["service_id"] = request.form.get("service_id", "")
        form["date"] = request.form.get("date", "")
        form["start_time"] = request.form.get("start_time", "")

        service = db.execute("SELECT * FROM services WHERE id = ?", (form["service_id"],)).fetchone()
        if not service:
            error = "יש לבחור שירות"
        elif len(form["full_name"]) < 2 or not form["phone"]:
            error = "יש להזין שם וטלפון של הלקוח"
        else:
            customer = db.execute("SELECT * FROM customers WHERE phone = ?", (form["phone"],)).fetchone()
            if customer:
                cust_id = customer["id"]
                execute("UPDATE customers SET full_name = ? WHERE id = ?", (form["full_name"], cust_id))
            else:
                cust_id = execute(
                    "INSERT INTO customers (full_name, phone, is_guest) VALUES (?, ?, 1)",
                    (form["full_name"], form["phone"]),
                )
            try:
                appt_id = avail.create_appointment_atomic(
                    customer_id=cust_id, service_id=service["id"], date_str=form["date"],
                    start_time=form["start_time"], price=service["price"], service_name=service["name"],
                    duration_minutes=service["duration_minutes"],
                )
                flash("התור נוצר בהצלחה", "success")
                return redirect(url_for("admin.appointment_detail", appointment_id=appt_id))
            except avail.SlotUnavailableError as e:
                error = str(e)

    return render_template("admin/appointment_form.html", services=services, error=error, form=form, appt=None)


@bp.route("/appointments/<int:appointment_id>", methods=["GET", "POST"])
@admin_required
def appointment_detail(appointment_id):
    db = get_db()
    appt = db.execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone, c.email AS customer_email, c.id AS cust_id "
        "FROM appointments a JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
        (appointment_id,),
    ).fetchone()
    if not appt:
        abort(404)
    services = db.execute("SELECT * FROM services ORDER BY sort_order, id").fetchall()
    error = None

    if request.method == "POST":
        service_id = request.form.get("service_id")
        date_str = request.form.get("date", "")
        start_time = request.form.get("start_time", "")
        notes = request.form.get("notes", "")
        service = db.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()

        try:
            avail.admin_update_appointment_atomic(
                appointment_id, service["id"], service["name"], service["price"],
                date_str, start_time, service["duration_minutes"],
            )
            execute("UPDATE appointments SET notes = ? WHERE id = ?", (notes, appointment_id))
            flash("התור עודכן בהצלחה", "success")
            return redirect(url_for("admin.appointment_detail", appointment_id=appointment_id))
        except avail.SlotUnavailableError as e:
            error = str(e)
        appt = db.execute(
            "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone, c.email AS customer_email, c.id AS cust_id "
            "FROM appointments a JOIN customers c ON c.id = a.customer_id WHERE a.id = ?",
            (appointment_id,),
        ).fetchone()

    return render_template("admin/appointment_form.html", services=services, error=error, form=None, appt=appt)


@bp.route("/appointments/<int:appointment_id>/status/<action>", methods=["POST"])
@admin_required
def appointment_status(appointment_id, action):
    mapping = {"cancel": "cancelled", "complete": "completed", "no-show": "no_show", "restore": "confirmed"}
    if action not in mapping:
        abort(400)
    execute("UPDATE appointments SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (mapping[action], appointment_id))
    if action in ("cancel", "no-show", "restore"):
        avail._calendar_notify(appointment_id)
    flash("סטטוס התור עודכן", "success")
    return redirect(request.referrer or url_for("admin.appointments_list"))


@bp.route("/appointments/<int:appointment_id>/payment/<action>", methods=["POST"])
@admin_required
def appointment_payment(appointment_id, action):
    mapping = {"mark-paid": 1, "mark-unpaid": 0}
    if action not in mapping:
        abort(400)
    execute("UPDATE appointments SET is_paid = ?, updated_at = datetime('now') WHERE id = ?",
            (mapping[action], appointment_id))
    flash("סטטוס התשלום עודכן", "success")
    return redirect(request.referrer or url_for("admin.appointments_list"))


# =============================== WAITLIST ===============================

@bp.route("/waitlist")
@admin_required
def waitlist_list():
    entries = waitlist.upcoming()
    for e in entries:
        e["wa_link"] = whatsapp_link(
            to_international_il(e["customer_phone"]),
            f"היי {e['customer_name'].split(' ')[0]}, התפנה מקום ל{e['service_name']} "
            f"ב{format_date_he(e['date'])}, בשעה {e['slots'][0]}. מתאים לך?",
        ) if e["slots"] else customer_whatsapp_link(e["customer_phone"])
    return render_template("admin/waitlist.html", entries=entries)


@bp.route("/waitlist/<int:entry_id>/delete", methods=["POST"])
@admin_required
def waitlist_delete(entry_id):
    execute("DELETE FROM waitlist WHERE id = ?", (entry_id,))
    flash("הלקוח הוסר מרשימת ההמתנה", "success")
    return redirect(url_for("admin.waitlist_list"))


# =============================== CUSTOMERS ===============================

@bp.route("/customers")
@admin_required
def customers_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    sql = (
        "SELECT c.*, COUNT(a.id) AS appt_count, MAX(a.date) AS last_appt, "
        "COALESCE(SUM(CASE WHEN a.status = 'completed' THEN a.price ELSE 0 END), 0) AS total_spent "
        "FROM customers c LEFT JOIN appointments a ON a.customer_id = c.id "
    )
    params = []
    if q:
        sql += " WHERE c.full_name LIKE ? OR c.phone LIKE ? "
        params.extend([f"%{q}%", f"%{q}%"])
    sql += " GROUP BY c.id ORDER BY c.created_at DESC LIMIT 300"
    rows = db.execute(sql, params).fetchall()
    return render_template("admin/customers_list.html", customers=rows, q=q)


@bp.route("/customers/<int:customer_id>")
@admin_required
def customer_detail(customer_id):
    db = get_db()
    customer = db.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not customer:
        abort(404)
    appts = db.execute(
        "SELECT * FROM appointments WHERE customer_id = ? ORDER BY date DESC, start_time DESC", (customer_id,)
    ).fetchall()
    return render_template("admin/customer_detail.html", customer=customer, appointments=appts)


# =============================== BROADCAST (message to all customers) ===============================

BROADCAST_AUDIENCES = {
    "all": "כל הלקוחות",
    "recent": "לקוחות שביקרו ב-3 החודשים האחרונים",
    "upcoming": "לקוחות עם תור עתידי",
}
BROADCAST_MAX_LEN = 900


def _broadcast_customers(db):
    """Every customer with the facts the audience filters need."""
    today = datetime.now().strftime("%Y-%m-%d")
    since = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
    rows = db.execute(
        "SELECT c.id, c.full_name, c.phone, "
        "MAX(CASE WHEN a.status <> 'cancelled' AND a.date <= ? THEN a.date END) AS last_visit, "
        "SUM(CASE WHEN a.status = 'confirmed' AND a.date >= ? THEN 1 ELSE 0 END) AS upcoming "
        "FROM customers c LEFT JOIN appointments a ON a.customer_id = c.id "
        "GROUP BY c.id, c.full_name, c.phone ORDER BY c.full_name",
        (today, today),
    ).fetchall()
    out = []
    for r in rows:
        digits = to_international_il(r["phone"])
        if len(digits) < 11:  # no usable phone number
            continue
        out.append({
            "id": r["id"],
            "name": r["full_name"],
            "first_name": (r["full_name"] or "").split()[0] if r["full_name"] else "",
            "phone": r["phone"],
            "digits": digits,
            "recent": bool(r["last_visit"] and r["last_visit"] >= since),
            "upcoming": bool(r["upcoming"]),
        })
    return out


def _filter_audience(customers, audience):
    if audience == "recent":
        return [c for c in customers if c["recent"]]
    if audience == "upcoming":
        return [c for c in customers if c["upcoming"]]
    return customers


@bp.route("/broadcast")
@admin_required
def broadcast():
    from utils import whatsapp_api
    db = get_db()
    customers = _broadcast_customers(db)
    history = db.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 10").fetchall()
    return render_template(
        "admin/broadcast.html", customers=customers, audiences=BROADCAST_AUDIENCES,
        counts={k: len(_filter_audience(customers, k)) for k in BROADCAST_AUDIENCES},
        history=history, api_ok=whatsapp_api.is_configured(), max_len=BROADCAST_MAX_LEN,
    )


def _read_broadcast_form():
    message = (request.form.get("message") or "").strip()[:BROADCAST_MAX_LEN]
    audience = request.form.get("audience", "all")
    if audience not in BROADCAST_AUDIENCES:
        audience = "all"
    return message, audience


@bp.route("/broadcast/log", methods=["POST"])
@admin_required
def broadcast_log():
    """Records a broadcast sent one by one from the barber's own WhatsApp (called by the page's script)."""
    message, audience = _read_broadcast_form()
    if not message:
        return {"ok": False}, 400
    sent = max(0, int(request.form.get("sent", "0") or 0))
    total = max(sent, int(request.form.get("total", "0") or 0))
    bid = request.form.get("broadcast_id", "")
    if bid.isdigit():
        execute("UPDATE broadcasts SET sent_ok = ?, recipients = ? WHERE id = ? AND channel = 'manual'",
                (sent, total, int(bid)))
        return {"ok": True, "id": int(bid)}
    new_id = execute(
        "INSERT INTO broadcasts (message, audience, channel, recipients, sent_ok, created_at) "
        "VALUES (?, ?, 'manual', ?, ?, ?)",
        (message, audience, total, sent, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    return {"ok": True, "id": new_id}


@bp.route("/broadcast/send-api", methods=["POST"])
@admin_required
def broadcast_send_api():
    """Automatic sending through the WhatsApp Cloud API, in the background
    (hundreds of messages take longer than one web request may)."""
    import threading
    import db as db_module
    from utils import whatsapp_api
    if not whatsapp_api.is_configured():
        flash("שליחה אוטומטית עדיין לא מחוברת. אפשר לשלוח אחד-אחד מהווצאפ שלך.", "error")
        return redirect(url_for("admin.broadcast"))
    message, audience = _read_broadcast_form()
    if not message:
        flash("צריך לכתוב הודעה.", "error")
        return redirect(url_for("admin.broadcast"))
    targets = _filter_audience(_broadcast_customers(get_db()), audience)
    if not targets:
        flash("אין לקוחות בקבוצה שבחרת.", "error")
        return redirect(url_for("admin.broadcast"))
    bid = execute(
        "INSERT INTO broadcasts (message, audience, channel, recipients, created_at) VALUES (?, ?, 'api', ?, ?)",
        (message, audience, len(targets), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )

    def run():
        ok = failed = 0
        for c in targets:
            sent, _err = whatsapp_api.send_template(c["digits"], c["first_name"], message)
            ok += sent
            failed += not sent
        conn = db_module.connect()
        try:
            conn.execute("UPDATE broadcasts SET sent_ok = ?, failed = ? WHERE id = ?", (ok, failed, bid))
            conn.commit()
        finally:
            conn.close()

    threading.Thread(target=run, daemon=True).start()
    flash(f"ההודעה יוצאת עכשיו ל-{len(targets)} לקוחות. הסיכום יופיע בהיסטוריה למטה בעוד דקה-שתיים.", "success")
    return redirect(url_for("admin.broadcast"))


# =============================== SERVICES ===============================

@bp.route("/services")
@admin_required
def services_list():
    rows = get_db().execute("SELECT * FROM services ORDER BY sort_order, id").fetchall()
    return render_template("admin/services_list.html", services=rows)


@bp.route("/services/new", methods=["GET", "POST"])
@admin_required
def service_new():
    error = None
    form = {"name": "", "description": "", "price": "", "duration_minutes": "", "sort_order": "0"}
    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        try:
            price = float(form["price"])
            duration = int(form["duration_minutes"])
            if not form["name"].strip():
                raise ValueError("name")
            execute(
                "INSERT INTO services (name, description, price, duration_minutes, sort_order, active) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                (form["name"].strip(), form["description"].strip(), price, duration, int(form["sort_order"] or 0)),
            )
            flash("השירות נוסף בהצלחה", "success")
            return redirect(url_for("admin.services_list"))
        except (ValueError, TypeError):
            error = "נא למלא את כל השדות בצורה תקינה"
    return render_template("admin/service_form.html", service=None, error=error, form=form)


@bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@admin_required
def service_edit(service_id):
    db = get_db()
    service = db.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
    if not service:
        abort(404)
    error = None
    if request.method == "POST":
        try:
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            price = float(request.form.get("price"))
            duration = int(request.form.get("duration_minutes"))
            sort_order = int(request.form.get("sort_order") or 0)
            active = 1 if request.form.get("active") == "on" else 0
            if not name:
                raise ValueError("name")
            execute(
                "UPDATE services SET name=?, description=?, price=?, duration_minutes=?, sort_order=?, active=? WHERE id=?",
                (name, description, price, duration, sort_order, active, service_id),
            )
            flash("השירות עודכן", "success")
            return redirect(url_for("admin.services_list"))
        except (ValueError, TypeError):
            error = "נא למלא את כל השדות בצורה תקינה"
    return render_template("admin/service_form.html", service=service, error=error, form=None)


@bp.route("/services/<int:service_id>/delete", methods=["POST"])
@admin_required
def service_delete(service_id):
    in_use = get_db().execute("SELECT COUNT(*) c FROM appointments WHERE service_id = ?", (service_id,)).fetchone()["c"]
    if in_use:
        execute("UPDATE services SET active = 0 WHERE id = ?", (service_id,))
        flash("לשירות הזה יש כבר תורים משויכים, לכן הוא הושבת במקום להימחק", "info")
    else:
        execute("DELETE FROM services WHERE id = ?", (service_id,))
        flash("השירות נמחק", "success")
    return redirect(url_for("admin.services_list"))


@bp.route("/services/<int:service_id>/toggle", methods=["POST"])
@admin_required
def service_toggle(service_id):
    svc = get_db().execute("SELECT active FROM services WHERE id = ?", (service_id,)).fetchone()
    if svc:
        execute("UPDATE services SET active = ? WHERE id = ?", (0 if svc["active"] else 1, service_id))
    return redirect(url_for("admin.services_list"))


# =============================== WORKING HOURS / BREAKS / DAYS OFF / VACATIONS ===============================

@bp.route("/working-hours", methods=["GET", "POST"])
@admin_required
def working_hours():
    db = get_db()
    if request.method == "POST":
        for weekday in range(7):
            is_open = 1 if request.form.get(f"open_{weekday}") == "on" else 0
            open_time = request.form.get(f"open_time_{weekday}", "10:00")
            close_time = request.form.get(f"close_time_{weekday}", "20:00")
            db.execute(
                "UPDATE working_hours SET is_open=?, open_time=?, close_time=? WHERE weekday=?",
                (is_open, open_time, close_time, weekday),
            )
        db.commit()
        flash("שעות הפעילות עודכנו", "success")
        return redirect(url_for("admin.working_hours"))

    hours = {r["weekday"]: dict(r) for r in db.execute("SELECT * FROM working_hours ORDER BY weekday").fetchall()}
    breaks = db.execute("SELECT * FROM breaks ORDER BY weekday, start_time").fetchall()
    days_off = db.execute("SELECT * FROM days_off ORDER BY date").fetchall()
    vacations = db.execute("SELECT * FROM vacations ORDER BY start_date").fetchall()
    return render_template(
        "admin/working_hours.html", hours=[hours.get(i) for i in range(7)],
        breaks=breaks, days_off=days_off, vacations=vacations,
    )


@bp.route("/working-hours/breaks/new", methods=["POST"])
@admin_required
def break_new():
    execute(
        "INSERT INTO breaks (weekday, start_time, end_time, label) VALUES (?, ?, ?, ?)",
        (int(request.form.get("weekday")), request.form.get("start_time"), request.form.get("end_time"),
         request.form.get("label", "").strip() or "הפסקה"),
    )
    flash("הפסקה נוספה", "success")
    return redirect(url_for("admin.working_hours"))


@bp.route("/working-hours/breaks/<int:break_id>/delete", methods=["POST"])
@admin_required
def break_delete(break_id):
    execute("DELETE FROM breaks WHERE id = ?", (break_id,))
    return redirect(url_for("admin.working_hours"))


@bp.route("/working-hours/days-off/new", methods=["POST"])
@admin_required
def day_off_new():
    try:
        execute("INSERT INTO days_off (date, reason) VALUES (?, ?)",
                (request.form.get("date"), request.form.get("reason", "").strip()))
        flash("יום סגור נוסף", "success")
    except Exception:
        flash("התאריך הזה כבר מסומן כסגור", "error")
    return redirect(url_for("admin.working_hours"))


@bp.route("/working-hours/days-off/<int:day_off_id>/delete", methods=["POST"])
@admin_required
def day_off_delete(day_off_id):
    execute("DELETE FROM days_off WHERE id = ?", (day_off_id,))
    return redirect(url_for("admin.working_hours"))


@bp.route("/working-hours/vacations/new", methods=["POST"])
@admin_required
def vacation_new():
    execute(
        "INSERT INTO vacations (start_date, end_date, reason) VALUES (?, ?, ?)",
        (request.form.get("start_date"), request.form.get("end_date"), request.form.get("reason", "").strip()),
    )
    flash("חופשה נוספה", "success")
    return redirect(url_for("admin.working_hours"))


@bp.route("/working-hours/vacations/<int:vacation_id>/delete", methods=["POST"])
@admin_required
def vacation_delete(vacation_id):
    execute("DELETE FROM vacations WHERE id = ?", (vacation_id,))
    return redirect(url_for("admin.working_hours"))


# =============================== BLOCK TIME ===============================

@bp.route("/block-time", methods=["GET", "POST"])
@admin_required
def block_time():
    if request.method == "POST":
        execute(
            "INSERT INTO blocked_times (date, start_time, end_time, reason) VALUES (?, ?, ?, ?)",
            (request.form.get("date"), request.form.get("start_time"), request.form.get("end_time"),
             request.form.get("reason", "unavailable")),
        )
        flash("הזמן נחסם בהצלחה", "success")
        return redirect(url_for("admin.block_time"))

    upcoming = get_db().execute(
        "SELECT * FROM blocked_times WHERE date >= ? ORDER BY date, start_time",
        (datetime.now().strftime("%Y-%m-%d"),),
    ).fetchall()
    return render_template("admin/block_time.html", blocks=upcoming)


@bp.route("/block-time/<int:block_id>/delete", methods=["POST"])
@admin_required
def block_time_delete(block_id):
    execute("DELETE FROM blocked_times WHERE id = ?", (block_id,))
    flash("החסימה הוסרה", "success")
    return redirect(url_for("admin.block_time"))


# =============================== UPLOADS (shared helper) ===============================

ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "svg"}


def _save_upload(file_storage, prefix):
    if not file_storage or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMAGE_EXT:
        return None
    filename = secure_filename(f"{prefix}_{int(datetime.now().timestamp())}.{ext}")
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    file_storage.save(path)
    return f"{current_app.config['UPLOAD_URL_PREFIX']}/{filename}"


# =============================== GALLERY (homepage photos) ===============================

@bp.route("/gallery")
@admin_required
def gallery_list():
    images = get_db().execute("SELECT * FROM gallery_images ORDER BY sort_order, id").fetchall()
    return render_template("admin/gallery_list.html", images=images)


@bp.route("/gallery/new", methods=["POST"])
@admin_required
def gallery_new():
    path = _save_upload(request.files.get("image"), "gallery")
    if not path:
        flash("נא לבחור קובץ תמונה תקין (png / jpg / jpeg / webp)", "error")
        return redirect(url_for("admin.gallery_list"))
    max_order = get_db().execute("SELECT COALESCE(MAX(sort_order), -1) m FROM gallery_images").fetchone()["m"]
    execute(
        "INSERT INTO gallery_images (image_path, caption, sort_order, active) VALUES (?, ?, ?, 1)",
        (path, request.form.get("caption", "").strip(), max_order + 1),
    )
    flash("התמונה נוספה לגלריה", "success")
    return redirect(url_for("admin.gallery_list"))


@bp.route("/gallery/<int:image_id>/toggle", methods=["POST"])
@admin_required
def gallery_toggle(image_id):
    row = get_db().execute("SELECT active FROM gallery_images WHERE id = ?", (image_id,)).fetchone()
    if row:
        execute("UPDATE gallery_images SET active = ? WHERE id = ?", (0 if row["active"] else 1, image_id))
    return redirect(url_for("admin.gallery_list"))


@bp.route("/gallery/<int:image_id>/move/<direction>", methods=["POST"])
@admin_required
def gallery_move(image_id, direction):
    db = get_db()
    images = db.execute("SELECT id, sort_order FROM gallery_images ORDER BY sort_order, id").fetchall()
    ids = [r["id"] for r in images]
    if image_id in ids:
        idx = ids.index(image_id)
        swap_idx = idx - 1 if direction == "up" else idx + 1
        if 0 <= swap_idx < len(ids):
            a, b = images[idx], images[swap_idx]
            db.execute("UPDATE gallery_images SET sort_order = ? WHERE id = ?", (b["sort_order"], a["id"]))
            db.execute("UPDATE gallery_images SET sort_order = ? WHERE id = ?", (a["sort_order"], b["id"]))
            db.commit()
    return redirect(url_for("admin.gallery_list"))


@bp.route("/gallery/<int:image_id>/delete", methods=["POST"])
@admin_required
def gallery_delete(image_id):
    row = get_db().execute("SELECT image_path FROM gallery_images WHERE id = ?", (image_id,)).fetchone()
    execute("DELETE FROM gallery_images WHERE id = ?", (image_id,))
    if row and row["image_path"]:
        try:
            file_path = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.basename(row["image_path"]))
            if os.path.exists(file_path):
                os.remove(file_path)
        except OSError:
            pass
    flash("התמונה הוסרה מהגלריה", "success")
    return redirect(url_for("admin.gallery_list"))


# =============================== SETTINGS ===============================

@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    db = get_db()
    if request.method == "POST":
        fields = ["business_name", "tagline", "address", "phone", "instagram_url", "whatsapp_number"]
        values = {f: request.form.get(f, "").strip() for f in fields}
        buffer_minutes = int(request.form.get("booking_buffer_minutes") or 0)

        logo_path = _save_upload(request.files.get("logo"), "logo")
        hero_path = _save_upload(request.files.get("hero_image"), "hero")

        sql = (
            "UPDATE business_settings SET business_name=?, tagline=?, address=?, phone=?, instagram_url=?, "
            "whatsapp_number=?, booking_buffer_minutes=?, "
            "updated_at=datetime('now')"
        )
        params = [values["business_name"], values["tagline"], values["address"], values["phone"],
                  values["instagram_url"], values["whatsapp_number"], buffer_minutes]
        if logo_path:
            sql += ", logo_path=?"
            params.append(logo_path)
        if hero_path:
            sql += ", hero_image_path=?"
            params.append(hero_path)
        sql += " WHERE id = 1"
        db.execute(sql, params)
        db.commit()
        flash("ההגדרות עודכנו בהצלחה", "success")
        return redirect(url_for("admin.settings"))

    biz = db.execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    from utils.links import calendar_feed_token
    feed_url = url_for("admin_auth.calendar_feed", token=calendar_feed_token(current_app.config["SECRET_KEY"]),
                       _external=True)
    from urllib.parse import quote
    gcal_add_url = "https://calendar.google.com/calendar/r?cid=" + quote(feed_url.replace("https://", "webcal://").replace("http://", "webcal://"), safe="")
    from utils import calendar_mail
    return render_template("admin/settings.html", biz=biz, feed_url=feed_url, gcal_add_url=gcal_add_url,
                           mail_ok=calendar_mail.is_configured(), mail_to=calendar_mail.notify_address())


@bp.route("/settings/test-invite", methods=["POST"])
@admin_required
def settings_test_invite():
    from utils import calendar_mail
    biz = get_db().execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    try:
        calendar_mail.send_test_invite(biz["business_name"], biz["address"])
        flash(f"נשלח אירוע בדיקה ל-{calendar_mail.notify_address()}. בעוד כמה שניות הוא אמור להופיע ביומן Google.", "success")
    except Exception as e:
        flash(f"השליחה נכשלה: {e}", "error")
    return redirect(url_for("admin.settings") + "#gcal")


@bp.route("/settings/password", methods=["POST"])
@admin_required
def change_password():
    from utils.security import current_admin_id, verify_password, hash_password
    db = get_db()
    admin_id = current_admin_id()
    admin = db.execute("SELECT * FROM admin_users WHERE id = ?", (admin_id,)).fetchone()
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    if not verify_password(admin["password_hash"], current):
        flash("הסיסמה הנוכחית שגויה", "error")
    elif len(new) < 4:
        flash("הסיסמה החדשה חייבת להכיל לפחות 4 תווים", "error")
    else:
        execute("UPDATE admin_users SET password_hash = ? WHERE id = ?", (hash_password(new), admin_id))
        flash("הסיסמה עודכנה בהצלחה", "success")
    return redirect(url_for("admin.settings"))
