"""Waitlist: customers who want a specific day that has no suitable slot.

Nothing is sent automatically. When a slot opens up, the customer sees it
under "התורים שלי" and the admin sees it on the waitlist page, with a button
that opens a ready-made WhatsApp message.
"""
from datetime import datetime

from db import get_db, execute
from utils import availability as avail


class WaitlistError(Exception):
    pass


def join(customer_id, service_id, duration_minutes, date_str):
    now = datetime.now()
    try:
        valid = datetime.strptime(date_str, "%Y-%m-%d").strftime("%Y-%m-%d") == date_str
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise WaitlistError("תאריך לא תקין")
    if date_str < now.strftime("%Y-%m-%d") or not avail.is_date_within_booking_window(date_str, now.date()):
        raise WaitlistError("אי אפשר להצטרף לרשימת המתנה לתאריך הזה")
    status = avail.day_status(date_str)
    if not status["open"]:
        raise WaitlistError("היום הזה סגור להזמנות")
    if f"{date_str} {status['close_time']}" <= now.strftime("%Y-%m-%d %H:%M"):
        raise WaitlistError("המספרה כבר נסגרה להיום")
    if avail.available_slots(date_str, duration_minutes, now=now):
        raise WaitlistError("יש עדיין שעות פנויות בתאריך הזה, אפשר לקבוע תור")
    execute(
        "INSERT OR IGNORE INTO waitlist (customer_id, service_id, date) VALUES (?, ?, ?)",
        (customer_id, service_id, date_str),
    )


def remove_for_day(customer_id, date_str):
    """Once the customer has an appointment that day, they're no longer waiting."""
    execute("DELETE FROM waitlist WHERE customer_id = ? AND date = ?", (customer_id, date_str))


def upcoming(customer_id=None):
    """Waiting entries from today on, first come first served within each day.
    Each has `slots`: the start times that are free right now for its service."""
    sql = (
        "SELECT w.*, c.full_name AS customer_name, c.phone AS customer_phone, "
        "s.name AS service_name, s.duration_minutes FROM waitlist w "
        "JOIN customers c ON c.id = w.customer_id JOIN services s ON s.id = w.service_id "
        "WHERE w.date >= ? AND s.active = 1"
    )
    params = [datetime.now().strftime("%Y-%m-%d")]
    if customer_id is not None:
        sql += " AND w.customer_id = ?"
        params.append(customer_id)
    sql += " ORDER BY w.date, w.id"

    cache = {}
    entries = []
    for row in get_db().execute(sql, params).fetchall():
        key = (row["date"], row["duration_minutes"])
        if key not in cache:
            cache[key] = avail.available_slots(*key)
        entries.append({**dict(row), "slots": cache[key]})
    return entries
