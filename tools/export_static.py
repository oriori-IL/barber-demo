"""
Exports the demo site as a folder of static pages (no server needed), so it can
be shared as a link. External photos are swapped for built-in neon SVG artwork,
the booking flow and the admin calendar run on a browser-side mock
(tools/static_assets/demo-mock.js), and forms explain that the demo doesn't save.

Usage:  python tools/export_static.py [output_dir]     (default: ./static_export)
Run `python seed_demo.py` first.
"""
import json
import os
import re
import shutil
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from seed import ADMIN_USERNAME, ADMIN_PASSWORD  # noqa: E402

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "static_export"))
ASSETS = os.path.join(ROOT, "tools", "static_assets")

# ------------------------------------------------------------------ artwork
ICONS = {
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/>',
    "razor": '<path d="M4 20 11 13"/><path d="M11 13 19.5 4.5a2.1 2.1 0 0 0-3-3L8 10z"/><path d="M8 10l3 3"/>',
    "comb": '<rect x="3" y="7" width="18" height="4" rx="1"/><path d="M5 11v6M8 11v6M11 11v6M14 11v6M17 11v6M20 11v4"/>',
    "clipper": '<rect x="7" y="6" width="10" height="16" rx="3"/><path d="M7 6h10M8 3v3M10 3v3M12 3v3M14 3v3M16 3v3"/><circle cx="12" cy="14" r="1.6"/>',
    "pole": '<rect x="9" y="4" width="6" height="16" rx="3"/><path d="M9 8l6-3M9 12l6-3M9 16l6-3M9 20l6-3"/><path d="M8 4h8M8 20h8"/>',
    "chair": '<path d="M7 4h10v7H7z"/><path d="M5 11h14v3H5zM8 14v4M16 14v4M6 21h12M12 18v3"/>',
    "mustache": '<path d="M12 11c-2-3-6-3-7 0-1 2 1 4 3 3 2-1 3-2 4-3 1 1 2 2 4 3 2 1 4-1 3-3-1-3-5-3-7 0z"/>',
    "brush": '<path d="M9 3h6l1 7H8z"/><path d="M8 10h8l-1 11H9z"/>',
}
ART_ORDER = ["clipper", "scissors", "razor", "brush", "comb", "mustache", "chair", "pole"]


def neon_tile(icon, idx, w=600, h=750):
    hue = ["#2f7bff", "#38d6ff", "#4b8dff", "#6aa8ff"][idx % 4]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">
<defs><radialGradient id="g" cx="50%" cy="42%" r="60%"><stop offset="0" stop-color="{hue}" stop-opacity=".38"/><stop offset="1" stop-color="#05070c" stop-opacity="0"/></radialGradient>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0d1730"/><stop offset="1" stop-color="#04060b"/></linearGradient>
<filter id="glow" filterUnits="userSpaceOnUse" x="0" y="0" width="{w}" height="{h}"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<pattern id="p" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="#6aa8ff" stroke-opacity=".07"/></pattern></defs>
<rect width="{w}" height="{h}" fill="url(#bg)"/><rect width="{w}" height="{h}" fill="url(#p)"/><rect width="{w}" height="{h}" fill="url(#g)"/>
<g transform="translate({w/2 - 150} {h*0.42 - 150}) scale(12.5)" fill="none" stroke="#cfe3ff" stroke-width=".55" stroke-linecap="round" stroke-linejoin="round" filter="url(#glow)">{ICONS[icon]}</g>
<circle cx="{w/2}" cy="{h*0.42}" r="205" fill="none" stroke="{hue}" stroke-opacity=".35" stroke-dasharray="2 10"/>
</svg>'''


def portrait(initials, idx, w=700, h=875):
    hue = ["#2f7bff", "#38d6ff", "#6aa8ff"][idx % 3]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">
<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0e1a36"/><stop offset="1" stop-color="#04060b"/></linearGradient>
<radialGradient id="g" cx="50%" cy="36%" r="50%"><stop offset="0" stop-color="{hue}" stop-opacity=".5"/><stop offset="1" stop-color="{hue}" stop-opacity="0"/></radialGradient>
<linearGradient id="face" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4b8dff"/><stop offset="1" stop-color="#132c66"/></linearGradient>
<linearGradient id="body" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a3a7a"/><stop offset="1" stop-color="#070b16"/></linearGradient>
<pattern id="p" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="#6aa8ff" stroke-opacity=".07"/></pattern></defs>
<rect width="{w}" height="{h}" fill="url(#bg)"/><rect width="{w}" height="{h}" fill="url(#p)"/><rect width="{w}" height="{h}" fill="url(#g)"/>
<circle cx="{w/2}" cy="300" r="168" fill="none" stroke="{hue}" stroke-opacity=".45" stroke-dasharray="3 12" stroke-width="2"/>
<path d="M110 {h}c0-160 105-270 240-270s240 110 240 270z" fill="url(#body)"/>
<circle cx="{w/2}" cy="300" r="130" fill="url(#face)" stroke="#cfe3ff" stroke-opacity=".5" stroke-width="2"/>
<text x="{w/2}" y="330" text-anchor="middle" font-family="Heebo,Arial,sans-serif" font-size="86" font-weight="900" fill="#ffffff">{initials}</text>
</svg>'''


