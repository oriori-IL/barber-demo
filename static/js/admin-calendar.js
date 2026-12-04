(function () {
  "use strict";

  const DOW = window.WEEKDAY_NAMES_HE || ["ראשון","שני","שלישי","רביעי","חמישי","שישי","שבת"];
  const HE_MONTHS = ["ינואר","פברואר","מרץ","אפריל","מאי","יוני","יולי","אוגוסט","ספטמבר","אוקטובר","נובמבר","דצמבר"];
  const STATUS_LABEL = {confirmed:"מאושר", completed:"הושלם", cancelled:"בוטל", no_show:"לא הגיע/ה"};

  const state = { view: "month", anchor: new Date(), appts: [], dayStatusCache: {} };

  function pad2(n){ return String(n).padStart(2,"0"); }
  function toDateStr(d){ return `${d.getFullYear()}-${pad2(d.getMonth()+1)}-${pad2(d.getDate())}`; }
  function sameDay(a,b){ return toDateStr(a) === toDateStr(b); }

  async function fetchAppts(startStr, endStr) {
    const res = await fetch(`/admin/api/appointments?start=${startStr}&end=${endStr}`);
    return res.json();
  }

  async function fetchMonthStatus(year, month) {
    const key = `${year}-${pad2(month)}`;
    if (state.dayStatusCache[key]) return state.dayStatusCache[key];
    const res = await fetch(`/api/month-status?year=${year}&month=${month}`);
    const data = await res.json();
    state.dayStatusCache[key] = data;
    return data;
  }

  function apptsForDate(dateStr) {
    return state.appts.filter((a) => a.date === dateStr).sort((a,b)=> a.start_time.localeCompare(b.start_time));
  }

  function toMinutes(hhmm) {
    const [h, m] = hhmm.split(":").map(Number);
    return h * 60 + m;
  }

  // Genuinely overlapping appointments (e.g. created manually without a
  // conflict check) can't just stack on top of each other - that renders as
  // illegible, overlapping text. This groups appointments into clusters of
  // mutually-overlapping intervals and assigns each one a side-by-side column
  // within its cluster, so overlapping bookings stay readable. Appointments
  // that don't overlap anything (the common case) each get the full width.
  function assignColumns(appts) {
    const sorted = [...appts].sort((a, b) => a.start_time.localeCompare(b.start_time));
    const layout = new Map();
    let cluster = [];
    let clusterMaxEnd = -1;

    function flushCluster() {
      if (!cluster.length) return;
      const columns = []; // each entry: end time (minutes) of the last appt placed in that column
      const colOf = new Map();
      cluster.forEach((a) => {
        const start = toMinutes(a.start_time);
        const end = toMinutes(a.end_time);
        let placed = false;
        for (let i = 0; i < columns.length; i++) {
          if (columns[i] <= start) { columns[i] = end; colOf.set(a.id, i); placed = true; break; }
        }
        if (!placed) { columns.push(end); colOf.set(a.id, columns.length - 1); }
      });
      const totalCols = columns.length;
      cluster.forEach((a) => layout.set(a.id, { col: colOf.get(a.id), cols: totalCols }));
      cluster = [];
      clusterMaxEnd = -1;
    }

    sorted.forEach((a) => {
      const start = toMinutes(a.start_time);
      const end = toMinutes(a.end_time);
      if (cluster.length === 0 || start < clusterMaxEnd) {
        cluster.push(a);
        clusterMaxEnd = Math.max(clusterMaxEnd, end);
      } else {
        flushCluster();
        cluster.push(a);
        clusterMaxEnd = end;
      }
    });
    flushCluster();
    return layout;
  }

  // ------------------------------------------------------------------
  // TOOLBAR
  // ------------------------------------------------------------------
  function setTitle() {
    const el = document.getElementById("calTitle");
    if (state.view === "month") {
      el.textContent = `${HE_MONTHS[state.anchor.getMonth()]} ${state.anchor.getFullYear()}`;
    } else if (state.view === "week") {
      const start = startOfWeek(state.anchor);
      const end = new Date(start); end.setDate(end.getDate() + 6);
      el.textContent = `${start.getDate()} ${HE_MONTHS[start.getMonth()]} – ${end.getDate()} ${HE_MONTHS[end.getMonth()]}`;
    } else {
      el.textContent = `${DOW[state.anchor.getDay()]}, ${state.anchor.getDate()} ${HE_MONTHS[state.anchor.getMonth()]} ${state.anchor.getFullYear()}`;
    }
  }

  function startOfWeek(d) {
    const r = new Date(d);
    r.setDate(r.getDate() - r.getDay());
    r.setHours(0,0,0,0);
    return r;
  }

  document.getElementById("calPrev").addEventListener("click", () => nav(-1));
  document.getElementById("calNext").addEventListener("click", () => nav(1));
  document.getElementById("calToday").addEventListener("click", () => { state.anchor = new Date(); render(); });
  document.querySelectorAll(".cal-views button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".cal-views button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.view = btn.dataset.view;
      render();
    });
  });

  function nav(dir) {
    const d = new Date(state.anchor);
    if (state.view === "month") d.setMonth(d.getMonth() + dir);
    else if (state.view === "week") d.setDate(d.getDate() + dir * 7);
    else d.setDate(d.getDate() + dir);
    state.anchor = d;
    render();
  }

  // ------------------------------------------------------------------
  // RENDER DISPATch
  // ------------------------------------------------------------------
  async function render() {
    setTitle();
    const root = document.getElementById("calRoot");
    root.innerHTML = '<div class="skeleton" style="height:400px;"></div>';
    if (state.view === "month") await renderMonth(root);
    else if (state.view === "week") await renderWeek(root);
    else await renderDay(root);
  }

  // ------------------------------------------------------------------
  // MONTH VIEW
  // ------------------------------------------------------------------
  async function renderMonth(root) {
    const year = state.anchor.getFullYear(), month = state.anchor.getMonth();
    const firstOfMonth = new Date(year, month, 1);
    const gridStart = startOfWeek(firstOfMonth);
    const cells = [];
    for (let i = 0; i < 42; i++) { const d = new Date(gridStart); d.setDate(d.getDate() + i); cells.push(d); }

    const rangeStart = toDateStr(cells[0]), rangeEnd = toDateStr(cells[41]);
    const [appts, statusThis] = await Promise.all([
      fetchAppts(rangeStart, rangeEnd),
      fetchMonthStatus(year, month + 1),
    ]);
    state.appts = appts;
    // also fetch adjacent months' status for leading/trailing days
    const prevM = new Date(year, month, 0), nextM = new Date(year, month + 1, 1);
    await Promise.all([
      fetchMonthStatus(prevM.getFullYear(), prevM.getMonth() + 1),
      fetchMonthStatus(nextM.getFullYear(), nextM.getMonth() + 1),
    ]);

    const today = new Date();
    let html = '<div class="cal-month-grid">';
    DOW.forEach((d) => html += `<div class="cal-day-head">${d}</div>`);
    cells.forEach((d) => {
      const dateStr = toDateStr(d);
      const key = `${d.getFullYear()}-${pad2(d.getMonth()+1)}`;
      const status = (state.dayStatusCache[key] || {})[dateStr];
      const closed = status && status.open === false;
      const otherMonth = d.getMonth() !== month;
      const isToday = sameDay(d, today);
      const dayAppts = apptsForDate(dateStr).filter(a => a.status !== 'cancelled');
      const shown = dayAppts.slice(0, 3);
      html += `<div class="cal-day-cell ${otherMonth ? 'other-month' : ''} ${isToday ? 'today' : ''} ${closed ? 'closed-day' : ''}" data-date="${dateStr}">
        <div class="cal-day-num">${d.getDate()}</div>
        ${shown.map(a => `<div class="cal-appt-chip ${a.status}" draggable="true" data-id="${a.id}">${a.start_time} ${a.customer_name}</div>`).join("")}
        ${dayAppts.length > 3 ? `<div class="cal-more">+${dayAppts.length - 3} נוספים</div>` : ""}
      </div>`;
    });
    html += "</div>";
    root.innerHTML = html;

    // click day cell -> jump to day view
    root.querySelectorAll(".cal-day-cell").forEach((cell) => {
      cell.addEventListener("click", (e) => {
        if (e.target.closest(".cal-appt-chip")) return;
        state.anchor = new Date(cell.dataset.date + "T00:00:00");
        state.view = "day";
        document.querySelectorAll(".cal-views button").forEach((b) => b.classList.toggle("active", b.dataset.view === "day"));
        render();
      });
      cell.addEventListener("dragover", (e) => e.preventDefault());
      cell.addEventListener("drop", (e) => {
        e.preventDefault();
        const id = e.dataTransfer.getData("text/plain");
        moveAppointment(id, cell.dataset.date, null);
      });
    });
    root.querySelectorAll(".cal-appt-chip").forEach((chip) => {
      chip.addEventListener("click", (e) => { e.stopPropagation(); openModal(chip.dataset.id); });
      chip.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", chip.dataset.id); });
    });
  }

  // ------------------------------------------------------------------
  // WEEK VIEW
  // ------------------------------------------------------------------
  const DAY_START_HOUR = 8, DAY_END_HOUR = 22;

  async function renderWeek(root) {
    const start = startOfWeek(state.anchor);
    const days = [];
    for (let i = 0; i < 7; i++) { const d = new Date(start); d.setDate(d.getDate() + i); days.push(d); }
    const appts = await fetchAppts(toDateStr(days[0]), toDateStr(days[6]));
    state.appts = appts;

    let html = '<div class="cal-week-grid">';
    html += `<div class="cal-week-col-head" style="border-right:none;"></div>`;
    days.forEach((d) => {
      const today = sameDay(d, new Date());
      html += `<div class="cal-week-col-head" style="${today ? 'color:var(--a-accent-strong);' : ''}">${DOW[d.getDay()]}<br>${d.getDate()}</div>`;
    });
    for (let h = DAY_START_HOUR; h < DAY_END_HOUR; h++) {
      html += `<div class="cal-hour-label">${pad2(h)}:00</div>`;
      days.forEach((d) => {
        html += `<div class="cal-slot-cell" data-date="${toDateStr(d)}" data-hour="${h}"></div>`;
      });
    }
    html += "</div>";
    root.innerHTML = html;

    days.forEach((d) => {
      const dateStr = toDateStr(d);
      const dayAppts = apptsForDate(dateStr).filter(a => a.status !== 'cancelled');
      const layout = assignColumns(dayAppts);
      dayAppts.forEach((a) => {
        const block = document.createElement("div");
        block.className = `cal-week-appt ${a.status}`;
        block.dataset.id = a.id;
        block.textContent = `${a.start_time} ${a.customer_name}`;
        block.addEventListener("click", () => openModal(a.id));
        const pos = layout.get(a.id) || { col: 0, cols: 1 };
        // Position using an overlay column instead (simpler + robust)
        placeInDayColumn(root, dateStr, a, block, DAY_START_HOUR, DAY_END_HOUR, pos.col, pos.cols);
      });
    });
  }

  function placeInDayColumn(root, dateStr, appt, block, startHour, endHour, colIndex, totalCols) {
    // Build (once) an absolutely-positioned overlay per day-column for accurate placement
    let overlay = root.querySelector(`.day-overlay[data-date="${dateStr}"]`);
    if (!overlay) {
      const firstCell = root.querySelector(`.cal-slot-cell[data-date="${dateStr}"]`);
      if (!firstCell) return;
      const columnCells = root.querySelectorAll(`.cal-slot-cell[data-date="${dateStr}"]`);
      const top = firstCell.offsetTop;
      let height = 0;
      columnCells.forEach((c) => height += c.offsetHeight);
      overlay = document.createElement("div");
      overlay.className = "day-overlay";
      overlay.dataset.date = dateStr;
      overlay.style.position = "absolute";
      overlay.style.top = top + "px";
      overlay.style.left = firstCell.offsetLeft + "px";
      overlay.style.width = firstCell.offsetWidth + "px";
      overlay.style.height = height + "px";
      overlay.style.pointerEvents = "none";
      root.style.position = "relative";
      root.appendChild(overlay);
    }
    const [sh, sm] = appt.start_time.split(":").map(Number);
    const [eh, em] = appt.end_time.split(":").map(Number);
    const totalMin = (endHour - startHour) * 60;
    const startMin = Math.max(0, (sh - startHour) * 60 + sm);
    const endMin = Math.min(totalMin, (eh - startHour) * 60 + em);
    const topPct = startMin / totalMin * 100;
    const heightPct = Math.max(3, (endMin - startMin) / totalMin * 100);
    block.style.position = "absolute";
    // A small fixed-pixel inset (on top of the percentage position) opens up a
    // real visual gap between back-to-back appointments, which touch exactly
    // at the boundary when using percentages alone.
    block.style.top = `calc(${topPct}% + 3px)`;
    block.style.height = `calc(${heightPct}% - 6px)`;

    const cols = Math.max(1, totalCols || 1);
    const idx = colIndex || 0;
    if (cols === 1) {
      block.style.left = "3px"; block.style.right = "3px";
    } else {
      // Genuinely overlapping appointments (e.g. double-booked manually) are
      // placed side by side instead of on top of each other.
      const overlayWidth = overlay.offsetWidth || parseFloat(overlay.style.width) || 0;
      const gap = 3;
      const colWidth = Math.max(20, (overlayWidth - gap * (cols + 1)) / cols);
      block.style.left = `${gap + idx * (colWidth + gap)}px`;
      block.style.width = `${colWidth}px`;
      block.style.right = "auto";
    }
    block.style.pointerEvents = "auto";
    overlay.appendChild(block);
  }

  // ------------------------------------------------------------------
  // DAY VIEW
  // ------------------------------------------------------------------
  async function renderDay(root) {
    const dateStr = toDateStr(state.anchor);
    const appts = await fetchAppts(dateStr, dateStr);
    state.appts = appts;

    let html = '<div class="cal-day-grid">';
    for (let h = DAY_START_HOUR; h < DAY_END_HOUR; h++) {
      html += `<div class="cal-hour-label">${pad2(h)}:00</div><div class="cal-slot-cell" data-date="${dateStr}" data-hour="${h}"></div>`;
    }
    html += "</div>";
    root.innerHTML = html;

    const dayAppts = apptsForDate(dateStr).filter(a => a.status !== 'cancelled');
    const layout = assignColumns(dayAppts);
    dayAppts.forEach((a) => {
      const [sh, sm] = a.start_time.split(":").map(Number);
      const [eh, em] = a.end_time.split(":").map(Number);
      const durationMin = (eh * 60 + em) - (sh * 60 + sm);
      const pos = layout.get(a.id) || { col: 0, cols: 1 };
      const block = document.createElement("div");
      block.className = `cal-week-appt ${a.status}`;
      block.dataset.id = a.id;
      if (durationMin < 45 || pos.cols > 1) {
        // Short appointments - or ones squeezed side by side with an
        // overlapping appointment - don't have room for two lines of text,
        // so keep it to one truncated line instead of overlapping.
        block.innerHTML = `<strong class="ltr-num">${a.start_time}</strong> ${a.customer_name} · ${a.service_name}`;
        block.classList.add("compact");
      } else {
        block.innerHTML = `<strong class="ltr-num">${a.start_time}–${a.end_time}</strong><br>${a.customer_name} · ${a.service_name}`;
      }
      block.style.fontSize = "12.5px";
      block.addEventListener("click", () => openModal(a.id));
      placeInDayColumn(root, dateStr, a, block, DAY_START_HOUR, DAY_END_HOUR, pos.col, pos.cols);
    });
  }

  // ------------------------------------------------------------------
  // MODAL
  // ------------------------------------------------------------------
  async function openModal(id) {
    const res = await fetch(`/admin/api/appointments/${id}`);
    const a = await res.json();
    if (a.error) return;
    document.getElementById("modalBody").innerHTML = `
      <div style="display:flex; align-items:center; gap:12px; margin-bottom:16px;">
        <span class="avatar-circle">${a.customer_name[0]}</span>
        <div><div style="font-weight:700;">${a.customer_name}</div><div class="muted">${a.customer_phone}</div></div>
        <span class="a-badge a-badge-${a.status}" style="margin-right:auto;">${STATUS_LABEL[a.status] || a.status}</span>
      </div>
      <div class="a-field"><label>שירות</label><div>${a.service_name}</div></div>
      <div class="a-field-row">
        <div class="a-field"><label>תאריך</label><div>${a.date}</div></div>
        <div class="a-field"><label>שעה</label><div class="ltr-num">${a.start_time} – ${a.end_time}</div></div>
      </div>
      <div class="a-field"><label>מחיר</label><div>₪${Math.round(a.price)}</div></div>
      <a href="/admin/appointments/${a.id}" class="a-btn a-btn-primary" style="width:100%; margin-top:8px;">עריכה מלאה</a>
    `;
    document.getElementById("apptModal").style.display = "flex";
  }
  document.getElementById("modalClose").addEventListener("click", () => {
    document.getElementById("apptModal").style.display = "none";
  });
  document.getElementById("apptModal").addEventListener("click", (e) => {
    if (e.target.id === "apptModal") e.currentTarget.style.display = "none";
  });

  // ------------------------------------------------------------------
  // MOVE (drag & drop reschedule, month view)
  // ------------------------------------------------------------------
  async function moveAppointment(id, dateStr, startTime) {
    const appt = state.appts.find((a) => String(a.id) === String(id));
    const body = { date: dateStr, start_time: startTime || (appt ? appt.start_time : null) };
    const res = await fetch(`/admin/api/appointments/${id}/move`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!data.ok) { alert(data.error || "לא ניתן להעביר את התור למועד זה"); }
    render();
  }

  render();
})();
