from flask import Blueprint, render_template, request, redirect, url_for
from db import get_db
from utils.security import verify_password, login_admin, logout_admin, current_admin_id

bp = Blueprint("admin_auth", __name__, url_prefix="/admin")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_admin_id():
        return redirect(url_for("admin.dashboard"))

    error = None
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM admin_users WHERE username = ?", (username,)).fetchone()
        if row and verify_password(row["password_hash"], password):
            login_admin(row["id"])
            return redirect(request.args.get("next") or url_for("admin.dashboard"))
        error = "שם משתמש או סיסמה שגויים"

    return render_template("admin/login.html", error=error, username=username)


@bp.route("/logout")
def logout():
    logout_admin()
    return redirect(url_for("admin_auth.login"))


# ---------------- Calendar subscription feed (Google / Apple / Outlook) ----------------
# Public URL protected by a secret token, so the owner's calendar app can fetch it
# without logging in. Shows every appointment from 60 days back onward.
@bp.route("/calendar-feed/<token>.ics")
def calendar_feed(token):
    import hmac
    from datetime import datetime, timedelta
    from flask import Response, abort, current_app
    from db import get_db
    from utils.links import calendar_feed_token, build_ics_feed

    if not hmac.compare_digest(token, calendar_feed_token(current_app.config["SECRET_KEY"])):
        abort(404)
    db = get_db()
    biz = db.execute("SELECT * FROM business_settings WHERE id = 1").fetchone()
    since = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
    rows = db.execute(
        "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone FROM appointments a "
        "JOIN customers c ON c.id = a.customer_id WHERE a.date >= ? AND a.start_time < '23:45' "
        "ORDER BY a.date, a.start_time", (since,),
    ).fetchall()
    events = [{
        "uid": f"appt-{r['id']}",
        "title": f"✂️ {r['customer_name']} · {r['service_name']}",
        "description": f"לקוח: {r['customer_name']}\nטלפון: {r['customer_phone']}\nשירות: {r['service_name']}\n"
                       f"מחיר: ₪{int(r['price'])}" + (f"\nהערות: {r['notes']}" if r["notes"] else ""),
        "location": biz["address"],
        "date_str": r["date"], "start_time": r["start_time"], "end_time": r["end_time"],
        "cancelled": r["status"] in ("cancelled", "no_show"),
    } for r in rows]
    ics = build_ics_feed(calendar_name=f"תורים · {biz['business_name']}", events=events)
    return Response(ics, mimetype="text/calendar", headers={"Cache-Control": "no-cache"})