HERO_ART = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice">
<defs><linearGradient id="bg" x1="1" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#05070c"/><stop offset="1" stop-color="#0b1a3a"/></linearGradient>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="10" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="pole"><rect x="560" y="170" width="120" height="620" rx="60"/></clipPath>
<pattern id="stripes" width="120" height="120" patternUnits="userSpaceOnUse" patternTransform="rotate(-35)"><rect width="120" height="40" fill="#2f7bff"/><rect y="40" width="120" height="40" fill="#e9f1ff"/><rect y="80" width="120" height="40" fill="#0a1430"/>
<animateTransform attributeName="patternTransform" type="translate" additive="sum" from="0 0" to="0 120" dur="4s" repeatCount="indefinite"/></pattern></defs>
<rect width="1600" height="1000" fill="url(#bg)"/>
<g clip-path="url(#pole)"><rect x="530" y="140" width="200" height="700" fill="url(#stripes)"/></g>
<rect x="560" y="170" width="120" height="620" rx="60" fill="none" stroke="#9cc6ff" stroke-width="4" filter="url(#glow)"/>
<rect x="540" y="130" width="160" height="48" rx="20" fill="#0c1526" stroke="#6aa8ff" stroke-width="3"/>
<rect x="540" y="782" width="160" height="48" rx="20" fill="#0c1526" stroke="#6aa8ff" stroke-width="3"/>
<g transform="translate(150 130) rotate(-20) scale(12)" fill="none" stroke="#6aa8ff" stroke-width=".35" stroke-linecap="round" filter="url(#glow)" opacity=".85">
<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/></g>
</svg>'''

MAP_ART = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" preserveAspectRatio="xMidYMid slice">
<rect width="800" height="500" fill="#0a1020"/>
<g stroke="#16223a" stroke-width="14"><path d="M0 120h800M0 300h800M0 430h800M150 0v500M420 0v500M640 0v500"/></g>
<g stroke="#1f3156" stroke-width="26"><path d="M0 210h800M290 0v500"/></g>
<g stroke="#0f1830" stroke-width="5"><path d="M0 60h800M0 360h800M80 0v500M540 0v500M720 0v500"/></g>
<rect x="455" y="235" width="160" height="50" rx="8" fill="#0f2a1e" opacity=".8"/>
<circle cx="290" cy="210" r="70" fill="#2f7bff" opacity=".18"/><circle cx="290" cy="210" r="34" fill="#2f7bff" opacity=".3"/>
<path d="M290 140c-26 0-46 20-46 46 0 34 46 76 46 76s46-42 46-76c0-26-20-46-46-46z" fill="#2f7bff" stroke="#cfe3ff" stroke-width="3"/>
<circle cx="290" cy="186" r="15" fill="#05070c"/>
</svg>'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ------------------------------------------------------------------ export
def main():
    app = create_app()
    app.config["DEMO_MODE"] = True
    app.before_request_funcs[None] = []  # no entry gate in the static copy
    client = app.test_client()
    client.set_cookie("cookie_consent", "1")

    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    shutil.copytree(os.path.join(ROOT, "static"), os.path.join(OUT, "static"),
                    ignore=shutil.ignore_patterns("uploads"))
    shutil.copy(os.path.join(ASSETS, "demo-mock.js"), os.path.join(OUT, "static", "js", "demo-mock.js"))
    shutil.copy(os.path.join(ASSETS, "demo-shell.js"), os.path.join(OUT, "static", "js", "demo-shell.js"))

    # artwork replacing remote photos (which a shared static page can't load)
    with app.app_context():
        from db import get_db
        db = get_db()
        biz = dict(db.execute("SELECT * FROM business_settings WHERE id = 1").fetchone())
        gallery = [dict(r) for r in db.execute("SELECT * FROM gallery_images WHERE active = 1 ORDER BY sort_order, id")]
        services = [dict(r) for r in db.execute(
            "SELECT id, name, description, price, duration_minutes FROM services WHERE active = 1 ORDER BY sort_order, id")]
        hours = {}
        for r in db.execute("SELECT * FROM working_hours"):
            br = [[b["start_time"], b["end_time"]] for b in db.execute("SELECT * FROM breaks WHERE weekday = ?", (r["weekday"],))]
            hours[r["weekday"]] = {"open": bool(r["is_open"]), "open_time": r["open_time"], "close_time": r["close_time"], "breaks": br}
        appts = [dict(r) for r in db.execute(
            "SELECT a.*, c.full_name AS customer_name, c.phone AS customer_phone, c.email AS customer_email "
            "FROM appointments a JOIN customers c ON c.id = a.customer_id")]

    swap = {}
    for i, g in enumerate(gallery):
        name = f"static/art/gallery-{i + 1}.svg"
        write(os.path.join(OUT, name), neon_tile(ART_ORDER[i % len(ART_ORDER)], i))
        swap[g["image_path"]] = name
    write(os.path.join(OUT, "static/art/hero.svg"), HERO_ART)
    write(os.path.join(OUT, "static/art/map.svg"), MAP_ART)
    for key in ("hero_image_path", "profile_photo_path"):
        if biz.get(key):
            swap[biz[key]] = "static/art/hero.svg"

    from utils.availability import MAX_BOOKING_DAYS_AHEAD as WINDOW
    demo_data = {"services": services, "hours": hours, "window": WINDOW, "appointments": appts,
                 "exported_on": datetime.now().strftime("%Y-%m-%d")}
    write(os.path.join(OUT, "static/js/demo-data.js"),
          "window.DEMO_DATA = " + json.dumps(demo_data, ensure_ascii=False) + ";")

    def fix(html, admin=False):
        for src, dst in swap.items():
            html = html.replace(src, dst).replace(src.replace("&", "&amp;"), dst)
        # team photos -> neon portraits
        def team(m):
            idx = team.counter = getattr(team, "counter", -1) + 1
            name = m.group(2)
            initials = "".join(w[0] for w in name.split()[:2])
            path = f"static/art/team-{idx + 1}.svg"
            write(os.path.join(OUT, path), portrait(initials, idx))
            return f'<img src="{path}" alt="{name}"'
        html = re.sub(r'<img src="(https://images\.unsplash\.com/[^"]+)" alt="([^"]+)"', team, html)
        # before/after needs real photos - drop it from the static copy
        html = re.sub(r'\{?#?\s*<section class="section section-alt">\s*<div class="container ba-wrap">.*?</section>', "", html, flags=re.S)
        # cookie notice: the static demo sets no cookies
        html = re.sub(r'<div class="cookie-banner".*?</div>\s*</div>', "", html, count=1, flags=re.S)
        html = html.replace("</head>", "<style>.member-ph img{filter:none!important}</style></head>", 1)
        # map iframe -> drawn map
        html = re.sub(r'<iframe title="מפה".*?</iframe>', '<img src="static/art/map.svg" alt="מפה" style="width:100%;height:100%;min-height:380px;object-fit:cover;">', html, flags=re.S)
        html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
        routes = [
            (r'"/admin/income[^"]*"', '"income.html"'), (r'"/admin/stats\?days=(\d+)"', r'"stats-\1.html"'),
            (r'"/admin/stats"', '"stats-90.html"'), (r'"/admin/calendar"', '"calendar.html"'),
            (r'"/admin/appointments"', '"appointments.html"'), (r'"/admin/customers"', '"customers.html"'),
            (r'"/admin/services"', '"services-admin.html"'), (r'"/admin/working-hours"', '"hours.html"'),
            (r'"/admin/settings"', '"settings.html"'), (r'"/admin/waitlist"', '"waitlist.html"'),
            (r'"/admin/gallery"', '"gallery.html"'), (r'"/admin/?"', '"admin.html"'), (r'"/admin/login"', '"admin.html"'),
            (r'"/book\?service=(\d+)"', r'"book.html?service=\1"'), (r'"/book"', '"book.html"'),
            (r'"/services"', '"index.html#services"'), (r'"/(#[a-z]+)"', r'"index.html\1"'), (r'"/"', '"index.html"'),
        ]
        for pat, rep in routes:
            html = re.sub(r'href=' + pat, 'href=' + rep, html)
        html = re.sub(r'href="/[^"]*"', 'href="#demo"', html)       # anything else: explain
        html = re.sub(r'action="[^"]*"', 'action="#"', html)
        html = html.replace(' target="_blank"', "") if admin else html
        inject = ('<script src="static/js/demo-data.js"></script><script src="static/js/demo-mock.js"></script>'
                  '<script src="static/js/demo-shell.js"></script>')
        # calendar-subscription card: show a sample link instead of the local one
        html = re.sub(r'value="http://localhost/admin/calendar-feed/[^"]+"', 'value="https://your-barbershop.co.il/admin/calendar-feed/a1b2c3d4.ics"', html)
        html = re.sub(r'href="https://calendar\.google\.com/calendar/r\?cid=[^"]*"', 'href="#demo"', html)
        html = html.replace("</head>", inject + "\n</head>", 1)
        return html

    def save(url, name, admin=False):
        r = client.get(url)
        assert r.status_code == 200, (url, r.status_code)
        write(os.path.join(OUT, name), fix(r.get_data(as_text=True), admin))

    save("/", "index.html")
    save("/book", "book.html")
    # confirmation page: render the template with the booking the visitor just made (set by the mock)
    with app.test_request_context("/"):
        from flask import render_template
        html = render_template("public/confirmation.html", biz=biz, date_he="", gcal_link="#demo", wa_link="#demo",
                               appt={"service_name": "", "start_time": "", "end_time": "", "price": 0, "customer_name": ""})
    html = fix(html) + '''<script>(function(){try{var a=JSON.parse(sessionStorage.getItem("demoAppt")||"null");}catch(e){}
a=a||{service_name:"תספורת גבר",price:80,date:new Date().toISOString().slice(0,10),start_time:"12:00",end_time:"12:40",customer_name:"אורח"};
var d=new Date(a.date+"T12:00:00"),days=["ראשון","שני","שלישי","רביעי","חמישי","שישי","שבת"];
var t=document.querySelector(".confirm-ticket");t.querySelector("h2").textContent=a.service_name;var b=t.querySelectorAll(".row b");
b[0].textContent="יום "+days[d.getDay()]+", "+d.getDate()+"/"+(d.getMonth()+1)+"/"+d.getFullYear();
b[1].innerHTML='<span class="ltr-num"></span>';b[1].firstChild.textContent=a.start_time+" – "+a.end_time;
b[2].textContent="₪"+Math.round(a.price);b[4].textContent=a.customer_name;})();</script>'''
    write(os.path.join(OUT, "confirmation.html"), html)

    # home: live "next free slot" card from the mock
    idx = os.path.join(OUT, "index.html")
    html = open(idx, encoding="utf-8").read().replace("</body>", '''<script>(function(){var s=window.DEMO_NEXT_SLOT&&window.DEMO_NEXT_SLOT(40);
if(s){var t=document.getElementById("nsTime"),d=document.getElementById("nsDay");if(t)t.textContent=s.time;if(d)d.textContent=s.day_label;}})();</script>
</body>''')
    write(idx, html)

    client.post("/admin/login", data={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
    for url, name in [("/admin/", "admin.html"), ("/admin/calendar", "calendar.html"), ("/admin/income", "income.html"),
                      ("/admin/appointments", "appointments.html"), ("/admin/customers", "customers.html"),
                      ("/admin/services", "services-admin.html"), ("/admin/working-hours", "hours.html"),
                      ("/admin/settings", "settings.html"), ("/admin/waitlist", "waitlist.html"),
                      ("/admin/gallery", "gallery.html"), ("/admin/stats?days=30", "stats-30.html"),
                      ("/admin/stats?days=90", "stats-90.html"), ("/admin/stats?days=365", "stats-365.html")]:
        save(url, name, admin=True)
    print(f"[export] static demo written to {OUT}")


if __name__ == "__main__":
    main()
