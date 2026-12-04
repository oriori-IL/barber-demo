import os
from flask import Flask, render_template, request, redirect, url_for, send_from_directory
from config import Config, DATA_DIR
import db as db_module
from utils.availability import get_business_settings, WEEKDAY_NAMES_HE
from utils.links import customer_whatsapp_link

# Blueprints whose pages require the visitor to have identified themselves
# (name + phone) at the entry gate ("/welcome") first.
GATED_BLUEPRINTS = {"booking", "account"}


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    # Behind a hosting proxy (Render etc.) trust X-Forwarded-Proto/Host so external
    # links (like the calendar-subscription URL) come out as https://real-domain.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    app.config.from_object(Config)

    db_module.init_app(app)
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)

    app.jinja_env.filters["wa_link"] = customer_whatsapp_link

    if DATA_DIR:
        # Uploaded photos live outside the static/ folder (on the persistent
        # disk), so serve them through a dedicated route instead of Flask's
        # built-in static handler.
        @app.route("/uploads/<path:filename>")
        def uploaded_file(filename):
            return send_from_directory(Config.UPLOAD_FOLDER, filename)

    from blueprints.public import bp as public_bp
    from blueprints.auth import bp as auth_bp
    from blueprints.booking import bp as booking_bp
    from blueprints.account import bp as account_bp
    from blueprints.api import bp as api_bp
    from blueprints.admin_auth import bp as admin_auth_bp
    from blueprints.admin import bp as admin_bp
    from blueprints.admin_api import bp as admin_api_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(admin_api_bp)

    @app.before_request
    def require_entry_gate():
        from utils.security import current_customer_id
        if request.endpoint is None or request.endpoint == "static":
            return None
        if request.blueprint in GATED_BLUEPRINTS and not current_customer_id():
            return redirect(url_for("auth.welcome", next=request.path))
        return None

    @app.context_processor
    def inject_globals():
        try:
            settings = get_business_settings()
        except Exception:
            settings = {}
        from utils.security import current_customer_id, current_admin_id
        return {
            "biz": settings,
            "is_logged_in_customer": bool(current_customer_id()),
            "is_logged_in_admin": bool(current_admin_id()),
            "weekday_names_he": WEEKDAY_NAMES_HE,
            "demo_mode": app.config.get("DEMO_MODE", False),
            "max_booking_days": __import__("utils.availability", fromlist=["x"]).MAX_BOOKING_DAYS_AHEAD,
        }

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG", "1") == "1")
