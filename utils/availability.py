"""
Availability engine.

Given a date and a service (=duration), computes which start times are
actually bookable, taking into account (in this order):

  1. The barbershop's weekly working hours (closed weekday -> no slots)
  2. Specific "days off"
  3. Vacation date ranges
  4. Recurring weekly breaks (e.g. daily lunch break)
  5. Ad-hoc admin-blocked time periods ("Block Time" feature)
  6. Existing confirmed appointments (by their [start, end) interval)
  7. A minimum-notice "buffer" so customers can't book in the past / the
     next few minutes (configurable in Business Settings)

Slots are generated on a fixed grid (SLOT_STEP_MINUTES) so the UI always
shows tidy times like 10:00, 10:15, 10:30...

`create_appointment_atomic` re-runs the same overlap check *inside* a
database write transaction, which is what actually prevents two customers
from ever double-booking the same slot (the read-only availability check
above is just what makes the UI show correct options; the atomic check is
the real guarantee).
"""
from datetime import datetime, date as date_cls, timedelta
from db import get_db

SLOT_STEP_MINUTES = 15
WEEKDAY_NAMES_HE = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"]

# Customers can't book (or reschedule into) a date more than this many days
# from today - keeps the schedule from filling up too far in advance. This
# only applies to the customer-facing booking flow, not the admin's own
# manual appointment creation/edit, which is intentionally unrestricted.
MAX_BOOKING_DAYS_AHEAD = 14  # how far ahead customers can book (today + 14 days)


def is_date_within_booking_window(date_str, today=None):
    today = today or datetime.now().date()
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    return d <= today + timedelta(days=MAX_BOOKING_DAYS_AHEAD)


class SlotUnavailableError(Exception):
    pass


