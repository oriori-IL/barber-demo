"""
Database access layer - SQLite locally, Postgres (e.g. Supabase) in production.

    * No DATABASE_URL  -> SQLite file in instance/ (or DATA_DIR), exactly as before.
    * DATABASE_URL=postgresql://...  -> Postgres. Use Supabase's "Session pooler"
      connection string (port 5432) so it works from IPv4-only hosts like Render.

The rest of the app keeps writing SQLite-flavoured SQL (`?` placeholders,
datetime('now'), BEGIN IMMEDIATE, INSERT OR IGNORE, cursor.lastrowid). The small
`_PgConnection` adapter below translates those on the fly, so blueprints and
templates don't care which engine is underneath.
"""
import os
import re
import sqlite3

from flask import g
from config import DATA_DIR

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DATA_DIR, "barbershop.db") if DATA_DIR else os.path.join(BASE_DIR, "instance", "barbershop.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
IS_POSTGRES = DATABASE_URL.startswith("postgresql://")


# ---------------------------------------------------------------------------
# Postgres adapter
# ---------------------------------------------------------------------------

_NOW_PG = "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')"


def _translate(sql):
    s = sql.strip()
    s = s.replace("datetime('now')", _NOW_PG)
    s = s.replace("%", "%%")          # literal % must be escaped for psycopg...
    s = s.replace("?", "%s")          # ...before placeholders are converted
    if re.match(r"(?is)^INSERT\s+OR\s+IGNORE\s+", s):
        s = re.sub(r"(?is)^INSERT\s+OR\s+IGNORE\s+", "INSERT ", s) + " ON CONFLICT DO NOTHING"
    return s


class _PgCursor:
    def __init__(self, rows=None, lastrowid=None):
        self._rows = rows or []
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class _PgConnection:
    """Looks enough like sqlite3.Connection for this app."""

    def __init__(self, url):
        import psycopg
        from psycopg.rows import dict_row
        self._conn = psycopg.connect(url, autocommit=True, row_factory=dict_row, prepare_threshold=None)

    def execute(self, sql, params=()):
        head = sql.strip().upper()
        if head.startswith("PRAGMA"):
            return _PgCursor()
        if head == "BEGIN IMMEDIATE":
            # SQLite's write lock -> serialize appointment writers in Postgres too
            self._conn.execute("BEGIN")
            self._conn.execute("LOCK TABLE appointments IN SHARE ROW EXCLUSIVE MODE")
            return _PgCursor()
        q = _translate(sql)
        is_insert = head.startswith("INSERT")
        if is_insert and "RETURNING" not in q.upper():
            q += " RETURNING id"
        cur = self._conn.execute(q, tuple(params))
        rows = cur.fetchall() if cur.description else []
        lastrowid = rows[0]["id"] if (is_insert and rows) else None
        return _PgCursor(rows, lastrowid)

    def commit(self):
        pass  # autocommit; explicit BEGIN/COMMIT blocks are passed through

    def close(self):
        self._conn.close()


def _pg_schema():
    s = open(SCHEMA_PATH, encoding="utf-8").read()
    s = re.sub(r"(?m)^\s*PRAGMA.*$", "", s)
    s = s.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    s = s.replace("datetime('now')", _NOW_PG)
    s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)
    return s


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------

def connect():
    """A new standalone connection (scripts / startup). Caller closes it."""
    if IS_POSTGRES:
        return _PgConnection(DATABASE_URL)
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    """Request-scoped connection (rows behave like dicts)."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    if IS_POSTGRES:
        conn = connect()
        conn._conn.execute(_pg_schema())
        conn.close()
        return
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(open(SCHEMA_PATH, encoding="utf-8").read())
    conn.commit()
    conn.close()


def reset_db():
    """Wipe every table (used by seed_demo.py)."""
    if IS_POSTGRES:
        init_db()
        conn = connect()
        conn._conn.execute(
            "TRUNCATE waitlist, appointments, customers, services, working_hours, breaks, days_off, vacations, "
            "blocked_times, gallery_images, business_settings, admin_users, broadcasts RESTART IDENTITY CASCADE")
        conn.close()
    else:
        if os.path.exists(DB_PATH):
            os.remove(DB_PATH)
        init_db()


def _migrate_add_is_paid_column(conn):
    """schema.sql's CREATE TABLE IF NOT EXISTS never touches a table that
    already exists, so a brand new column (is_paid) needs an explicit one-time
    ALTER TABLE on SQLite databases created before this change."""
    cols = [row[1] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()]
    if "is_paid" in cols:
        return
    conn.execute("ALTER TABLE appointments ADD COLUMN is_paid INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0,1))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_appointments_is_paid ON appointments(is_paid)")
    conn.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        if IS_POSTGRES:
            init_db()  # CREATE ... IF NOT EXISTS - safe on every start
        elif not os.path.exists(DB_PATH):
            init_db()
        else:
            conn = sqlite3.connect(DB_PATH)
            _migrate_add_is_paid_column(conn)
            conn.executescript(open(SCHEMA_PATH, encoding="utf-8").read())
            conn.commit()
            conn.close()


# ---------------------------------------------------------------------------
# Small query helpers
# ---------------------------------------------------------------------------

def query_all(sql, params=()):
    return get_db().execute(sql, params).fetchall()


def query_one(sql, params=()):
    return get_db().execute(sql, params).fetchone()


def execute(sql, params=()):
    db = get_db()
    cur = db.execute(sql, params)
    db.commit()
    return cur.lastrowid


def execute_no_commit(sql, params=()):
    """For use inside a manual transaction (see booking.create_appointment)."""
    return get_db().execute(sql, params)
