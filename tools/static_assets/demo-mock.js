/* Static-demo backend: answers the site's /api/* and /admin/api/* calls in the
   browser, so the exported pages work as a shareable link with no server.
   Availability is generated from the shop's weekly hours relative to *today*,
   so the demo never goes stale. Nothing is saved. */
(function () {
  "use strict";
  var DATA = window.DEMO_DATA || {};
  var HOURS = DATA.hours || {};          // weekday(0=Sun) -> {open, open_time, close_time, breaks:[[s,e]]}
  var DAYS = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"];
  var WINDOW = DATA.window || 7;

  function pad(n) { return String(n).padStart(2, "0"); }
  function ds(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function parse(s) { var p = s.split("-").map(Number); return new Date(p[0], p[1] - 1, p[2]); }
  function mins(t) { var p = t.split(":").map(Number); return p[0] * 60 + p[1]; }
  function hhmm(m) { return pad(Math.floor(m / 60)) + ":" + pad(m % 60); }
  function today0() { var d = new Date(); d.setHours(0, 0, 0, 0); return d; }
  function rng(seed) { return function () { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; }; }

  function dayStatus(dateStr) {
    var d = parse(dateStr), t = today0();
    if (d < t) return { open: false, reason: "past" };
    if ((d - t) / 864e5 > WINDOW) return { open: false, reason: "too_far" };
    var h = HOURS[d.getDay()];
    if (!h || !h.open) return { open: false, reason: "closed", label: "סגור בימי " + DAYS[d.getDay()] };
    return { open: true, reason: null, open_time: h.open_time, close_time: h.close_time };
  }

  // Pseudo-random but stable "already booked" blocks for a date.
  function busyFor(dateStr) {
    var d = parse(dateStr), h = HOURS[d.getDay()], r = rng(d.getFullYear() * 400 + d.getMonth() * 31 + d.getDate());
    var busy = (h.breaks || []).map(function (b) { return [mins(b[0]), mins(b[1])]; });
    var o = mins(h.open_time), c = mins(h.close_time), daysAhead = (d - today0()) / 864e5;
    var fill = Math.max(0.2, 0.7 - daysAhead * 0.07);
    for (var m = o; m < c; m += 45) if (r() < fill) busy.push([m, m + (r() < 0.5 ? 40 : 60)]);
    return busy;
  }

  function slots(dateStr, duration) {
    var st = dayStatus(dateStr);
    if (!st.open) return [];
    var o = mins(st.open_time), c = mins(st.close_time), busy = busyFor(dateStr), out = [];
    var now = new Date(), isToday = dateStr === ds(now), nowM = now.getHours() * 60 + now.getMinutes() + 30;
    for (var t = o; t + duration <= c; t += 15) {
      if (isToday && t < nowM) continue;
      var clash = busy.some(function (b) { return t < b[1] && t + duration > b[0]; });
      if (!clash) out.push(hhmm(t));
    }
    return out;
  }

  function nextSlot(duration) {
    var t = today0();
    for (var i = 0; i <= WINDOW; i++) {
      var d = new Date(t); d.setDate(t.getDate() + i);
      var s = slots(ds(d), duration);
      if (s.length) {
        var label = i === 0 ? "היום" : i === 1 ? "מחר" : "יום " + DAYS[d.getDay()] + " (" + d.getDate() + "/" + (d.getMonth() + 1) + ")";
        return { date: ds(d), time: s[0], day_label: label };
      }
    }
    return null;
  }
  window.DEMO_NEXT_SLOT = nextSlot;

  function service(id) { return (DATA.services || []).filter(function (s) { return String(s.id) === String(id); })[0]; }

  // Admin calendar: recorded appointments are moved forward by whole weeks so
  // they always sit around "today" with the right weekdays.
  var shiftDays = 0;
  if (DATA.exported_on) shiftDays = Math.floor(((today0() - parse(DATA.exported_on)) / 864e5) / 7) * 7;
  function shifted(a) {
    var d = parse(a.date); d.setDate(d.getDate() + shiftDays);
    var copy = {}; for (var k in a) copy[k] = a[k]; copy.date = ds(d); return copy;
  }

  function json(body, status) {
    return Promise.resolve(new Response(JSON.stringify(body), { status: status || 200, headers: { "Content-Type": "application/json" } }));
  }

  var realFetch = window.fetch ? window.fetch.bind(window) : null;
  window.fetch = function (input, init) {
    var url = new URL(typeof input === "string" ? input : input.url, "https://demo.local/");
    var p = url.pathname, q = url.searchParams;
    if (p.endsWith("/api/services")) return json(DATA.services || []);
    if (p.endsWith("/api/next-slot")) { var sv = service(q.get("service_id")); return json({ slot: sv ? nextSlot(sv.duration_minutes) : null }); }
    if (p.endsWith("/api/availability")) {
      var s2 = service(q.get("service_id")), st = dayStatus(q.get("date"));
      if (!st.open) return json({ open: false, reason: st.reason, label: st.label || "", slots: [] });
      return json({ open: true, slots: slots(q.get("date"), s2 ? s2.duration_minutes : 30) });
    }
    if (p.endsWith("/api/month-status")) {
      var y = +q.get("year"), mo = +q.get("month"), n = new Date(y, mo, 0).getDate(), res = {};
      for (var day = 1; day <= n; day++) { var key = y + "-" + pad(mo) + "-" + pad(day); res[key] = dayStatus(key); }
      return json(res);
    }
    if (p.endsWith("/api/waitlist")) return json({ ok: true, message: "נרשמת לרשימת ההמתנה (בדמו זה לא נשמר)" });
    if (p.endsWith("/api/book")) {
      var body = {}; try { body = JSON.parse((init && init.body) || "{}"); } catch (e) {}
      if (!window.IS_LOGGED_IN) {
        if (!body.full_name || body.full_name.trim().length < 2) return json({ ok: false, field: "fullName", error: "נא להזין שם מלא" });
        if (!/^0\d{8,9}$/.test((body.phone || "").replace(/[\s-]/g, ""))) return json({ ok: false, field: "phone", error: "מספר טלפון לא תקין (לדוגמה 0501234567)" });
      }
      var sv3 = service(body.service_id) || {};
      var appt = { service_name: sv3.name, price: sv3.price, date: body.date, start_time: body.start_time,
        end_time: hhmm(mins(body.start_time) + (sv3.duration_minutes || 30)), customer_name: body.full_name || "אורח" };
      try { sessionStorage.setItem("demoAppt", JSON.stringify(appt)); } catch (e) {}
      return json({ ok: true, appointment_id: 1, redirect: "confirmation.html" });
    }
    var m = p.match(/\/admin\/api\/appointments\/(\d+)$/);
    if (m) {
      var a = (DATA.appointments || []).filter(function (x) { return String(x.id) === m[1]; })[0];
      return a ? json(shifted(a)) : json({ error: "not_found" }, 404);
    }
    if (p.endsWith("/admin/api/appointments")) {
      var from = q.get("start"), to = q.get("end");
      return json((DATA.appointments || []).map(shifted).filter(function (x) { return x.date >= from && x.date <= to; }));
    }
    if (/\/admin\/api\/appointments\/\d+\/move$/.test(p)) return json({ ok: true });
    if (p.indexOf("/admin/api/day-status") > -1) return json(dayStatus(q.get("date")));
    return realFetch ? realFetch(input, init) : Promise.reject(new Error("offline demo"));
  };
})();
