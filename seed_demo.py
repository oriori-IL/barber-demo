"""
Demo seed - fills the database with a fictional barbershop so the site can be
shown to prospective clients: business details, services, gallery, ~45 fake
customers and three months of appointments (past + upcoming), so the admin
dashboard, calendar and income report all look alive.

All names, phone numbers and addresses here are invented placeholders.

Usage:  python seed_demo.py          (wipes the demo DB and rebuilds it)
"""
import os
import random
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import connect, reset_db  # noqa: E402
import seed  # noqa: E402

random.seed(2026)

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
    customers = []
    for _ in range(46):
        name = f"{random.choice(FIRST)} {random.choice(LAST)}"
        customers.append(cur.execute("INSERT INTO customers (full_name, phone, is_guest) VALUES (?,?,?)",
                                     (name, fake_phone(used), random.choice([0, 1]))).lastrowid)

    hours = {r["weekday"]: (r["weekday"], r["is_open"], r["open_time"], r["close_time"])
             for r in cur.execute("SELECT weekday, is_open, open_time, close_time FROM working_hours").fetchall()}
    weights = [30, 26, 14, 8, 6, 2]  # how popular each service is
    now = datetime.now()
    today = now.date()
    for offset in range(-75, 15):
        day = today + timedelta(days=offset)
        wd = (day.weekday() + 1) % 7  # python Mon=0 -> app Sun=0
        h = hours.get(wd)
        if not h or not h[1]:
            continue
        open_m, close_m = t2m(h[2]), t2m(h[3])
        cursor_m = open_m
        fill = 0.82 if offset < 0 else max(0.25, 0.75 - offset * 0.06)
        while cursor_m < close_m:
            if wd != 5 and 14 * 60 <= cursor_m < 15 * 60:  # lunch break
                cursor_m = 15 * 60
                continue
            sid, sname, price, dur = random.choices(service_rows, weights=weights)[0]
            end_m = cursor_m + dur
            if end_m > close_m or (wd != 5 and cursor_m < 14 * 60 < end_m):
                cursor_m += 15
                continue
            if random.random() < fill:
                start_dt = datetime.combine(day, datetime.min.time()) + timedelta(minutes=cursor_m)
                if start_dt < now:
                    status = random.choices(["completed", "cancelled", "no_show"], weights=[90, 7, 3])[0]
                    paid = 1 if status == "completed" else 0
                else:
                    status, paid = "confirmed", 0
                cur.execute(
                    "INSERT INTO appointments (customer_id, service_id, date, start_time, end_time, price, "
                    "service_name, status, is_paid) VALUES (?,?,?,?,?,?,?,?,?)",
                    (random.choice(customers), sid, day.isoformat(), m2t(cursor_m), m2t(end_m), price, sname,
                     status, paid),
                )
                cursor_m = end_m + 10
            else:
                cursor_m += 30

    # a couple of people on the waitlist for the next few days
    for offset in (1, 2, 3):
        day = (today + timedelta(days=offset)).isoformat()
        cur.execute("INSERT OR IGNORE INTO waitlist (customer_id, service_id, date) VALUES (?,?,?)",
                    (random.choice(customers), service_rows[0][0], day))

    conn.commit()
    n = cur.execute("SELECT COUNT(*) AS n FROM appointments").fetchone()["n"]
    conn.close()
    print(f"[demo] demo ready: {len(customers)} customers, {n} appointments")


def needs_refresh():
    """True when the demo DB is empty or its sample bookings have run out
    (the newest one is less than 3 days ahead) - used by `--auto` on startup."""
    from db import init_db
    init_db()
    conn = connect()
    try:
        row = conn.execute("SELECT MAX(date) AS d FROM appointments").fetchone()
    finally:
        conn.close()
    newest = row["d"] if row else None
    return not newest or newest < (datetime.now().date() + timedelta(days=3)).isoformat()


if __name__ == "__main__":
    if "--auto" in sys.argv and not needs_refresh():
        print("[demo] data is fresh - keeping it")
    else:
        build()
