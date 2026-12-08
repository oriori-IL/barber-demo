-- Barbershop booking system - relational schema (SQLite)
-- Designed to be easy to port to Postgres later (types kept simple/portable).

PRAGMA foreign_keys = ON;

-- ===================== ADMIN =====================
CREATE TABLE IF NOT EXISTS admin_users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===================== CUSTOMERS =====================
CREATE TABLE IF NOT EXISTS customers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    phone         TEXT NOT NULL UNIQUE,
    email         TEXT,
    password_hash TEXT,                 -- NULL => guest customer (no account)
    is_guest      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===================== SERVICES =====================
CREATE TABLE IF NOT EXISTS services (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    price            REAL NOT NULL,
    duration_minutes INTEGER NOT NULL,
    active           INTEGER NOT NULL DEFAULT 1,
    sort_order       INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===================== APPOINTMENTS =====================
CREATE TABLE IF NOT EXISTS appointments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id  INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    service_id   INTEGER NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    date         TEXT NOT NULL,             -- YYYY-MM-DD
    start_time   TEXT NOT NULL,             -- HH:MM (24h)
    end_time     TEXT NOT NULL,             -- HH:MM (24h)
    price        REAL NOT NULL,             -- snapshot of service price at booking time
    service_name TEXT NOT NULL,             -- snapshot of service name at booking time
    status       TEXT NOT NULL DEFAULT 'confirmed'
                 CHECK (status IN ('confirmed','completed','cancelled','no_show')),
    is_paid      INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0,1)), -- 1 = payment received
    notes        TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_appointments_date ON appointments(date);
CREATE INDEX IF NOT EXISTS idx_appointments_customer ON appointments(customer_id);
CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status);
CREATE INDEX IF NOT EXISTS idx_appointments_is_paid ON appointments(is_paid);

-- ===================== WAITLIST (customers waiting for a slot to open on a given day) =====================
CREATE TABLE IF NOT EXISTS waitlist (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    service_id  INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,              -- YYYY-MM-DD
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (customer_id, service_id, date)
);

CREATE INDEX IF NOT EXISTS idx_waitlist_date ON waitlist(date);

-- ===================== WORKING HOURS (one row per weekday 0=Sunday..6=Saturday) =====================
CREATE TABLE IF NOT EXISTS working_hours (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    weekday    INTEGER NOT NULL UNIQUE CHECK (weekday BETWEEN 0 AND 6),
    is_open    INTEGER NOT NULL DEFAULT 1,
    open_time  TEXT NOT NULL DEFAULT '10:00',
    close_time TEXT NOT NULL DEFAULT '20:00'
);

-- ===================== RECURRING WEEKLY BREAKS =====================
CREATE TABLE IF NOT EXISTS breaks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    weekday    INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time   TEXT NOT NULL,
    label      TEXT NOT NULL DEFAULT ''
);

-- ===================== SPECIFIC DAYS OFF =====================
CREATE TABLE IF NOT EXISTS days_off (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    date   TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL DEFAULT ''
);

-- ===================== VACATION RANGES =====================
CREATE TABLE IF NOT EXISTS vacations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    reason     TEXT NOT NULL DEFAULT ''
);

-- ===================== AD-HOC BLOCKED TIME (admin "block time" feature) =====================
CREATE TABLE IF NOT EXISTS blocked_times (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time   TEXT NOT NULL,
    reason     TEXT NOT NULL DEFAULT 'unavailable', -- lunch/personal/break/unavailable
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_blocked_times_date ON blocked_times(date);

-- ===================== BUSINESS SETTINGS (single row) =====================
CREATE TABLE IF NOT EXISTS business_settings (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),
    business_name           TEXT NOT NULL DEFAULT 'שם המספרה',
    tagline                 TEXT NOT NULL DEFAULT 'התספורת הבאה שלך מתחילה כאן',
    logo_path               TEXT,
    profile_photo_path      TEXT,
    hero_image_path         TEXT,
    address                 TEXT NOT NULL DEFAULT 'הכתובת שלך כאן, העיר',
    phone                   TEXT NOT NULL DEFAULT '050-0000000',
    instagram_url           TEXT NOT NULL DEFAULT '',
    whatsapp_number         TEXT NOT NULL DEFAULT '972500000000',
    about_text              TEXT NOT NULL DEFAULT 'ספר טקסט קצר על עצמך, הניסיון שלך והגישה האישית שלך ללקוחות. אפשר לערוך את הטקסט הזה בכל עת מתוך פאנל הניהול.',
    years_experience        INTEGER NOT NULL DEFAULT 8,
    booking_buffer_minutes  INTEGER NOT NULL DEFAULT 10,
    cancellation_policy     TEXT NOT NULL DEFAULT 'ניתן לבטל או לשנות תור עד 3 שעות לפני מועד התור.',
    updated_at              TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===================== HOMEPAGE GALLERY (haircut photos shown on the home page) =====================
CREATE TABLE IF NOT EXISTS gallery_images (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path   TEXT NOT NULL,
    caption      TEXT NOT NULL DEFAULT '',
    sort_order   INTEGER NOT NULL DEFAULT 0,
    active       INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_gallery_active_order ON gallery_images(active, sort_order);

-- ===================== BROADCASTS (one message sent to many customers at once) =====================
CREATE TABLE IF NOT EXISTS broadcasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    message     TEXT NOT NULL,
    audience    TEXT NOT NULL DEFAULT 'all',      -- all / recent / upcoming
    channel     TEXT NOT NULL DEFAULT 'manual',   -- manual (wa.me one by one) / api (WhatsApp Cloud API)
    recipients  INTEGER NOT NULL DEFAULT 0,
    sent_ok     INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
