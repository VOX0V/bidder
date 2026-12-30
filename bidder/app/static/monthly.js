(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var DAY_W = 46, LANE_H = 26;
  var DOW = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var trips = [], selected = new Set(), offDays = new Set(), marks = {}, minGap = null, selTrips = [], vac = {}, vacColors = {}, preview = new Set(), months = [], openKey = null, pickFrom = null, pickTo = null, dayTypes = [], onColor = "#ffd54a", followMonth = false, lastFocus = null;

  function dayNumber(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text || "");
    if (!m) return null;
    var month = Number(m[2]), day = Number(m[3]);
    if (month < 1 || month > 12 || day < 1 || day > 31) return null;
    return Math.floor(Date.UTC(Number(m[1]), month - 1, day) / 86400000);
  }

  function dateOf(n) { return new Date(n * 86400000); }

  function two(n) { return String(n).padStart(2, "0"); }

  function dayText(n) {
    var d = dateOf(n);
    return d.getUTCFullYear() + "-" + two(d.getUTCMonth() + 1) + "-" + two(d.getUTCDate());
  }

  function touchesOff(t) {
    for (var i = t.start; i < t.start + t.span; i++) if (offDays.has(i)) return true;
    return false;
  }

  /* "2027-01-13T07:50" -> minutes since the epoch (local clock, only differences matter) */
  function stampMinutes(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(text || "");
    return m ? Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5])) / 60000 : null;
  }

  /* trips too close to a selected trip: less than minGap minutes between the end of one and the start of the other */
  function tooClose(t) {
    if (!minGap || selected.has(t.trip_key) || t.ws == null) return false;
    for (var i = 0; i < selTrips.length; i++) {
      var s = selTrips[i];
      if (t.ws < s.we + minGap && s.ws < t.we + minGap) return true;
    }
    return false;
  }

  function markOf(t) { return marks[t.month + "|" + t.trip_id]; }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  /* ---- filters (same rules as before, now applied to the monthly table) ---- */

  function num(id) {
    var v = $(id).value.trim();
    if (v === "") return null;
    var n = Number(v);
    return isNaN(n) ? null : n;
  }

  function tripFilter(d) {
    var minCredit = num("f-credit"), maxDuty = num("f-duty"), minDays = num("f-min-days"), maxDays = num("f-max-days");
    if (minCredit != null && (d.trip_credit == null || d.trip_credit < minCredit * 60)) return false;
    if (maxDuty != null && (d.trip_duty == null || d.trip_duty > maxDuty * 60)) return false;
    if (minDays != null && (d.trip_days == null || d.trip_days < minDays)) return false;
    if (maxDays != null && (d.trip_days == null || d.trip_days > maxDays)) return false;
    var dest = $("f-dest").value.trim().toUpperCase();
    if (dest && (d.trip_airports || "").split(" ").indexOf(dest) < 0) return false;
    var dow = $("f-dow").value;
    if (dow && window.bidder.weekday(d.trip_start) !== dow) return false;
    if ($("f-layover").checked && !d.trip_layover) return false;
    if ($("f-usa").checked && !d.trip_usa) return false;
    return true;
  }

  /* ---- calendar: every month of the years that have data, one below the other ---- */

  function buildMonths() {
    var years = new Set();
    trips.forEach(function (t) {
      if (t.start == null) return;
      years.add(dateOf(t.start).getUTCFullYear());
      years.add(dateOf(t.start + t.span - 1).getUTCFullYear());
    });
    Object.keys(vac).forEach(function (day) { years.add(Number(day.slice(0, 4))); });
    var box = $("mt-months");
    box.replaceChildren();
    months = [];
    Array.from(years).sort().forEach(function (year) {
      for (var m = 0; m < 12; m++) {
        var month = { first: Date.UTC(year, m, 1) / 86400000, n: new Date(Date.UTC(year, m + 1, 0)).getUTCDate() };
        month.title = el("h2", "mt-month-title", MONTHS[m] + " " + year);
        month.key = year + "-" + two(m + 1);
        box.appendChild(month.title);
        var scroll = el("div", "mt-scroll"), inner = el("div", "mt-inner");
        month.head = el("div", "mt-head");
        month.body = el("div", "mt-body");
        inner.appendChild(month.head); inner.appendChild(month.body);
        scroll.appendChild(inner); box.appendChild(scroll);
        months.push(month);
      }
    });
  }

  function setVacColor(node, n) {
    var code = vac[dayText(n)];
    if (!code) return null;
    node.classList.add("vac");
    node.style.setProperty("--vac", code === "ON" ? onColor : vacColors[code] || "#ff9800");
    return code;
  }

  function picked(n) { return pickFrom != null && n >= pickFrom && n <= pickTo; }

  function buildHead() {
    months.forEach(function (month) {
      var head = month.head;
      head.replaceChildren();
      head.style.gridTemplateColumns = "repeat(" + month.n + ", " + DAY_W + "px)";
      for (var i = 0; i < month.n; i++) {
        let n = month.first + i;
        var d = dateOf(n), wd = d.getUTCDay();
        let cell = el("button", "mt-day" + (wd === 0 || wd === 6 ? " we" : "") + (offDays.has(n) ? " off" : "") + (picked(n) ? " pick" : ""));
        cell.type = "button";
        cell.title = dayText(n) + (offDays.has(n) ? " (OFF)" : "");
        cell.addEventListener("click", function () { pickDay(n); });
        cell.appendChild(el("span", null, DOW[wd]));
        cell.appendChild(el("strong", null, two(d.getUTCDate())));
        var code = setVacColor(cell, n);
        if (code) { cell.appendChild(el("span", "mt-vac", code)); cell.title += " (" + code + ")"; }
        head.appendChild(cell);
      }
    });
  }

  /* ---- bands, packed into as few lines as possible; a trip crossing a month end is shown in both months ---- */

  function band(t, month) {
    var from = Math.max(t.start, month.first), to = Math.min(t.start + t.span, month.first + month.n);
    var node = el("button", "mt-band" + (selected.has(t.trip_key) ? " sel" : "") +
      (markOf(t) === "highlight" ? " hl" : "") + (markOf(t) === "hide" ? " hid" : "") +
      (t.ghost ? " ghost" : "") + (preview.has(t.trip_key) ? " prev" : "") +
      (t.start < month.first ? " cont-l" : "") + (t.start + t.span > to ? " cont-r" : ""), t.label);
    node.type = "button";
    node.title = t.trip_id + " · " + t.trip_start + (t.trip_end && t.trip_end !== t.trip_start ? " → " + t.trip_end : "");
    node.style.left = ((from - month.first) * DAY_W + 1) + "px";
    node.style.width = ((to - from) * DAY_W - 2) + "px";
    node.style.height = (LANE_H - 4) + "px";
    if (t.ghost) { node.disabled = true; node.tabIndex = -1; }
    else node.addEventListener("click", function () { openDetail(t.trip_key, node); });
    return node;
  }

  function render() {
    var placed = trips.filter(function (t) { return t.start != null; });
    var matching = placed.filter(tripFilter);
    selTrips = trips.filter(function (t) { return selected.has(t.trip_key) && t.ws != null; });
    var offFree = matching.filter(function (t) { return !touchesOff(t); });
    var visible = offFree.filter(function (t) { return selected.has(t.trip_key) || markOf(t) !== "hide"; });
    visible.forEach(function (t) { t.ghost = !preview.has(t.trip_key) && tooClose(t); });
    visible.sort(function (a, b) { return (a.start - b.start) || (b.span - a.span) || (a.order - b.order); });
    months.forEach(function (month) {
      var body = month.body, laneEnd = [], end = month.first + month.n;
      body.replaceChildren();
      body.style.width = month.n * DAY_W + "px";
      for (var i = 0; i < month.n; i++) {
        var n = month.first + i, wd = dateOf(n).getUTCDay();
        var col = el("div", "mt-col" + (wd === 0 || wd === 6 ? " we" : "") + (offDays.has(n) ? " off" : ""));
        col.style.left = i * DAY_W + "px";
        col.style.width = DAY_W + "px";
        setVacColor(col, n);
        body.appendChild(col);
      }
      visible.forEach(function (t) {                        /* sorted by start: continuing trips come first */
        if (t.start >= end || t.start + t.span <= month.first) return;
        var from = Math.max(t.start, month.first), lane = 0;
        while (lane < laneEnd.length && laneEnd[lane] > from) lane++;
        laneEnd[lane] = t.start + t.span;
        var node = band(t, month);
        node.style.top = (lane * LANE_H + 2) + "px";
        body.appendChild(node);
      });
      body.style.height = (Math.max(1, laneEnd.length) * LANE_H + 4) + "px";
    });
    var skipped = trips.length - placed.length;
    if (skipped > 0) $("msg").textContent = skipped + " trip(s) cannot be placed: no valid start date.";
  }

  /* ---- suggestion preview: the Suggest button is removed from the page for now; the server side (/api/suggest, suggest.yml) is kept ---- */

  function clearPreview() {
    preview = new Set();
  }

  /* ---- selection ---- */

  function updateStar() {
    var on = openKey != null && selected.has(openKey);
    var star = $("detail-star");
    star.textContent = on ? "★ Selected" : "☆ Select";
    star.setAttribute("aria-pressed", on ? "true" : "false");
  }

  function toggle(key) {
    var want = !selected.has(key);
    window.bidder.send("/api/selection", { trip_key: key, selected: want }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      if (want) selected.add(key); else selected.delete(key);
      clearPreview(); render(); updateStar();
      document.dispatchEvent(new Event("bidder:selection"));
      $("detail-msg").textContent = "";
    }).catch(function () { $("detail-msg").textContent = "Could not save your selection."; });
  }

  /* ---- details of a trip (popup or side panel, see monthly.details in fields.yml) ---- */

  function fill(key, d) {
    if (openKey !== key) return;
    $("detail-title").textContent = d.title;
    $("detail-msg").textContent = "";
    var summary = $("detail-summary");
    summary.replaceChildren();
    d.summary.forEach(function (item) {
      var box = el("div");
      box.appendChild(el("dt", null, item.label));
      box.appendChild(el("dd", null, item.value));
      summary.appendChild(box);
    });
    var head = $("detail-legs-head"), body = $("detail-legs");
    head.replaceChildren(); body.replaceChildren();
    if (d.columns.length) {
      var hr = el("tr");
      d.columns.forEach(function (c) { hr.appendChild(el("th", null, c)); });
      head.appendChild(hr);
      d.legs.forEach(function (leg) {
        var tr = el("tr");
        leg.forEach(function (v) { tr.appendChild(el("td", null, v)); });
        body.appendChild(tr);
      });
    }
  }

  function tripOf(key) {
    return trips.filter(function (x) { return x.trip_key === key; })[0] || null;
  }

  function updateMarks() {
    var t = openKey != null ? tripOf(openKey) : null, current = (t && markOf(t)) || "none";
    Array.prototype.forEach.call(document.querySelectorAll(".mark-row button"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-mark") === current ? "true" : "false");
    });
  }

  function setMark(mark) {
    var t = openKey != null ? tripOf(openKey) : null;
    if (!t) return;
    window.bidder.setMark(t.trip_id, t.month, mark).then(function () {
      if (mark === "none") delete marks[t.month + "|" + t.trip_id]; else marks[t.month + "|" + t.trip_id] = mark;
      updateMarks(); render();
      $("detail-msg").textContent = "";
    }).catch(function () { $("detail-msg").textContent = "Could not save the mark."; });
  }

  function openDetail(key, trigger) {
    openKey = key;
    updateMarks();
    lastFocus = trigger || document.activeElement;
    $("detail").hidden = false;
    $("detail-title").textContent = "";
    $("detail-msg").textContent = "Loading…";
    ["detail-summary", "detail-legs-head", "detail-legs"].forEach(function (id) { $(id).replaceChildren(); });
    updateStar();
    $("detail-close").focus();
    fetch("/api/trip?key=" + encodeURIComponent(key), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(function (d) { fill(key, d); })
      .catch(function () { if (openKey === key) $("detail-msg").textContent = "Could not load the trip."; });
  }

  function closeDetail() {
    $("detail").hidden = true;
    openKey = null;
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
    lastFocus = null;
  }

  /* ---- day types: click a day, then optionally a second one for a period; one type per day ---- */

  function dayCode(n) { return offDays.has(n) ? "OFF" : vac[dayText(n)] || ""; }

  function commonCode() {
    var code = dayCode(pickFrom);
    for (var n = pickFrom + 1; n <= pickTo; n++) if (dayCode(n) !== code) return null;
    return code;
  }

  function updateDayPanel() {
    $("day-panel").hidden = pickFrom == null;
    if (pickFrom == null) return;
    $("day-title").textContent = dayText(pickFrom) + (pickTo !== pickFrom ? " \u2192 " + dayText(pickTo) : "");
    var current = commonCode();
    Array.prototype.forEach.call($("day-types").children, function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-type") === current ? "true" : "false");
    });
  }

  /* first click: one day; second click: period up to that day; a third click starts again */
  var anchor = null;
  function pickDay(n) {
    if (anchor == null) { anchor = pickFrom = pickTo = n; }
    else { pickFrom = Math.min(anchor, n); pickTo = Math.max(anchor, n); anchor = null; }
    $("day-msg").textContent = "";
    buildHead(); updateDayPanel();
  }

  function closeDayPanel() {
    anchor = pickFrom = pickTo = null;
    buildHead(); updateDayPanel();
  }

  function setDayType(type) {
    if (pickFrom == null) return;
    var want = commonCode() === type ? "" : type;
    window.bidder.send("/api/day", { from: dayText(pickFrom), to: dayText(pickTo), type: want }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      return r.json();
    }).then(function (d) {
      d.days.forEach(function (text) {
        var n = dayNumber(text);
        offDays.delete(n); delete vac[text];
        if (want === "OFF") offDays.add(n); else if (want) vac[text] = want;
      });
      closeDayPanel(); render();
    }).catch(function () { $("day-msg").textContent = "Could not save the days."; });
  }

  /* two rows as requested; extra types of fields.yml follow */
  function buildDayButtons() {
    var rows = [["ON", "PDO", "GDO", "VAC"], ["OFF", "FAM", "SDO", "STT"]];
    var known = rows[0].concat(rows[1]);
    var extra = dayTypes.map(function (t) { return t.code; }).filter(function (c) { return known.indexOf(c) < 0; });
    var box = $("day-types");
    box.replaceChildren();
    known.concat(extra).forEach(function (code) {
      var b = el("button", "day-type", code);
      b.type = "button";
      b.setAttribute("data-type", code);
      b.style.setProperty("--vac", code === "ON" ? onColor : code === "OFF" ? "var(--danger)" : vacColors[code] || "#ff9800");
      b.addEventListener("click", function () { setDayType(code); });
      box.appendChild(b);
    });
  }

  /* ---- the view goes to the month chosen in the Filters bar ---- */

  function goToMonth() {
    var key = $("f-month").value;
    var month = months.filter(function (m) { return m.key === key; })[0];
    if (month) month.title.scrollIntoView({ block: "start" });
  }

  /* ---- start ---- */

  function init(payload) {
    window.bidderFilters.apply(payload.filters);
    payload.selected.forEach(function (k) { selected.add(k); });
    marks = payload.marks || {};
    minGap = payload.min_gap || null;
    vac = payload.vac || {};
    dayTypes = payload.vac_types || [];
    dayTypes.forEach(function (t) { vacColors[t.code] = t.color; });
    onColor = payload.on_color || onColor;
    buildDayButtons();
    if (payload.highlight_color) document.documentElement.style.setProperty("--hl", payload.highlight_color);
    (payload.off_days || []).forEach(function (day) { var n = dayNumber(day); if (n != null) offDays.add(n); });
    if (payload.config_error) $("msg").textContent = "The configuration is invalid; defaults are used. " + payload.config_error;
    var mode = payload.details === "panel" ? "panel" : "popup";
    $("detail").setAttribute("data-mode", mode);
    document.querySelector(".detail-box").setAttribute("aria-modal", mode === "popup" ? "true" : "false");
    trips = payload.trips.map(function (t, i) {
      t.order = i; t.start = dayNumber(t.trip_start); t.span = Math.max(1, t.trip_days || 1);
      t.ws = stampMinutes(t.win_start); t.we = stampMinutes(t.win_end);
      if (t.ws == null || t.we == null) t.ws = t.we = null;
      return t;
    });
    buildMonths();
    if (!trips.length) $("msg").textContent = "No data. An administrator can import a bid package PDF.";
    buildHead();
    render();
    window.bidderFilters.onChange(render);
    followMonth = true;
    goToMonth();
    setTimeout(function () { followMonth = false; }, 2000);   /* later refreshes never move the view */
    $("f-month").addEventListener("change", function () {
      followMonth = true; goToMonth();
      setTimeout(function () { followMonth = false; }, 2000);
    });
  }

  $("day-close").addEventListener("click", closeDayPanel);
  /* the Target bar changes the height of the fixed top once loaded: aim at the month again */
  document.addEventListener("bidder:target", function () { if (followMonth) { followMonth = false; goToMonth(); } });
  $("detail-close").addEventListener("click", closeDetail);
  Array.prototype.forEach.call(document.querySelectorAll(".mark-row button"), function (b) {
    b.addEventListener("click", function () { setMark(b.getAttribute("data-mark")); });
  });
  $("detail-star").addEventListener("click", function () { if (openKey != null) toggle(openKey); });
  $("detail").addEventListener("click", function (event) {
    if (event.target === $("detail") && $("detail").getAttribute("data-mode") === "popup") closeDetail();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    if (!$("day-panel").hidden) closeDayPanel();
    else if (!$("detail").hidden) closeDetail();
  });

  fetch("/api/monthly", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(init)
    .catch(function () { $("msg").textContent = "Could not load the data."; });
})();
