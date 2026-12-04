"""
Seeds the database with sane starter data so the app is usable immediately:
- one admin user
- default weekly working hours (Sun-Thu 10:00-20:00, Fri 09:00-14:00, Sat closed)
- a default recurring lunch break
- three example services (editable/deletable from the admin dashboard)
- a default business_settings row (placeholder branding, per the spec)

Safe to re-run: it only inserts rows that don't already exist.
"""
import sys
import sqlite3
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import init_db, DB_PATH  # noqa: E402
from utils.security import hash_password  # noqa: E402

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "barber2026"  # CHANGE THIS after first login (Settings > Admin Password)


def seed():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()

    if not cur.execute("SELECT 1 FROM admin_users WHERE username = ?", (ADMIN_USERNAME,)).fetchone():
        cur.execute(
            "INSERT INTO admin_users (username, password_hash, full_name) VALUES (?, ?, ?)",
            (ADMIN_USERNAME, hash_password(ADMIN_PASSWORD), "בעל המספרה"),
        )
        print(f"[seed] created admin user -> username: {ADMIN_USERNAME} / password: {ADMIN_PASSWORD}")

    if not cur.execute("SELECT 1 FROM working_hours LIMIT 1").fetchone():
        # weekday 0=Sunday .. 6=Saturday
        defaults = {
            0: (1, "10:00", "20:00"), 1: (1, "10:00", "20:00"), 2: (1, "10:00", "20:00"),
            3: (1, "10:00", "20:00"), 4: (1, "10:00", "20:00"),
            5: (1, "09:00", "14:00"),  # Friday
            6: (0, "10:00", "20:00"),  # Saturday - closed
        }
        for wd, (is_open, o, c) in defaults.items():
            cur.execute(
                "INSERT INTO working_hours (weekday, is_open, open_time, close_time) VALUES (?, ?, ?, ?)",
                (wd, is_open, o, c),
            )
        print("[seed] created default working hours (Sun-Thu 10-20, Fri 9-14, Sat closed)")

    if not cur.execute("SELECT 1 FROM breaks LIMIT 1").fetchone():
        for wd in range(0, 5):
            cur.execute(
                "INSERT INTO breaks (weekday, start_time, end_time, label) VALUES (?, ?, ?, ?)",
                (wd, "14:00", "15:00", "הפסקת צהריים"),
            )
        print("[seed] created default daily lunch break (14:00-15:00, Sun-Thu)")

    if not cur.execute("SELECT 1 FROM services LIMIT 1").fetchone():
        services = [
            ("תספורת", "תספורת מקצועית מותאמת אישית, כולל שטיפה וסטיילינג.", 70, 45, 1),
            ("תספורת + זקן", "תספורת מלאה בשילוב עיצוב זקן מדויק.", 90, 60, 2),
            ("עיצוב זקן", "עיצוב וגימור זקן מקצועי.", 40, 30, 3),
        ]
        for name, desc, price, duration, order in services:
            cur.execute(
                "INSERT INTO services (name, description, price, duration_minutes, sort_order, active) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                (name, desc, price, duration, order),
            )
        print("[seed] created 3 default services")

    if not cur.execute("SELECT 1 FROM business_settings WHERE id = 1").fetchone():
        cur.execute(
            "INSERT INTO business_settings (id, business_name, tagline, address, phone, instagram_url, "
            "whatsapp_number, about_text, years_experience, booking_buffer_minutes, cancellation_policy) "
            "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "המספרה של [שם הספר]",
                "התספורת הבאה שלך מתחילה כאן",
                "רחוב הדוגמה 1, תל אביב",
                "050-0000000",
                "https://instagram.com/yourbarbershop",
                "972500000000",
                "ברוכים הבאים! כאן ניתן לערוך טקסט קצר על הרקע המקצועי שלך, הניסיון והגישה האישית שלך ללקוחות. "
                "טקסט זה ניתן לעריכה מלאה מתוך פאנל הניהול, ללא צורך בגישה לקוד.",
                8,
                10,
                "ניתן לבטל או לשנות תור עד 3 שעות לפני מועד התור, ללא עלות. ביטול מאוחר יותר או אי-הגעה עשויים "
                "להיות כרוכים בחיוב בהתאם למדיניות המספרה.",
            ),
        )
        print("[seed] created default business settings (edit these in Admin > Settings)")

    conn.commit()
    conn.close()
    print("[seed] done.")


if __name__ == "__main__":
    seed()
