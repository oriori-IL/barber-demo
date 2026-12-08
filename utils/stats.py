"""
Statistics for the admin "סטטיסטיקה" page.

Everything is computed from data the site already stores (appointments,
customers, waitlist, working hours). Volumes are small (one barbershop), so
rows are fetched once and aggregated in Python - simpler to read than
clever SQL.

"Happened" appointment = marked completed, or still 'confirmed' on a day
that has already passed (in case the barber didn't mark it). The manual
income placeholder customer is left out of everything about customers and
time of day, but its money counts toward revenue records.

Only plain SELECTs are used, so the same code runs on SQLite and on Postgres
(Supabase). `created_at` is stored in UTC on both; it is converted to the
server's local time (Asia/Jerusalem, set in config.py) in Python.
"""
import calendar as calendar_mod
from datetime import datetime, timedelta, timezone
from statistics import median

from db import get_db
from utils import availability as avail

PLACEHOLDER_PHONE = "0000000000"
PERIODS = {30: "30 יום", 90: "3 חודשים", 365: "שנה"}
PERIOD_PHRASES = {30: "30 הימים האחרונים", 90: "3 החודשים האחרונים", 365: "השנה האחרונה"}
MILESTONES = [50, 100, 250, 500, 750, 1000, 1500, 2000, 3000, 5000, 7500, 10000]
HEAT_LEVELS = 5