def time_to_minutes(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def minutes_to_time(m):
    m = int(m)
    return f"{m // 60:02d}:{m % 60:02d}"


def validate_customer_slot(date_str, start_time, duration_minutes, now=None):
    """Raises SlotUnavailableError unless a *customer* may take this slot.

    The booking screens only offer valid slots, but a request can also come
    from a page left open too long, or not from our screens at all. Overlaps
    are not checked here - the *_atomic functions do that inside their
    transaction. Admin actions deliberately skip this check."""
    now = now or datetime.now()
    try:
        start_dt = datetime.strptime(f"{date_str} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise SlotUnavailableError("תאריך או שעה לא תקינים")
    # strptime also accepts "2026-1-5" / "9:00". Dates and times are compared as
    # text in SQL, so an unpadded value would slip past the overlap check.
    if start_dt.strftime("%Y-%m-%d %H:%M") != f"{date_str} {start_time}":
        raise SlotUnavailableError("תאריך או שעה לא תקינים")

    if not is_date_within_booking_window(date_str, now.date()):
        raise SlotUnavailableError(f"אפשר לקבוע תור עד {MAX_BOOKING_DAYS_AHEAD} ימים קדימה בלבד")

    buffer_minutes = int(get_business_settings().get("booking_buffer_minutes", 10) or 0)
    if start_dt < now.replace(second=0, microsecond=0) + timedelta(minutes=buffer_minutes):
        raise SlotUnavailableError("השעה הזו כבר חלפה או קרובה מדי, בבקשה בחר/י שעה אחרת")

    status = day_status(date_str)
    if not status["open"]:
        raise SlotUnavailableError("היום הזה סגור להזמנות")
    start_m = time_to_minutes(start_time)
    if (start_m < time_to_minutes(status["open_time"])
            or start_m + duration_minutes > time_to_minutes(status["close_time"])
            or start_m % SLOT_STEP_MINUTES != 0):
        raise SlotUnavailableError("השעה הזו לא זמינה להזמנה, בבקשה בחר/י שעה אחרת")


def next_available_slot(duration_minutes, now=None):
    """The nearest slot a customer can book, or None if the whole window is full."""
    now = now or datetime.now()
    for offset in range(MAX_BOOKING_DAYS_AHEAD + 1):
        d = now.date() + timedelta(days=offset)
        date_str = d.strftime("%Y-%m-%d")
        slots = available_slots(date_str, duration_minutes, now=now)
        if slots:
            if offset == 0:
                day_label = "היום"
            elif offset == 1:
                day_label = "מחר"
            else:
                weekday = python_weekday_to_app_weekday(d.weekday())
                day_label = f"יום {WEEKDAY_NAMES_HE[weekday]} ({d.day}/{d.month})"
            return {"date": date_str, "time": slots[0], "day_label": day_label}
    return None


def python_weekday_to_app_weekday(py_weekday):
    """Python's date.weekday(): Monday=0..Sunday=6. Our schema: Sunday=0..Saturday=6."""
    return (py_weekday + 1) % 7


def get_business_settings():
    row = get_db().execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    return dict(row) if row else {}


def get_working_hours():
    rows = get_db().execute("SELECT * FROM working_hours ORDER BY weekday").fetchall()
    return {r["weekday"]: dict(r) for r in rows}


def get_breaks_for_weekday(weekday):
    rows = get_db().execute("SELECT * FROM breaks WHERE weekday = ?", (weekday,)).fetchall()
    return [dict(r) for r in rows]


def get_day_off(date_str):
    return get_db().execute("SELECT * FROM days_off WHERE date = ?", (date_str,)).fetchone()


def is_in_vacation(date_str):
    rows = get_db().execute("SELECT * FROM vacations").fetchall()
    for r in rows:
        if r["start_date"] <= date_str <= r["end_date"]:
            return dict(r)
    return None


def get_blocked_times(date_str):
    rows = get_db().execute(
        "SELECT * FROM blocked_times WHERE date = ? ORDER BY start_time", (date_str,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_busy_appointment_intervals(date_str, exclude_appointment_id=None):
    sql = (
        "SELECT id, start_time, end_time FROM appointments "
        "WHERE date = ? AND status = 'confirmed'"
    )
    params = [date_str]
    if exclude_appointment_id:
        sql += " AND id != ?"
        params.append(exclude_appointment_id)
    rows = get_db().execute(sql, params).fetchall()
    return [(r["start_time"], r["end_time"]) for r in rows]


def day_status(date_str):
    """Returns a dict describing why a day is open/closed, used by the UI."""
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    weekday = python_weekday_to_app_weekday(d.weekday())

    vac = is_in_vacation(date_str)
    if vac:
        return {"open": False, "reason": "vacation", "label": "חופשה"}

    off = get_day_off(date_str)
    if off:
        return {"open": False, "reason": "day_off", "label": off["reason"] or "יום סגור"}

    wh = get_working_hours().get(weekday)
    if not wh or not wh["is_open"]:
        return {"open": False, "reason": "closed", "label": f"סגור בימי {WEEKDAY_NAMES_HE[weekday]}"}

    return {
        "open": True,
        "reason": None,
        "open_time": wh["open_time"],
        "close_time": wh["close_time"],
    }


def available_slots(date_str, duration_minutes, now=None):
    """Returns a sorted list of bookable "HH:MM" start times for the given date+duration."""
    status = day_status(date_str)
    if not status["open"]:
        return []

    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    weekday = python_weekday_to_app_weekday(d.weekday())

    open_m = time_to_minutes(status["open_time"])
    close_m = time_to_minutes(status["close_time"])

    busy = []  # list of (start_minutes, end_minutes)
    for b in get_breaks_for_weekday(weekday):
        busy.append((time_to_minutes(b["start_time"]), time_to_minutes(b["end_time"])))
    for b in get_blocked_times(date_str):
        busy.append((time_to_minutes(b["start_time"]), time_to_minutes(b["end_time"])))
    for s, e in get_busy_appointment_intervals(date_str):
        busy.append((time_to_minutes(s), time_to_minutes(e)))

    settings = get_business_settings()
    buffer_minutes = int(settings.get("booking_buffer_minutes", 10) or 0)

    now = now or datetime.now()
    min_start_m = None
    if date_str == now.strftime("%Y-%m-%d"):
        min_start_m = now.hour * 60 + now.minute + buffer_minutes

    slots = []
    t = open_m
    # align to grid
    if t % SLOT_STEP_MINUTES != 0:
        t += SLOT_STEP_MINUTES - (t % SLOT_STEP_MINUTES)

    while t + duration_minutes <= close_m:
        if min_start_m is None or t >= min_start_m:
            slot_end = t + duration_minutes
            conflict = any(t < b_end and b_start < slot_end for b_start, b_end in busy)
            if not conflict:
                slots.append(minutes_to_time(t))
        t += SLOT_STEP_MINUTES

    return slots


def create_appointment_atomic(customer_id, service_id, date_str, start_time, price, service_name, duration_minutes):
    """
    Books the appointment inside an IMMEDIATE transaction, re-checking for
    overlaps right before inserting. SQLite serializes writers, so this is
    an airtight guarantee against two customers grabbing the same slot,
    even if both availability checks happened to pass at the same instant.
    """
    db = get_db()
    start_m = time_to_minutes(start_time)
    end_m = start_m + duration_minutes
    end_time = minutes_to_time(end_m)

    status = day_status(date_str)
    if not status["open"]:
        raise SlotUnavailableError("היום הזה סגור להזמנות")

    db.execute("BEGIN IMMEDIATE")
    try:
        rows = db.execute(
            "SELECT start_time, end_time FROM appointments WHERE date = ? AND status = 'confirmed'",
            (date_str,),
        ).fetchall()
        for r in rows:
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו כבר נתפסה, בבקשה בחר/י שעה אחרת")

        blocked = db.execute(
            "SELECT start_time, end_time FROM blocked_times WHERE date = ?", (date_str,)
        ).fetchall()
        for r in blocked:
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו חסומה")

        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        weekday = python_weekday_to_app_weekday(d.weekday())
        for b in db.execute("SELECT start_time, end_time FROM breaks WHERE weekday = ?", (weekday,)).fetchall():
            b_start, b_end = time_to_minutes(b["start_time"]), time_to_minutes(b["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו חופפת להפסקה")

        cur = db.execute(
            "INSERT INTO appointments (customer_id, service_id, date, start_time, end_time, price, service_name, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed')",
            (customer_id, service_id, date_str, start_time, end_time, price, service_name),
        )
        appointment_id = cur.lastrowid

        db.execute("COMMIT")
        _calendar_notify(appointment_id)
        return appointment_id
    except SlotUnavailableError:
        raise
    except Exception:
        db.execute("ROLLBACK")
        raise


def admin_update_appointment_atomic(appointment_id, service_id, service_name, price, date_str, start_time, duration_minutes):
    """Like reschedule, but also allows changing the service (admin edit form)."""
    db = get_db()
    start_m = time_to_minutes(start_time)
    end_m = start_m + duration_minutes
    end_time = minutes_to_time(end_m)

    db.execute("BEGIN IMMEDIATE")
    try:
        rows = db.execute(
            "SELECT id, start_time, end_time FROM appointments WHERE date = ? AND status = 'confirmed' AND id != ?",
            (date_str, appointment_id),
        ).fetchall()
        for r in rows:
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו כבר תפוסה על ידי תור אחר")

        for r in db.execute("SELECT start_time, end_time FROM blocked_times WHERE date = ?", (date_str,)).fetchall():
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו חסומה")

        db.execute(
            "UPDATE appointments SET service_id = ?, service_name = ?, price = ?, date = ?, start_time = ?, end_time = ?, "
            "updated_at = datetime('now') WHERE id = ?",
            (service_id, service_name, price, date_str, start_time, end_time, appointment_id),
        )
        db.execute("COMMIT")
        _calendar_notify(appointment_id)
    except SlotUnavailableError:
        raise
    except Exception:
        db.execute("ROLLBACK")
        raise


def reschedule_appointment_atomic(appointment_id, date_str, start_time, duration_minutes):
    db = get_db()
    start_m = time_to_minutes(start_time)
    end_m = start_m + duration_minutes
    end_time = minutes_to_time(end_m)

    status = day_status(date_str)
    if not status["open"]:
        raise SlotUnavailableError("היום הזה סגור להזמנות")
    if not is_date_within_booking_window(date_str):
        raise SlotUnavailableError(f"לא ניתן לקבוע תור ליותר מ-{MAX_BOOKING_DAYS_AHEAD} ימים קדימה")

    db.execute("BEGIN IMMEDIATE")
    try:
        rows = db.execute(
            "SELECT id, start_time, end_time FROM appointments WHERE date = ? AND status = 'confirmed' AND id != ?",
            (date_str, appointment_id),
        ).fetchall()
        for r in rows:
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו כבר נתפסה, בבקשה בחר/י שעה אחרת")

        for r in db.execute("SELECT start_time, end_time FROM blocked_times WHERE date = ?", (date_str,)).fetchall():
            b_start, b_end = time_to_minutes(r["start_time"]), time_to_minutes(r["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו חסומה")

        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        weekday = python_weekday_to_app_weekday(d.weekday())
        for b in db.execute("SELECT start_time, end_time FROM breaks WHERE weekday = ?", (weekday,)).fetchall():
            b_start, b_end = time_to_minutes(b["start_time"]), time_to_minutes(b["end_time"])
            if start_m < b_end and b_start < end_m:
                db.execute("ROLLBACK")
                raise SlotUnavailableError("השעה הזו חופפת להפסקה")

        db.execute(
            "UPDATE appointments SET date = ?, start_time = ?, end_time = ?, updated_at = datetime('now') WHERE id = ?",
            (date_str, start_time, end_time, appointment_id),
        )
        db.execute("COMMIT")
        _calendar_notify(appointment_id)
    except SlotUnavailableError:
        raise
    except Exception:
        db.execute("ROLLBACK")
        raise


def _calendar_notify(appointment_id):
    """Instant Google Calendar invitation to the owner (no-op unless Gmail is configured)."""
    from utils.calendar_mail import notify_appointment
    try:
        notify_appointment(appointment_id)
    except Exception:
        pass
