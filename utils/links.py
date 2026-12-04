"""WhatsApp deep links, .ics calendar files, and Google Calendar links.

None of these need an external API / network call - they're just URL or
plain-text-file generators the browser opens locally, which is why they
work fully even though this environment has no outbound package-registry
access.
"""
from urllib.parse import quote
from datetime import datetime, timedelta


def whatsapp_link(phone_number, message):
    """phone_number should be digits only, international format (e.g. 972501234567)."""
    digits = "".join(ch for ch in (phone_number or "") if ch.isdigit())
    return f"https://wa.me/{digits}?text={quote(message)}"


def to_international_il(phone):
    """Convert a local Israeli number (e.g. 0501234567) to wa.me digits (972501234567)."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("0"):
        digits = "972" + digits[1:]
    elif not digits.startswith("972"):
        digits = "972" + digits
    return digits


def customer_whatsapp_link(phone):
    """Open a WhatsApp chat with a customer based on their (local-format) phone number."""
    return f"https://wa.me/{to_international_il(phone)}"


def booking_whatsapp_message(customer_name, service_name, date_str, start_time):
    date_h = format_date_he(date_str)
    return (
        f"היי, קבעתי עכשיו תור :\n"
        f"שם: {customer_name}\n"
        f"שירות: {service_name}\n"
        f"תאריך: {date_h}\n"
        f"שעה: {start_time}"
    )


HE_MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]
HE_WEEKDAYS = ["יום ראשון", "יום שני", "יום שלישי", "יום רביעי", "יום חמישי", "יום שישי", "יום שבת"]


def format_date_he(date_str):
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    weekday = (d.weekday() + 1) % 7
    return f"{HE_WEEKDAYS[weekday]}, {d.day} ב{HE_MONTHS[d.month - 1]}"


def build_ics(*, uid, title, description, location, date_str, start_time, end_time):
    start_dt = datetime.strptime(f"{date_str} {start_time}", "%Y-%m-%d %H:%M")
    end_dt = datetime.strptime(f"{date_str} {end_time}", "%Y-%m-%d %H:%M")
    fmt = "%Y%m%dT%H%M%S"
    now = datetime.utcnow().strftime(fmt) + "Z"

    def esc(s):
        return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Barbershop Booking//HE",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}@barbershop-booking",
        f"DTSTAMP:{now}",
        f"DTSTART:{start_dt.strftime(fmt)}",
        f"DTEND:{end_dt.strftime(fmt)}",
        f"SUMMARY:{esc(title)}",
        f"DESCRIPTION:{esc(description)}",
        f"LOCATION:{esc(location)}",
        "BEGIN:VALARM",
        "TRIGGER:-PT2H",
        "ACTION:DISPLAY",
        "DESCRIPTION:תזכורת לתור",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines)


def google_calendar_link(*, title, description, location, date_str, start_time, end_time):
    start_dt = datetime.strptime(f"{date_str} {start_time}", "%Y-%m-%d %H:%M")
    end_dt = datetime.strptime(f"{date_str} {end_time}", "%Y-%m-%d %H:%M")
    fmt = "%Y%m%dT%H%M%S"
    dates = f"{start_dt.strftime(fmt)}/{end_dt.strftime(fmt)}"
    params = {
        "action": "TEMPLATE",
        "text": title,
        "dates": dates,
        "details": description,
        "location": location,
    }
    query = "&".join(f"{k}={quote(v)}" for k, v in params.items())
    return f"https://calendar.google.com/calendar/render?{query}"


def calendar_feed_token(secret_key):
    """Secret, stable token for the owner's calendar-subscription URL (derived from SECRET_KEY,
    so changing SECRET_KEY revokes the old link)."""
    import hashlib
    import hmac
    return hmac.new(secret_key.encode(), b"calendar-feed", hashlib.sha256).hexdigest()[:32]


def build_ics_feed(*, calendar_name, events):
    """A multi-event iCalendar feed that Google/Apple/Outlook calendars can subscribe to.
    events: dicts with uid, title, description, location, date_str, start_time, end_time, cancelled."""
    fmt = "%Y%m%dT%H%M%S"
    now = datetime.utcnow().strftime(fmt) + "Z"

    def esc(s):
        return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")

    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Barbershop Booking//HE", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", f"X-WR-CALNAME:{esc(calendar_name)}", "X-WR-TIMEZONE:Asia/Jerusalem",
        "REFRESH-INTERVAL;VALUE=DURATION:PT15M", "X-PUBLISHED-TTL:PT15M",
    ]
    for e in events:
        start_dt = datetime.strptime(f"{e['date_str']} {e['start_time']}", "%Y-%m-%d %H:%M")
        end_dt = datetime.strptime(f"{e['date_str']} {e['end_time']}", "%Y-%m-%d %H:%M")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e['uid']}@barbershop-booking",
            f"DTSTAMP:{now}",
            f"DTSTART;TZID=Asia/Jerusalem:{start_dt.strftime(fmt)}",
            f"DTEND;TZID=Asia/Jerusalem:{end_dt.strftime(fmt)}",
            f"SUMMARY:{esc(e['title'])}",
            f"DESCRIPTION:{esc(e['description'])}",
            f"LOCATION:{esc(e['location'])}",
            f"STATUS:{'CANCELLED' if e.get('cancelled') else 'CONFIRMED'}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