def _d(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _happened(row, today):
    return row["status"] == "completed" or (row["status"] == "confirmed" and _d(row["date"]) < today)


def _utc_to_local(s):
    """'YYYY-MM-DD HH:MM:SS' in UTC -> naive local datetime (None if missing/odd)."""
    if not s:
        return None
    try:
        utc = datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return utc.astimezone().replace(tzinfo=None)


def _week_start(d):
    # Weeks start on Sunday, as in Israel.
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _pct_change(now, before):
    if not before:
        return None
    return round((now - before) / before * 100)


def build(days=90, today=None):
    db = get_db()
    today = today or datetime.now().date()
    start = today - timedelta(days=days - 1)
    start_s, today_s = start.isoformat(), today.isoformat()

    all_rows = [dict(r) for r in db.execute(
        "SELECT a.id, a.customer_id, a.date, a.start_time, a.end_time, a.price, a.status, a.created_at, "
        "c.full_name, c.phone FROM appointments a JOIN customers c ON c.id = a.customer_id"
    ).fetchall()]
    for r in all_rows:
        r["price"] = float(r["price"] or 0)
        r["created_local"] = _utc_to_local(r["created_at"])
    # Manual-income rows are money only, not real visits.
    rows = [r for r in all_rows if r["phone"] != PLACEHOLDER_PHONE]
    in_period = [r for r in rows if start_s <= r["date"] <= today_s]

    return {
        "days": days,
        "period_label": PERIODS.get(days, f"{days} יום"),
        "period_phrase": PERIOD_PHRASES.get(days, f"{days} הימים האחרונים"),
        "compare": _compare_months(all_rows, rows, today),
        "heatmap": _heatmap(in_period, days),
        "occupancy": _occupancy(in_period, start, today, days),
        "lost": _lost_money(db, in_period, start_s, today_s),
        "customers": _customers(rows, today, start),
        "habits": _habits(in_period),
        "records": _records(all_rows, rows, today),
    }


# ----------------------------- this month vs last -----------------------------

def _compare_months(all_rows, rows, today):
    this_start = today.replace(day=1)
    last_month_end = this_start - timedelta(days=1)
    last_start = last_month_end.replace(day=1)
    last_end = last_start.replace(day=min(today.day, calendar_mod.monthrange(last_start.year, last_start.month)[1]))

    def revenue(a, b):
        return sum(r["price"] for r in all_rows
                   if a.isoformat() <= r["date"] <= b.isoformat() and _happened(r, today))

    def count(a, b, pred):
        return sum(1 for r in rows if a.isoformat() <= r["date"] <= b.isoformat() and pred(r))

    first_visit = {}
    for r in rows:
        if _happened(r, today):
            first_visit[r["customer_id"]] = min(first_visit.get(r["customer_id"], r["date"]), r["date"])

    def new_customers(a, b):
        return sum(1 for d in first_visit.values() if a.isoformat() <= d <= b.isoformat())

    metrics = [
        ("הכנסה", revenue(this_start, today), revenue(last_start, last_end), True, "₪"),
        ("תורים שהתקיימו", count(this_start, today, lambda r: _happened(r, today)),
         count(last_start, last_end, lambda r: _happened(r, today)), True, ""),
        ("לקוחות חדשים", new_customers(this_start, today), new_customers(last_start, last_end), True, ""),
        ("ביטולים", count(this_start, today, lambda r: r["status"] == "cancelled"),
         count(last_start, last_end, lambda r: r["status"] == "cancelled"), False, ""),
    ]
    out = []
    for label, now, before, up_is_good, unit in metrics:
        change = _pct_change(now, before)
        if now == before:
            tone = "flat"
        else:
            tone = "good" if (now > before) == up_is_good else "bad"
        out.append({"label": label, "now": int(now), "before": int(before), "unit": unit,
                    "change": change, "up": now > before, "tone": tone})
    return {"items": out, "days_compared": today.day,
            "last_label": f"1–{last_end.day} בחודש הקודם"}


# ----------------------------- busy-hours heat map -----------------------------

def _heatmap(in_period, days):
    hours_rows = avail.get_working_hours()
    open_rows = [h for h in hours_rows.values() if h["is_open"]]
    if open_rows:
        first_hour = min(avail.time_to_minutes(h["open_time"]) for h in open_rows) // 60
        last_hour = (max(avail.time_to_minutes(h["close_time"]) for h in open_rows) + 59) // 60
    else:
        first_hour, last_hour = 9, 21
    hours = list(range(first_hour, last_hour))

    counts = {(wd, h): 0 for wd in range(7) for h in hours}
    for r in in_period:
        if r["status"] == "cancelled":
            continue
        wd = avail.python_weekday_to_app_weekday(_d(r["date"]).weekday())
        h = int(r["start_time"][:2])
        if (wd, h) in counts:
            counts[(wd, h)] += 1

    breaks = {wd: [(avail.time_to_minutes(b["start_time"]), avail.time_to_minutes(b["end_time"]))
                   for b in avail.get_breaks_for_weekday(wd)] for wd in range(7)}

    def is_open(wd, h):
        """Open for at least part of this hour, and not a fixed break (e.g. lunch) for all of it."""
        row = hours_rows.get(wd)
        if not row or not row["is_open"]:
            return False
        o, c = avail.time_to_minutes(row["open_time"]), avail.time_to_minutes(row["close_time"])
        return any(o <= m < c and not any(bs <= m < be for bs, be in breaks[wd])
                   for m in range(h * 60, h * 60 + 60, 5))

    peak = max(counts.values()) if counts else 0
    weeks = max(1, round(days / 7))
    grid = []
    for h in hours:
        cells = []
        for wd in range(7):
            n = counts[(wd, h)]
            open_ = is_open(wd, h)
            level = 0 if not n or not peak else max(1, round(n / peak * HEAT_LEVELS))
            cells.append({"count": n, "open": open_, "level": level,
                          "tip": f"יום {avail.WEEKDAY_NAMES_HE[wd]} {h:02d}:00 · "
                                 + (f"{n} תורים ({n / weeks:.1f} בשבוע)" if open_ else "סגור")})
        grid.append({"hour": f"{h:02d}:00", "cells": cells})

    open_cells = [(k, v) for k, v in counts.items() if is_open(*k)]
    busiest = quietest = None
    if open_cells and peak:
        (bw, bh), bn = max(open_cells, key=lambda kv: kv[1])
        (qw, qh), qn = min(open_cells, key=lambda kv: kv[1])
        busiest = f"יום {avail.WEEKDAY_NAMES_HE[bw]} ב-{bh:02d}:00 ({bn} תורים)"
        quietest = f"יום {avail.WEEKDAY_NAMES_HE[qw]} ב-{qh:02d}:00 ({qn} תורים)"
    return {"weekdays": avail.WEEKDAY_NAMES_HE, "grid": grid, "busiest": busiest,
            "quietest": quietest, "has_data": bool(peak)}


# ----------------------------- chair occupancy -----------------------------

def _occupancy(in_period, start, today, days):
    by_date = {}
    for r in in_period:
        if r["status"] in ("completed", "confirmed", "no_show"):
            by_date.setdefault(r["date"], []).append(r)

    breaks_cache = {}
    buckets = {}  # key -> [booked, available]
    total_booked = total_avail = 0
    d = start
    while d <= today:
        ds = d.isoformat()
        st = avail.day_status(ds)
        if st["open"]:
            minutes = bytearray(1440)
            o, c = avail.time_to_minutes(st["open_time"]), avail.time_to_minutes(st["close_time"])
            for m in range(o, min(c, 1440)):
                minutes[m] = 1
            wd = avail.python_weekday_to_app_weekday(d.weekday())
            if wd not in breaks_cache:
                breaks_cache[wd] = avail.get_breaks_for_weekday(wd)
            for b in breaks_cache[wd] + avail.get_blocked_times(ds):
                for m in range(avail.time_to_minutes(b["start_time"]), min(avail.time_to_minutes(b["end_time"]), 1440)):
                    minutes[m] = 0
            available = sum(minutes)
            booked_set = set()
            for r in by_date.get(ds, []):
                for m in range(avail.time_to_minutes(r["start_time"]), min(avail.time_to_minutes(r["end_time"]), 1440)):
                    if minutes[m]:
                        booked_set.add(m)
            booked = len(booked_set)
            key = (d.year, d.month) if days > 120 else _week_start(d)
            b = buckets.setdefault(key, [0, 0])
            b[0] += booked
            b[1] += available
            total_booked += booked
            total_avail += available
        d += timedelta(days=1)

    bars = []
    for key in sorted(buckets):
        booked, available = buckets[key]
        pct = round(booked / available * 100) if available else 0
        if isinstance(key, tuple):
            label = f"{key[1]}/{str(key[0])[2:]}"
            tip_label = f"חודש {key[1]}/{key[0]}"
        else:
            label = f"{key.day}/{key.month}"
            tip_label = f"שבוע שמתחיל ב-{key.day}/{key.month}"
        bars.append({"label": label, "pct": pct,
                     "tip": f"{tip_label}: {pct}% תפוס ({round(booked / 60)} מתוך {round(available / 60)} שעות)"})
    overall = round(total_booked / total_avail * 100) if total_avail else None
    return {"overall": overall, "bars": bars, "unit": "חודש" if days > 120 else "שבוע",
            "booked_hours": round(total_booked / 60), "open_hours": round(total_avail / 60)}


# ----------------------------- money left on the table -----------------------------

def _lost_money(db, in_period, start_s, today_s):
    cancelled = [r for r in in_period if r["status"] == "cancelled"]
    no_show = [r for r in in_period if r["status"] == "no_show"]
    wl = db.execute(
        "SELECT COUNT(*) c, COALESCE(SUM(s.price), 0) v FROM waitlist w "
        "JOIN services s ON s.id = w.service_id WHERE w.date >= ? AND w.date < ?",
        (start_s, today_s),
    ).fetchone()
    cancelled_sum = sum(r["price"] for r in cancelled)
    no_show_sum = sum(r["price"] for r in no_show)
    return {
        "cancelled_count": len(cancelled), "cancelled_sum": int(cancelled_sum),
        "no_show_count": len(no_show), "no_show_sum": int(no_show_sum),
        "waitlist_count": wl["c"], "waitlist_sum": int(wl["v"]),
        "total": int(cancelled_sum + no_show_sum + wl["v"]),
    }


# ----------------------------- customers -----------------------------

def _customers(rows, today, start):
    visits = {}   # customer_id -> sorted list of visit dates
    spend = {}
    info = {}
    upcoming = set()
    for r in rows:
        info[r["customer_id"]] = (r["full_name"], r["phone"])
        if _happened(r, today):
            visits.setdefault(r["customer_id"], set()).add(r["date"])
            spend[r["customer_id"]] = spend.get(r["customer_id"], 0) + r["price"]
        elif r["status"] == "confirmed" and _d(r["date"]) >= today:
            upcoming.add(r["customer_id"])
    visits = {cid: sorted(_d(x) for x in ds) for cid, ds in visits.items()}

    top = sorted(visits, key=lambda cid: (len(visits[cid]), spend.get(cid, 0)), reverse=True)[:5]
    top_rows = [{"id": cid, "name": info[cid][0], "visits": len(visits[cid]),
                 "spend": int(spend.get(cid, 0)), "last": visits[cid][-1].strftime("%d/%m/%y")} for cid in top]

    all_gaps = []
    missing = []
    for cid, ds in visits.items():
        gaps = [(b - a).days for a, b in zip(ds, ds[1:]) if (b - a).days > 0]
        all_gaps.extend(gaps)
        if not gaps or cid in upcoming:
            continue
        usual = sum(gaps) / len(gaps)
        if usual < 7:
            continue
        since = (today - ds[-1]).days
        if since >= max(usual * 1.5, usual + 10):
            name, phone = info[cid]
            missing.append({"id": cid, "name": name, "phone": phone, "usual": round(usual),
                            "since": since, "ratio": since / usual, "visits": len(ds)})
    missing.sort(key=lambda m: m["ratio"], reverse=True)

    first = {cid: ds[0] for cid, ds in visits.items()}
    new_ids = [cid for cid, f in first.items() if start <= f <= today]
    came_back = sum(1 for cid in new_ids if len(visits[cid]) >= 2)
    returning = sum(1 for cid, ds in visits.items() if first[cid] < start and any(start <= x <= today for x in ds))

    return {
        "top": top_rows,
        "missing": missing[:12],
        "missing_total": len(missing),
        "return_days": round(median(all_gaps)) if all_gaps else None,
        "new": len(new_ids),
        "came_back": came_back,
        "came_back_pct": round(came_back / len(new_ids) * 100) if new_ids else None,
        "returning": returning,
    }


# ----------------------------- booking habits -----------------------------

LEAD_BUCKETS = [("באותו יום", 0, 0), ("יום לפני", 1, 1), ("2–3 ימים לפני", 2, 3),
                ("4–7 ימים לפני", 4, 7), ("יותר משבוע", 8, 10_000)]


def _habits(in_period):
    lead = [0] * len(LEAD_BUCKETS)
    by_hour = [0] * 24
    total = 0
    for r in in_period:
        if not r["created_local"]:
            continue
        created = r["created_local"]
        days_ahead = (_d(r["date"]) - created.date()).days
        if days_ahead < 0:
            continue  # entered after the fact (e.g. by the admin)
        total += 1
        by_hour[created.hour] += 1
        for i, (_, lo, hi) in enumerate(LEAD_BUCKETS):
            if lo <= days_ahead <= hi:
                lead[i] += 1
                break

    lead_rows = [{"label": lbl, "count": n, "pct": round(n / total * 100) if total else 0}
                 for (lbl, _, _), n in zip(LEAD_BUCKETS, lead)]
    peak = max(by_hour) if total else 0
    hours = [{"hour": h, "count": n, "pct": round(n / peak * 100) if peak else 0,
              "tip": f"{h:02d}:00–{(h + 1) % 24:02d}:00 · {n} הזמנות"} for h, n in enumerate(by_hour)]
    peak_hour = by_hour.index(peak) if peak else None
    top_lead = max(lead_rows, key=lambda x: x["count"]) if total else None
    return {"total": total, "lead": lead_rows, "top_lead": top_lead, "hours": hours,
            "peak_hour": f"{peak_hour:02d}:00–{(peak_hour + 1) % 24:02d}:00" if peak_hour is not None else None}


# ----------------------------- records & milestones -----------------------------

def _records(all_rows, rows, today):
    by_day = {}  # date -> [money, count]; manual income counts here too
    for r in all_rows:
        if _happened(r, today):
            d = by_day.setdefault(r["date"], [0, 0])
            d[0] += r["price"]
            d[1] += 1
    best_day = None
    if by_day:
        ds, (s, c) = max(by_day.items(), key=lambda kv: (kv[1][0], kv[0]))
        best_day = {"date": ds, "s": s, "c": c}

    happened = [r for r in rows if _happened(r, today)]
    weeks = {}
    for r in happened:
        ws = _week_start(_d(r["date"]))
        weeks[ws] = weeks.get(ws, 0) + 1
    busiest_week = max(weeks.items(), key=lambda kv: (kv[1], kv[0])) if weeks else None

    total = len(happened)
    reached = max([m for m in MILESTONES if m <= total], default=0)
    nxt = next((m for m in MILESTONES if m > total), None)
    progress = round((total - reached) / (nxt - reached) * 100) if nxt else 100

    return {
        "best_day": {"date": _d(best_day["date"]).strftime("%d/%m/%y"), "sum": int(best_day["s"]),
                     "count": best_day["c"]} if best_day else None,
        "busiest_week": {"start": busiest_week[0].strftime("%d/%m/%y"), "count": busiest_week[1]} if busiest_week else None,
        "total": total, "reached": reached, "next": nxt, "progress": progress,
        "to_go": (nxt - total) if nxt else 0,
    }
