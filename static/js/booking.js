(function () {
  "use strict";

  const state = {
    services: [],
    selectedService: null,
    selectedDate: null,
    selectedTime: null,
    monthStatus: {}, // "YYYY-MM" -> { "YYYY-MM-DD": {open, reason, label} }
  };

  const HE_MONTHS_SHORT = ["ינו", "פבר", "מרץ", "אפר", "מאי", "יונ", "יול", "אוג", "ספט", "אוק", "נוב", "דצמ"];
  const HE_DOW_SHORT = ["א", "ב", "ג", "ד", "ה", "ו", "ש"];

  function pad2(n) { return String(n).padStart(2, "0"); }
  function toDateStr(d) { return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }

  function fmtPrice(p) { return "₪" + Math.round(p); }

  // ------------------------------------------------------------------
  // STEP NAVIGATION
  // ------------------------------------------------------------------
  function goToStep(n) {
    for (let i = 1; i <= 4; i++) {
      const panel = document.getElementById("panel-" + i);
      if (panel) panel.style.display = i === n ? "" : "none";
      const step = document.querySelector(`.step[data-step="${i}"]`);
      if (step) {
        step.classList.toggle("active", i === n);
        step.classList.toggle("done", i < n);
      }
    }
    window.scrollTo({ top: document.getElementById("stepper").offsetTop - 20, behavior: "smooth" });
  }

  document.querySelectorAll("[data-back]").forEach((btn) => {
    btn.addEventListener("click", () => goToStep(parseInt(btn.dataset.back, 10)));
  });

  // ------------------------------------------------------------------
  // STEP 1: SERVICES
  // ------------------------------------------------------------------
  function renderServices() {
    const list = document.getElementById("servicesList");
    if (!state.services.length) {
      list.innerHTML = '<div class="empty-state"><div class="glyph">✂️</div>אין כרגע שירותים זמינים.</div>';
      return;
    }
    list.innerHTML = state.services.map((s) => `
      <div class="service-pick" data-id="${s.id}">
        <div>
          <div class="name">${s.name}</div>
          <div class="meta">⏱ ${s.duration_minutes} דקות</div>
        </div>
        <div class="price">${fmtPrice(s.price)}</div>
      </div>
    `).join("");

    list.querySelectorAll(".service-pick").forEach((el) => {
      el.addEventListener("click", () => selectService(parseInt(el.dataset.id, 10)));
    });

    const params = new URLSearchParams(window.location.search);
    const preselect = params.get("service");
    if (preselect) {
      Promise.resolve(selectService(parseInt(preselect, 10))).then(() => {
        const date = params.get("date") || "";
        if (/^\d{4}-\d{2}-\d{2}$/.test(date)) pickDate(date);
      });
    }
  }

  function selectService(id) {
    const svc = state.services.find((s) => s.id === id);
    if (!svc) return;
    state.selectedService = svc;
    document.querySelectorAll(".service-pick").forEach((el) => {
      el.classList.toggle("selected", parseInt(el.dataset.id, 10) === id);
    });
    state.selectedDate = null;
    state.selectedTime = null;
    document.getElementById("toStep3").disabled = true;
    document.getElementById("slotNotice").style.display = "none";
    document.getElementById("waitlistBox").style.display = "none";
    document.getElementById("timeSlots").innerHTML = '<div class="empty-state"><div class="glyph">📅</div>בחר/י תאריך כדי לראות שעות פנויות</div>';
    goToStep(2);
    loadNextSlot();
    return renderDateStrip();
  }

  // Nearest free slot for the chosen service - one tap selects it.
  async function loadNextSlot() {
    const btn = document.getElementById("nextSlot");
    const serviceId = state.selectedService.id;
    btn.style.display = "none";
    const res = await fetch(`/api/next-slot?service_id=${serviceId}`);
    const { slot } = await res.json();
    if (!slot || state.selectedService.id !== serviceId) return;
    btn.textContent = `התור הפנוי הקרוב: ${slot.day_label} בשעה ${slot.time}`;
    btn.style.display = "";
    btn.onclick = () => pickDate(slot.date, slot.time);
  }

  async function pickDate(dateStr, time) {
    const pill = document.querySelector(`.date-pill[data-date="${dateStr}"]:not(.disabled)`);
    if (!pill) return;
    await selectDate(dateStr, pill);
    if (!time) return;
    const slot = [...document.querySelectorAll(".time-slot")].find((s) => s.textContent === time);
    if (slot) slot.click();
  }

  fetch("/api/services").then((r) => r.json()).then((data) => {
    state.services = data;
    renderServices();
  });

  // ------------------------------------------------------------------
  // STEP 2: DATE
  // ------------------------------------------------------------------
  async function ensureMonthStatus(year, month) {
    const key = `${year}-${pad2(month)}`;
    if (state.monthStatus[key]) return state.monthStatus[key];
    const res = await fetch(`/api/month-status?year=${year}&month=${month}`);
    const data = await res.json();
    state.monthStatus[key] = data;
    return data;
  }

  async function renderDateStrip() {
    const strip = document.getElementById("dateStrip");
    strip.innerHTML = "";
    const today = new Date();
    const days = [];
    // Matches MAX_BOOKING_DAYS_AHEAD in utils/availability.py (passed in by the template).
    const maxDays = window.MAX_BOOKING_DAYS || 14;
    for (let i = 0; i <= maxDays; i++) {
      const d = new Date(today);
      d.setDate(d.getDate() + i);
      days.push(d);
    }
    const months = new Set(days.map((d) => `${d.getFullYear()}-${d.getMonth() + 1}`));
    await Promise.all([...months].map((m) => {
      const [y, mo] = m.split("-");
      return ensureMonthStatus(y, mo);
    }));

    days.forEach((d) => {
      const dateStr = toDateStr(d);
      const key = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}`;
      const status = (state.monthStatus[key] || {})[dateStr];
      const closed = status && status.open === false;
      const pill = document.createElement("div");
      pill.className = "date-pill" + (closed ? " disabled" : "");
      pill.dataset.date = dateStr;
      pill.innerHTML = `<div class="dow">${HE_DOW_SHORT[(d.getDay() + 0) % 7]}</div><div class="dom">${d.getDate()}</div><div class="mon">${HE_MONTHS_SHORT[d.getMonth()]}</div>`;
      if (!closed) {
        pill.addEventListener("click", () => selectDate(dateStr, pill));
      }
      strip.appendChild(pill);
    });
  }

  function selectDate(dateStr, pillEl) {
    state.selectedDate = dateStr;
    state.selectedTime = null;
    document.querySelectorAll(".date-pill").forEach((p) => p.classList.remove("selected"));
    pillEl.classList.add("selected");
    document.getElementById("slotNotice").style.display = "none";
    return loadSlots();
  }

  function showWaitlist(text) {
    const btn = document.getElementById("joinWaitlist");
    document.getElementById("waitlistText").textContent = text;
    btn.style.display = "";
    btn.disabled = false;
    document.getElementById("waitlistBox").style.display = "";
  }

  document.getElementById("joinWaitlist")?.addEventListener("click", async () => {
    const btn = document.getElementById("joinWaitlist");
    const text = document.getElementById("waitlistText");
    const date = state.selectedDate;
    btn.disabled = true;
    try {
      const res = await fetch("/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ service_id: state.selectedService.id, date }),
      });
      const data = await res.json();
      if (state.selectedDate !== date) return;
      if (data.ok) {
        text.textContent = 'נוספת לרשימת ההמתנה ✓ אם יתפנה מקום, זה יופיע ב"התורים שלי".';
        btn.style.display = "none";
        return;
      }
      text.textContent = data.error || "אירעה שגיאה, נסה/י שוב.";
    } catch (e) {
      text.textContent = "בעיית תקשורת. נסה/י שוב.";
    }
    btn.disabled = false;
  });

  async function loadSlots() {
    const container = document.getElementById("timeSlots");
    const date = state.selectedDate;
    state.selectedTime = null;
    document.getElementById("toStep3").disabled = true;
    document.getElementById("waitlistBox").style.display = "none";
    container.innerHTML = '<div class="skeleton" style="height:44px;"></div>';
    const res = await fetch(`/api/availability?date=${date}&service_id=${state.selectedService.id}`);
    const data = await res.json();
    if (state.selectedDate !== date) return; // another date was picked meanwhile
    if (!data.open || !data.slots || !data.slots.length) {
      container.innerHTML = `<div class="empty-state"><div class="glyph">🗓️</div>אין תורים פנויים בתאריך הזה.</div>`;
      if (data.open) showWaitlist("אפשר לבחור תאריך אחר, או להמתין שיתפנה מקום בתאריך הזה.");
      return;
    }
    container.innerHTML = '<div class="time-grid"></div>';
    const grid = container.querySelector(".time-grid");
    data.slots.forEach((t) => {
      const el = document.createElement("div");
      el.className = "time-slot";
      el.textContent = t;
      el.addEventListener("click", () => {
        state.selectedTime = t;
        grid.querySelectorAll(".time-slot").forEach((s) => s.classList.remove("selected"));
        el.classList.add("selected");
        document.getElementById("toStep3").disabled = false;
      });
      grid.appendChild(el);
    });
  }

  document.getElementById("toStep3")?.addEventListener("click", () => {
    renderSummary();
    goToStep(3);
  });

  // ------------------------------------------------------------------
  // STEP 3: DETAILS
  // ------------------------------------------------------------------
  function heDate(dateStr) {
    const [y, m, d] = dateStr.split("-").map(Number);
    const dt = new Date(y, m - 1, d);
    const weekdays = ["יום ראשון", "יום שני", "יום שלישי", "יום רביעי", "יום חמישי", "יום שישי", "יום שבת"];
    const months = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"];
    return `${weekdays[dt.getDay()]}, ${dt.getDate()} ב${months[dt.getMonth()]}`;
  }

  function renderSummary() {
    const svc = state.selectedService;
    document.getElementById("summaryBox").innerHTML = `
      <div class="summary-row"><span>שירות</span><b>${svc.name}</b></div>
      <div class="summary-row"><span>משך</span><b>${svc.duration_minutes} דקות</b></div>
      <div class="summary-row"><span>תאריך</span><b>${heDate(state.selectedDate)}</b></div>
      <div class="summary-row"><span>שעה</span><b>${state.selectedTime}</b></div>
      <div class="summary-row"><span>מחיר</span><b>${fmtPrice(svc.price)}</b></div>
    `;
  }

  const createAccountCb = document.getElementById("createAccount");
  createAccountCb?.addEventListener("change", () => {
    document.getElementById("passwordField").style.display = createAccountCb.checked ? "" : "none";
  });

  function showFieldError(id, msg) {
    const el = document.getElementById("err-" + id);
    if (el) { el.textContent = msg; el.style.display = msg ? "block" : "none"; }
  }

  document.getElementById("submitBooking")?.addEventListener("click", async () => {
    const btn = document.getElementById("submitBooking");
    document.getElementById("bookError").style.display = "none";
    ["fullName", "phone", "password"].forEach((f) => showFieldError(f, ""));

    const payload = {
      service_id: state.selectedService.id,
      date: state.selectedDate,
      start_time: state.selectedTime,
    };

    if (!window.IS_LOGGED_IN) {
      payload.full_name = (document.getElementById("fullName") || {}).value || "";
      payload.phone = (document.getElementById("phone") || {}).value || "";
      payload.email = (document.getElementById("email") || {}).value || "";
      payload.create_account = createAccountCb ? createAccountCb.checked : false;
      payload.password = (document.getElementById("password") || {}).value || "";
    }

    btn.disabled = true;
    btn.textContent = "רגע, קובעים תור...";
    try {
      const res = await fetch("/api/book", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (data.ok) {
        window.location.href = data.redirect;
        return;
      }
      if (data.field) {
        showFieldError(data.field, data.error);
      } else {
        document.getElementById("bookError").textContent = data.error || "אירעה שגיאה, נסה/י שוב.";
        document.getElementById("bookError").style.display = "block";
      }
      if (data.conflict) {
        // slot got taken, or its hour passed, while filling the form - refresh availability
        loadNextSlot();
        await loadSlots();
        const notice = document.getElementById("slotNotice");
        notice.textContent = data.error;
        notice.style.display = "";
        document.getElementById("bookError").style.display = "none";
        goToStep(2);
      }
    } catch (e) {
      document.getElementById("bookError").textContent = "בעיית תקשורת. נסה/י שוב.";
      document.getElementById("bookError").style.display = "block";
    } finally {
      btn.disabled = false;
      btn.textContent = "אישור הזמנה";
    }
  });
})();
