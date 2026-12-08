"""
Demo seed - fills the database with a fictional barbershop so the site can be
shown to prospective clients: business details, services, gallery, ~220 fake
customers and a year of appointments (past + two weeks ahead), so the admin
dashboard, calendar and income report all look alive.

All names, phone numbers and addresses here are invented placeholders.

Usage:  python seed_demo.py          (wipes the demo DB and rebuilds it)
"""
import os
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import connect, reset_db  # noqa: E402
import seed  # noqa: E402

random.seed(2026)

HISTORY_DAYS = 365   # a year of past bookings, so the statistics page has something to say
REGULARS = 160       # customers who come back on their own rhythm
ONE_TIMERS = 60      # came once or twice

UNSPLASH = "https://images.unsplash.com/{}?auto=format&fit=crop&w=900&q=70"

BUSINESS = {
    "business_name": "מספרה לדוגמא",
    "tagline": "מספרת גברים · פיידים, זקנים ויחס אישי",
    "address": "רחוב הדוגמה 18, תל אביב",
    "phone": "054-6629318",
    "instagram_url": "https://instagram.com/",
    "whatsapp_number": "972546629318",
    "about_text": (
        "מספרה לדוגמא נולדה מתוך אהבה לפרטים הקטנים. אחרי יותר מעשור מאחורי הכיסא, בנינו מקום שבו כל לקוח "
        "מקבל זמן, הקשבה ותספורת שמותאמת בדיוק לו: למבנה הפנים, לסגנון ולשגרה. בלי לחץ, בלי המתנה, "
        "עם קפה טוב ומוזיקה טובה."
    ),
    "years_experience": 12,
    "hero_image_path": UNSPLASH.format("photo-1503951914875-452162b0f3f1"),
    "profile_photo_path": UNSPLASH.format("photo-1585747860715-2ba37e788b70"),
}

SERVICES = [
    ("תספורת גבר", "תספורת מדויקת מותאמת למבנה הפנים, כולל שטיפה, עיסוי קרקפת וסטיילינג.", 80, 40),
    ("פייד + זקן", "הקומבו הכי מבוקש: פייד חלק כמו משי ועיצוב זקן עם קו חד.", 110, 60),
    ("עיצוב זקן", "קיצוץ, עיצוב קווים ומגבת חמה בסיום.", 50, 25),
    ("תספורת ילד (עד גיל 12)", "תספורת סבלנית וכיפית לילדים, עם הרבה סבלנות.", 60, 30),
    ("גילוח מסורתי בתער", "גילוח קלאסי עם מגבות חמות, קצף חם ושמן לאחר גילוח.", 70, 35),
    ("חבילת חתן VIP", "תספורת, זקן, טיפול פנים ופינוק מלא לפני היום הגדול.", 350, 90),
]

GALLERY = [
    ("photo-1622286342621-4bd786c2447c", "פייד נמוך + טקסטורה"),
    ("photo-1647140655214-e4a2d914971f", "עבודה במספריים"),
    ("photo-1599351431202-1e0f0137899a", "סקין פייד"),
    ("photo-1605497788044-5a32c7078486", "סטיילינג בסיום"),
    ("photo-1621605815971-fbc98d665033", "הכלים שלנו"),
    ("photo-1599011176306-4a96f1516d4d", "עיצוב זקן"),
    ("photo-1657105052497-f996284ffff8", "דילול ושכבות"),
    ("photo-1621645582931-d1d3e6564943", "העמדה"),
]

FIRST = ["איתי", "נועם", "יונתן", "עומר", "אורי", "דניאל", "אלון", "רון", "עידו", "גיא", "תומר", "אריאל",
         "שחר", "יובל", "עמית", "נדב", "בן", "ליאור", "מתן", "אביב", "יואב", "אסף", "רועי", "אדם", "טל"]
LAST = ["כהן", "לוי", "מזרחי", "פרץ", "ביטון", "אברהם", "פרידמן", "דהן", "אזולאי", "שושן", "גבאי", "חדד",
        "אוחיון", "יוסף", "רוזן", "קפלן", "עמר", "בן דוד", "סויסה", "וקנין"]


