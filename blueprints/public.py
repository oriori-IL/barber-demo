from datetime import datetime
from flask import Blueprint, render_template
from db import get_db
from utils.availability import (
    get_working_hours, next_available_slot, WEEKDAY_NAMES_HE, python_weekday_to_app_weekday,
)

bp = Blueprint("public", __name__)


@bp.route("/")
def home():
    services = get_db().execute(
        "SELECT * FROM services WHERE active = 1 ORDER BY sort_order, id LIMIT 6"
    ).fetchall()
    hours = get_working_hours()
    ordered_hours = [hours.get(i) for i in range(7)]
    today_weekday = python_weekday_to_app_weekday(datetime.now().weekday())
    gallery_rows = get_db().execute(
        "SELECT * FROM gallery_images WHERE active = 1 ORDER BY sort_order, id"
    ).fetchall()
    gallery_images = [{"src": r["image_path"], "caption": r["caption"]} for r in gallery_rows]
    shortest = get_db().execute("SELECT MIN(duration_minutes) m FROM services WHERE active = 1").fetchone()["m"]
    next_slot = next_available_slot(shortest) if shortest else None
    return render_template("public/home.html", services=services, hours=ordered_hours, next_slot=next_slot,
                            weekday_names=WEEKDAY_NAMES_HE, today_weekday=today_weekday,
                            gallery_images=gallery_images)


@bp.route("/services")
def services():
    rows = get_db().execute(
        "SELECT * FROM services WHERE active = 1 ORDER BY sort_order, id"
    ).fetchall()
    return render_template("public/services.html", services=rows)
