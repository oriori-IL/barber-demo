import os
import time

# All booking logic uses the server's local clock. Hosting servers usually run
# on UTC, 2-3 hours behind Israel, which would keep offering hours that have
# already passed. (tzset doesn't exist on Windows, where the PC's own clock is used.)
if hasattr(time, "tzset"):
    os.environ["TZ"] = "Asia/Jerusalem"
    time.tzset()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# On a local machine this stays empty and everything lives inside the project
# folder exactly as before (instance/barbershop.db, static/uploads/...).
#
# On a hosting platform with a persistent disk (e.g. Render), set DATA_DIR to
# that disk's mount path (e.g. /opt/render/project/src/storage). Both the
# database file and uploaded photos then live under that one directory, so
# they survive redeploys and restarts instead of being wiped each time.
DATA_DIR = os.environ.get("DATA_DIR", "")


class Config:
    # Demo/showcase mode: phone and WhatsApp links show an explanation instead of dialing
    # the (invented) demo numbers. Set DEMO_MODE=0 for a real client site.
    DEMO_MODE = os.environ.get("DEMO_MODE", "1") == "1"
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me-in-production")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Only send the session cookie over HTTPS in production - set
    # SESSION_COOKIE_SECURE=1 in the hosting platform's environment variables.
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 30  # 30 days
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8MB upload limit (logo/profile photo)
    UPLOAD_FOLDER = os.path.join(DATA_DIR, "uploads") if DATA_DIR else os.path.join(BASE_DIR, "static", "uploads")
    # Uploaded images are served through /static/uploads/... locally (they physically
    # live inside the static folder), but through a dedicated /uploads/... route when
    # DATA_DIR points them somewhere else entirely (see app.py).
    UPLOAD_URL_PREFIX = "/uploads" if DATA_DIR else "/static/uploads"