def fake_phone(used):
    while True:
        p = "05" + random.choice("02348") + "".join(random.choice("0123456789") for _ in range(7))
        if p not in used:
            used.add(p)
            return p


def t2m(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m


def m2t(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def build():
    reset_db()
    seed.seed()  # admin user, hours, breaks, base settings row, 3 starter services

    conn = connect()
    cur = conn

    sets = ", ".join(f"{k} = ?" for k in BUSINESS)
    cur.execute(f"UPDATE business_settings SET {sets} WHERE id = 1", tuple(BUSINESS.values()))
    cur.execute("UPDATE admin_users SET full_name = ? WHERE username = 'admin'", ("אורי נחום",))

    cur.execute("DELETE FROM services")
    service_rows = []
    for i, (name, desc, price, dur) in enumerate(SERVICES, start=1):
        new_id = cur.execute(
            "INSERT INTO services (name, description, price, duration_minutes, sort_order, active) VALUES (?,?,?,?,?,1)",
            (name, desc, price, dur, i),
        ).lastrowid
        service_rows.append((new_id, name, price, dur))

    for i, (pid, cap) in enumerate(GALLERY, start=1):
        cur.execute("INSERT INTO gallery_images (image_path, caption, sort_order, active) VALUES (?,?,?,1)",
                    (UNSPLASH.format(pid), cap, i))

    used = set()
    hours = {r["weekday"]: (r["is_open"], t2m(r["open_time"]), t2m(r["close_time"]))
             for r in cur.execute("SELECT weekday, is_open, open_time, close_time FROM working_hours").fetchall()}
    breaks = {}
    for r in cur.execute("SELECT weekday, start_time, end_time FROM breaks").fetchall():
        breaks.setdefault(r["weekday"], []).append((t2m(r["start_time"]), t2m(r["end_time"])))

    now = datetime.now()
    today = now.date()
    first_day = today - timedelta(days=HISTORY_DAYS)
    last_day = today + timedelta(days=14)
    booked = {}  # date -> [(start_m, end_m)]

    def open_hours(day):
        h = hours.get((day.weekday() + 1) % 7)  # python Mon=0 -> app Sun=0
        return (h[1], h[2]) if h and h[0] else None

    def free_start(day, dur, band, strict=False):
        """A free start time on the 15-minute grid, preferring the customer's usual part of the day."""
        oh = open_hours(day)
        if not oh:
            return None
        wd = (day.weekday() + 1) % 7
        taken = booked.get(day, []) + breaks.get(wd, [])
        options = []
        for m in range(oh[0], oh[1] - dur + 1, 15):
            if any(m < e + 10 and s < m + dur + 10 for s, e in taken):
                continue
            hour = m // 60
            w = 4 if hour >= 17 else 2 if hour >= 13 else 1        # evenings are busiest
            if band == "evening" and hour >= 17 or band == "noon" and 12 <= hour < 17 or band == "morning" and hour < 12:
                w *= 4
            elif strict and band:
                continue
            options.append((m, w))
        if not options:
            return None
        return random.choices([m for m, _ in options], weights=[w for _, w in options])[0]

    def booked_at(day, start_m):
        """When the booking was made: mostly 1-3 days ahead, often in the evening (local time, as UTC text)."""
        lead = random.choices([0, 1, 2, 3, 5, 7, 10, 13], weights=[12, 26, 20, 14, 11, 7, 6, 4])[0]
        hour = random.choices(range(24), weights=[2, 1, 0, 0, 0, 0, 1, 3, 6, 7, 6, 6, 8, 7, 5, 5, 6, 7, 8, 9, 12, 13, 10, 5])[0]
        if lead == 0 and hour * 60 >= start_m - 30:
            hour = max(7, start_m // 60 - 2)
        made = datetime.combine(day - timedelta(days=lead), datetime.min.time()) + timedelta(
            hours=hour, minutes=random.randrange(60))
        made = min(made, now - timedelta(minutes=random.randint(5, 600)))
        return made.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    customers = []
    for i in range(REGULARS + ONE_TIMERS):
        name = f"{random.choice(FIRST)} {random.choice(LAST)}"
        cid = cur.execute("INSERT INTO customers (full_name, phone, is_guest) VALUES (?,?,?)",
                          (name, fake_phone(used), random.choice([0, 1]))).lastrowid
        customers.append(cid)
        regular = i < REGULARS
        # Each regular has their own rhythm (every 2-6 weeks), favourite service and time of day.
        every = round(random.triangular(12, 45, 21)) if regular else 999
        service = random.choices(service_rows, weights=[30, 26, 14, 8, 6, 2])[0]
        band = random.choices(["evening", "noon", "morning", None], weights=[45, 25, 15, 15])[0]
        if regular and random.random() < 0.7:
            day = first_day + timedelta(days=random.randrange(every))      # already a customer a year ago
        else:
            day = first_day + timedelta(days=random.randrange(HISTORY_DAYS))  # joined during the year
        stop = last_day
        if regular and random.random() < 0.12:
            stop = today - timedelta(days=random.randint(70, 200))          # stopped coming
        visits = 0
        while day <= stop and (regular or visits < random.choice([1, 1, 2])):
            start_m = None
            for shift in range(5):            # usual time taken / closed -> try the next days, then any time
                if day + timedelta(days=shift) > last_day:
                    break
                start_m = free_start(day + timedelta(days=shift), service[3], band, strict=shift < 3)
                if start_m is not None:
                    day += timedelta(days=shift)
                    break
            if start_m is None:
                day += timedelta(days=5)
                continue
            sid, sname, price, dur = service if random.random() < 0.85 else random.choice(service_rows)
            start_dt = datetime.combine(day, datetime.min.time()) + timedelta(minutes=start_m)
            if start_dt < now:
                status = random.choices(["completed", "cancelled", "no_show"], weights=[88, 8, 4])[0]
            else:
                status = "confirmed"
            if status != "cancelled":
                booked.setdefault(day, []).append((start_m, start_m + dur))
            rows.append((cid, sid, day.isoformat(), m2t(start_m), m2t(start_m + dur), price, sname, status,
                         1 if status == "completed" else 0, booked_at(day, start_m)))
            visits += 1
            if start_dt >= now:
                break                                                      # one upcoming booking is enough
            day += timedelta(days=max(7, every + random.randint(-4, 6)))

    # Multi-row inserts: a year of bookings is a few thousand rows, one round trip each is slow on Postgres.
    for k in range(0, len(rows), 200):
        chunk = rows[k:k + 200]
        cur.execute(
            "INSERT INTO appointments (customer_id, service_id, date, start_time, end_time, price, service_name, "
            "status, is_paid, created_at) VALUES " + ", ".join(["(?,?,?,?,?,?,?,?,?,?)"] * len(chunk)),
            tuple(v for row in chunk for v in row),
        )

    # People on the waitlist: a few for the next days, and past requests that never got a slot.
    wait_days = [today + timedelta(days=o) for o in (1, 2, 3)]
    wait_days += [today - timedelta(days=random.randint(3, HISTORY_DAYS)) for _ in range(14)]
    for day in wait_days:
        if open_hours(day):
            cur.execute("INSERT OR IGNORE INTO waitlist (customer_id, service_id, date) VALUES (?,?,?)",
                        (random.choice(customers), random.choice(service_rows[:3])[0], day.isoformat()))

    conn.commit()
    n = cur.execute("SELECT COUNT(*) AS n FROM appointments").fetchone()["n"]
    conn.close()
    print(f"[demo] demo ready: {len(customers)} customers, {n} appointments")


def needs_refresh():
    """True when the demo DB is empty, its sample bookings have run out (the
    newest one is less than 3 days ahead), or it was seeded before the year of
    history existed (oldest booking under ~10 months ago) - used by `--auto`."""
    from db import init_db
    init_db()
    conn = connect()
    try:
        row = conn.execute("SELECT MIN(date) AS o, MAX(date) AS d FROM appointments").fetchone()
    finally:
        conn.close()
    newest = row["d"] if row else None
    today = datetime.now().date()
    if not newest or newest < (today + timedelta(days=3)).isoformat():
        return True
    return row["o"] > (today - timedelta(days=300)).isoformat()


if __name__ == "__main__":
    if "--auto" in sys.argv and not needs_refresh():
        print("[demo] data is fresh - keeping it")
    else:
        build()
