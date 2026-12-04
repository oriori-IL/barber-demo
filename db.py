"""
Database access layer.

We use Python's built-in `sqlite3` directly (no external ORM, since this
environment has no package-installation network access). Everything is
wrapped behind small, well-named helper functions so swapping the storage
engine later (e.g. moving to Postgres via SQLAlchemy) only means rewriting
this one file - nothing above it (blueprints, templates) needs to change.
"""
import sqlite3
import os
from flask import g, current_app
from config import DATA_DIR

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# See config.py: DATA_DIR is only set on a hosting platform with a persistent
# disk. Locally it stays empty and the database lives in instance/ as before.
DB_PATH = os.path.join(DATA_DIR, "barbershop.db") if DATA_DIR else os.path.join(BASE_DIR, "instance", "barbershop.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def get_db():
    """Return a request-scoped sqlite3 connection (rows behave like dicts)."""
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(open(SCHEMA_PATH, encoding="utf-8").read())
    conn.commit()
    conn.close()


def _migrate_add_is_paid_column(conn):
    """schema.sql's CREATE TABLE IF NOT EXISTS never touches a table that
    already exists, so a brand new column (is_paid, for tracking which
    appointments have already been paid for) needs an explicit one-time
    ALTER TABLE on databases created before this change. Safe to run every
    startup - it's a no-op once the column exists."""
    cols = [row[1] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()]
    if "is_paid" in cols:
        return
    conn.execute("ALTER TABLE appointments ADD COLUMN is_paid INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0,1))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_appointments_is_paid ON appointments(is_paid)")
    conn.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        if not os.path.exists(DB_PATH):
            init_db()
        else:
            # Migrations that ADD something schema.sql's statements rely on
            # (e.g. a column a CREATE INDEX references) must run before the
            # schema script below, or that statement fails on a database
            # that predates the migration.
            conn = sqlite3.connect(DB_PATH)
            _migrate_add_is_paid_column(conn)
            # make sure schema is up to date even on an existing db file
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
