"""
Instant Google Calendar sync by e-mail invitation.

Every new / changed / cancelled appointment is e-mailed to the owner as a
calendar invitation (iCalendar METHOD:REQUEST / CANCEL). Gmail adds invitations
from the account itself straight into Google Calendar within seconds - no
Google Cloud project or API keys needed.

Setup (environment variables on the server):
    GMAIL_ADDRESS        the barber's Gmail, e.g. barber@gmail.com
    GMAIL_APP_PASSWORD   a Gmail "App password" (Google account > Security >
                         2-Step Verification > App passwords) - NOT the normal password
    CALENDAR_NOTIFY_EMAIL  optional: send invitations to a different address
                           (defaults to GMAIL_ADDRESS)
    SMTP_HOST / SMTP_PORT  optional, default smtp.gmail.com / 587

If GMAIL_ADDRESS or GMAIL_APP_PASSWORD is missing, everything here is a no-op.
"""
import logging
import os
import smtplib
import threading
import time
from datetime import datetime
from email.message import EmailMessage

log = logging.getLogger(__name__)


def _cfg():
    user = os.environ.get("GMAIL_ADDRESS", "").strip()
    pwd = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not user or not pwd:
        return None
    return {
        "user": user, "password": pwd,
        "to": os.environ.get("CALENDAR_NOTIFY_EMAIL", "").strip() or user,
        "host": os.environ.get("SMTP_HOST", "smtp.gmail.com"),
        "port": int(os.environ.get("SMTP_PORT", "587")),
    }


def is_configured():
    return _cfg() is not None


def notify_address():
    c = _cfg()
    return c["to"] if c else ""


def _esc(s):
    return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def _ics(cfg, *, uid, method, title, description, location, date_str, start_time, end_time, biz_name):
    fmt = "%Y%m%dT%H%M%S"
    start = datetime.strptime(f"{date_str} {start_time}", "%Y-%m-%d %H:%M").strftime(fmt)
    end = datetime.strptime(f"{date_str} {end_time}", "%Y-%m-%d %H:%M").strftime(fmt)
    stamp = datetime.utcnow().strftime(fmt) + "Z"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Barbershop Booking//HE", "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{uid}@barbershop-booking",
        f"SEQUENCE:{int(time.time())}",  # always increasing, so updates replace the old copy
        f"DTSTAMP:{stamp}",
        f"DTSTART;TZID=Asia/Jerusalem:{start}",
        f"DTEND;TZID=Asia/Jerusalem:{end}",
        f"SUMMARY:{_esc(title)}",
        f"DESCRIPTION:{_esc(description)}",
        f"LOCATION:{_esc(location)}",
        f"ORGANIZER;CN={_esc(biz_name)}:mailto:{cfg['user']}",
        f"ATTENDEE;CN={_esc(biz_name)};ROLE=REQ-PARTICIPANT;PARTSTAT=ACCEPTED;RSVP=FALSE:mailto:{cfg['to']}",
        f"STATUS:{'CANCELLED' if method == 'CANCEL' else 'CONFIRMED'}",
        "TRANSP:OPAQUE",
    ]
    if method == "REQUEST":
        lines += ["BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "DESCRIPTION:תור מתחיל בעוד 15 דקות", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def _send(cfg, subject, body, ics, method):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["user"]
    msg["To"] = cfg["to"]
    msg.set_content(body)
    msg.add_alternative(ics, subtype="calendar", params={"method": method, "charset": "utf-8"})
    msg.add_attachment(ics.encode("utf-8"), maintype="application", subtype="ics", filename="invite.ics")
    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as s:
        s.starttls()
        s.login(cfg["user"], cfg["password"])
        s.send_message(msg)


def _send_async(*args):
    def run():
        try:
            _send(*args)
        except Exception:  # never break a booking because e-mail failed
            log.exception("calendar invitation e-mail failed")
    threading.Thread(target=run, daemon=True).start()


def notify_appointment(appointment_id, cancelled=False):
    """Call after an appointment is created, moved, edited, cancelled or restored."""
    cfg = _cfg()
    if not cfg:
        return
    from db import get_db
    db = get_db()
    a = db.execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.id = ?", (appointment_id,)).fetchone()
    if not a:
        return
    biz = db.execute("SELECT business_name, address FROM business_settings WHERE id = 1").fetchone()
    cancelled = cancelled or a["status"] in ("cancelled", "no_show")
    method = "CANCEL" if cancelled else "REQUEST"
    title = f"✂️ {a['customer_name']} · {a['service_name']}"
    desc = (f"לקוח: {a['customer_name']}\nטלפון: {a['customer_phone']}\nשירות: {a['service_name']}\n"
            f"מחיר: ₪{int(a['price'])}" + (f"\nהערות: {a['notes']}" if a["notes"] else ""))
    ics = _ics(cfg, uid=f"appt-{a['id']}", method=method, title=title, description=desc,
               location=biz["address"], date_str=a["date"], start_time=a["start_time"],
               end_time=a["end_time"], biz_name=biz["business_name"])
    prefix = "❌ בוטל: " if cancelled else "📅 תור: "
    subject = f"{prefix}{a['customer_name']} · {a['date']} {a['start_time']}"
    _send_async(cfg, subject, desc, ics, method)


def send_test_invite(biz_name, address):
    """Synchronous, so the settings page can show success or the exact error."""
    cfg = _cfg()
    if not cfg:
        raise RuntimeError("חסרים GMAIL_ADDRESS / GMAIL_APP_PASSWORD בהגדרות השרת")
    now = datetime.now()
    start_m = now.hour * 60 + now.minute + 60
    start_m -= start_m % 15
    start_m = min(start_m, 22 * 60)
    st, en = f"{start_m // 60:02d}:{start_m % 60:02d}", f"{(start_m + 30) // 60:02d}:{(start_m + 30) % 60:02d}"
    ics = _ics(cfg, uid=f"test-{int(time.time())}", method="REQUEST", title="✂️ בדיקת סנכרון יומן",
               description="אם האירוע הזה מופיע ביומן Google - הסנכרון עובד. אפשר למחוק אותו.",
               location=address, date_str=now.strftime("%Y-%m-%d"), start_time=st, end_time=en, biz_name=biz_name)
    _send(cfg, "📅 בדיקת סנכרון יומן", "אירוע בדיקה מהאתר.", ics, "REQUEST")
