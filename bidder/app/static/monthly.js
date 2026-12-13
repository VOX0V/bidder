(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var DAY_W = 46, LANE_H = 26, MAX_DAYS = 124;
  var DOW = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var trips = [], selected = new Set(), offDays = new Set(), marks = {}, minGap = null, selTrips = [], blockingAvg = {}, position = null, margin = 2.5, preview = new Set(), showHidden = false, axis = null, openKey = null, openDay = null, lastFocus = null;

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
    if (dow && d.trip_dow !== dow) return false;
    if ($("f-layover").checked && !d.trip_layover) return false;
    if ($("f-usa").checked && !d.trip_usa) return false;
    return true;
  }

  /* ---- time axis: from the first day of the earliest month to the end of the last band ---- */

  function buildAxis() {
    var dated = trips.filter(function (t) { return t.start != null; });
    if (!dated.length) return null;
    var minStart = Math.min.apply(null, dated.map(function (t) { return t.start; }));
    var maxEnd = Math.max.apply(null, dated.map(function (t) { return t.start + t.span - 1; }));
    var d = dateOf(minStart);
    var first = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1) / 86400000;
    var lastOfMonth = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0) / 86400000;
    return { first: first, n: Math.min(MAX_DAYS, Math.max(maxEnd, lastOfMonth) - first + 1) };
  }

  function buildHead() {
    var head = $("mt-head");
    head.replaceChildren();
    head.style.gridTemplateColumns = "repeat(" + axis.n + ", " + DAY_W + "px)";
    for (var i = 0; i < axis.n; i++) {
      var d = dateOf(axis.first + i), wd = d.getUTCDay();
      let n = axis.first + i;
      var cell = el("button", "mt-day" + (wd === 0 || wd === 6 ? " we" : "") + (d.getUTCDate() === 1 ? " m1" : "") + (offDays.has(n) ? " off" : ""));
      cell.type = "button";
      cell.title = dayText(n) + (offDays.has(n) ? " (OFF)" : "");
      cell.addEventListener("click", function () { openDayDialog(n, cell); });
      cell.appendChild(el("span", null, DOW[wd]));
      cell.appendChild(el("strong", null, two(d.getUTCDate())));
      head.appendChild(cell);
    }
    var a = dateOf(axis.first), b = dateOf(axis.first + axis.n - 1);
    var label = MONTHS[a.getUTCMonth()] + " " + a.getUTCFullYear();
    if (b.getUTCMonth() !== a.getUTCMonth() || b.getUTCFullYear() !== a.getUTCFullYear()) {
      label += " – " + MONTHS[b.getUTCMonth()] + " " + b.getUTCFullYear();
    }
    $("mt-title").textContent = label;
  }

  /* ---- bands, packed into as few lines as possible ---- */

  function render() {
    var body = $("mt-body");
    body.replaceChildren();
    var placed = trips.filter(function (t) { return t.start != null && t.start - axis.first < axis.n; });
    var matching = placed.filter(tripFilter);
    selTrips = trips.filter(function (t) { return selected.has(t.trip_key) && t.ws != null; });
    var offFree = matching.filter(function (t) { return !touchesOff(t); });
    var visible = offFree.filter(function (t) { return showHidden || selected.has(t.trip_key) || marks[t.trip_id] !== "hide"; });
    visible.forEach(function (t) { t.ghost = !preview.has(t.trip_key) && tooClose(t); });
    visible.sort(function (a, b) { return (a.start - b.start) || (b.span - a.span) || (a.order - b.order); });
    var laneEnd = [];
    visible.forEach(function (t) {
      var off = t.start - axis.first, lane = 0;
      while (lane < laneEnd.length && laneEnd[lane] > off) lane++;
      laneEnd[lane] = off + t.span;
      t.lane = lane; t.off = off;
    });
    body.style.width = axis.n * DAY_W + "px";
    body.style.height = (Math.max(1, laneEnd.length) * LANE_H + 4) + "px";
    for (var i = 0; i < axis.n; i++) {
      var wd = dateOf(axis.first + i).getUTCDay();
      var col = el("div", "mt-col" + (wd === 0 || wd === 6 ? " we" : "") + (offDays.has(axis.first + i) ? " off" : ""));
      col.style.left = i * DAY_W + "px";
      col.style.width = DAY_W + "px";
      body.appendChild(col);
    }
    visible.forEach(function (t) {
      var band = el("button", "mt-band" + (selected.has(t.trip_key) ? " sel" : "") +
        (marks[t.trip_id] === "highlight" ? " hl" : "") + (marks[t.trip_id] === "hide" ? " hid" : "") +
        (t.ghost ? " ghost" : "") + (preview.has(t.trip_key) ? " prev" : ""), t.label);
      band.type = "button";
      band.title = t.trip_id + " · " + t.trip_start + (t.trip_end && t.trip_end !== t.trip_start ? " → " + t.trip_end : "");
      band.style.left = (t.off * DAY_W + 1) + "px";
      band.style.width = (Math.min(t.span, axis.n - t.off) * DAY_W - 2) + "px";
      band.style.top = (t.lane * LANE_H + 2) + "px";
      band.style.height = (LANE_H - 4) + "px";
      if (t.ghost) { band.disabled = true; band.tabIndex = -1; }
      else band.addEventListener("click", function () { openDetail(t.trip_key, band); });
      body.appendChild(band);
    });
    var notes = [];
    if (matching.length - offFree.length) notes.push((matching.length - offFree.length) + " hidden by OFF days");
    var ghosts = visible.filter(function (t) { return t.ghost; }).length;
    if (ghosts) notes.push(ghosts + " greyed out by the minimum time between pairings");
    if (offFree.length - visible.length) notes.push((offFree.length - visible.length) + " hidden pairings");
    $("counts").textContent = visible.length + " of " + trips.length + " trips shown" + (notes.length ? " (" + notes.join(", ") + ")" : "");
    $("show-hidden").setAttribute("aria-pressed", showHidden ? "true" : "false");
    $("show-hidden").textContent = showHidden ? "Hide hidden pairings" : "Show hidden pairings";
    $("sel-count").textContent = selected.size;
    updateTarget();
    var skipped = trips.length - placed.length;
    if (skipped > 0) $("msg").textContent = skipped + " trip(s) cannot be placed: no valid start date or outside the displayed range.";
  }

  /* ---- target: blocking average of the position +/- margin, against the credit of the selected pairings ---- */

  function hours(minutes) { return window.bidder.minutes(minutes); }

  function updateTarget() {
    var avg = position ? blockingAvg[position] : null;
    $("target").hidden = false;
    $("t-need").hidden = !!position;
    $("t-nodata").hidden = !position || avg != null;
    $("t-values").hidden = avg == null;
    if (avg == null) return;
    var low = Math.round((avg - margin) * 60), high = Math.round((avg + margin) * 60);
    var actual = trips.reduce(function (sum, t) { return sum + (selected.has(t.trip_key) ? (t.trip_credit || 0) : 0); }, 0);
    $("t-target").textContent = hours(low) + " \u2013 " + hours(high);
    $("t-actual").textContent = hours(actual);
    $("t-missing-label").textContent = actual > high ? "Excess" : "Missing";
    $("t-missing").textContent = hours(actual < low ? low - actual : actual > high ? actual - high : 0);
  }

  /* ---- suggestion: computed by the server (rules in suggest.yml), shown as a preview to accept or cancel ---- */

  function clearPreview() {
    preview = new Set();
    $("sug-bar").hidden = true;
  }

  function suggest() {
    $("msg").textContent = "";
    fetch("/api/suggest", { credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (x) {
        if (!x.ok) throw new Error(x.d.error || "");
        var d = x.d;
        if (d.rules_error) $("msg").textContent = d.rules_error + " Defaults used.";
        if (!d.add.length) { clearPreview(); render(); $("msg").textContent = (d.message + " " + $("msg").textContent).trim(); return; }
        preview = new Set(d.add);
        var added = trips.reduce(function (sum, t) { return sum + (preview.has(t.trip_key) ? (t.trip_credit || 0) : 0); }, 0);
        $("sug-text").textContent = "Suggestion: " + d.add.length + " pairing(s), +" + hours(added) + ". Total " + hours(d.total) +
          " (target " + hours(d.low) + " \u2013 " + hours(d.high) + ")" + (d.in_range ? "." : ": the target is not reached.");
        $("sug-bar").hidden = false;
        render();
      })
      .catch(function (e) { $("msg").textContent = e.message || "Could not compute a suggestion."; });
  }

  function acceptSuggestion() {
    var keys = Array.from(preview);
    window.bidder.send("/api/selection/bulk", { trip_keys: keys }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      keys.forEach(function (k) { selected.add(k); });
      clearPreview(); render();
    }).catch(function () { $("msg").textContent = "Could not save the suggestion."; });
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
    $("detail-text").textContent = d.text;
  }

  function tripId(key) {
    var t = trips.filter(function (x) { return x.trip_key === key; })[0];
    return t ? t.trip_id : null;
  }

  function updateMarks() {
    var id = openKey != null ? tripId(openKey) : null, current = id && marks[id] ? marks[id] : "none";
    Array.prototype.forEach.call(document.querySelectorAll(".mark-row button"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-mark") === current ? "true" : "false");
    });
  }

  function setMark(mark) {
    var id = openKey != null ? tripId(openKey) : null;
    if (!id) return;
    window.bidder.setMark(id, mark).then(function () {
      if (mark === "none") delete marks[id]; else marks[id] = mark;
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
    $("detail-text").textContent = "";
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

  /* ---- OFF days: a day marked OFF hides every trip that touches it ---- */

  function updateDayDialog() {
    var off = openDay != null && offDays.has(openDay);
    $("day-status").textContent = off ? "This day is OFF: trips that touch it are hidden." : "This day is ON.";
    $("day-toggle").textContent = off ? "Set ON" : "Set OFF";
  }

  function openDayDialog(n, trigger) {
    openDay = n;
    lastFocus = trigger || document.activeElement;
    var d = dateOf(n);
    $("day-title").textContent = DOW[d.getUTCDay()] + " " + dayText(n);
    $("day-msg").textContent = "";
    updateDayDialog();
    $("day-dialog").hidden = false;
    $("day-toggle").focus();
  }

  function closeDayDialog() {
    $("day-dialog").hidden = true;
    openDay = null;
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
    lastFocus = null;
  }

  function toggleOff() {
    if (openDay == null) return;
    var n = openDay, want = !offDays.has(n);
    window.bidder.send("/api/off-day", { day: dayText(n), off: want }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      if (want) offDays.add(n); else offDays.delete(n);
      buildHead(); render(); updateDayDialog();
      $("day-msg").textContent = "";
    }).catch(function () { $("day-msg").textContent = "Could not save the day."; });
  }

  /* ---- start ---- */

  function init(payload) {
    window.bidderFilters.apply(payload.filters);
    payload.selected.forEach(function (k) { selected.add(k); });
    marks = payload.marks || {};
    minGap = payload.min_gap || null;
    blockingAvg = payload.blocking_avg || {};
    position = payload.position || null;
    margin = payload.target_margin != null ? payload.target_margin : margin;
    if (payload.highlight_color) document.documentElement.style.setProperty("--hl", payload.highlight_color);
    (payload.off_days || []).forEach(function (day) { var n = dayNumber(day); if (n != null) offDays.add(n); });
    if (payload.config_error) $("msg").textContent = "The configuration is invalid; defaults are used. " + payload.config_error;
    if (payload.last_upload) $("source").textContent = payload.last_upload.filename + " · " + payload.last_upload.uploaded_at + " UTC";
    var mode = payload.details === "panel" ? "panel" : "popup";
    $("detail").setAttribute("data-mode", mode);
    document.querySelector(".detail-box").setAttribute("aria-modal", mode === "popup" ? "true" : "false");
    trips = payload.trips.map(function (t, i) {
      t.order = i; t.start = dayNumber(t.trip_start); t.span = Math.max(1, t.trip_days || 1);
      t.ws = stampMinutes(t.win_start); t.we = stampMinutes(t.win_end);
      if (t.ws == null || t.we == null) t.ws = t.we = null;
      return t;
    });
    $("sel-count").textContent = selected.size;
    axis = buildAxis();
    if (!axis) {
      $("counts").textContent = "0 trips shown";
      if (!trips.length) $("msg").textContent = "No data. An administrator can import a bid package PDF.";
      else $("msg").textContent = "No trip has a valid start date.";
      return;
    }
    $("mt-scroll").hidden = false;
    buildHead();
    render();
    window.bidderFilters.onChange(render);
  }

  $("suggest").addEventListener("click", suggest);
  $("sug-accept").addEventListener("click", acceptSuggestion);
  $("sug-cancel").addEventListener("click", function () { clearPreview(); render(); });
  $("show-hidden").addEventListener("click", function () { showHidden = !showHidden; if (axis) render(); });
  $("day-toggle").addEventListener("click", toggleOff);
  $("day-close").addEventListener("click", closeDayDialog);
  $("day-dialog").addEventListener("click", function (event) { if (event.target === $("day-dialog")) closeDayDialog(); });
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
    if (!$("day-dialog").hidden) closeDayDialog();
    else if (!$("detail").hidden) closeDetail();
  });

  fetch("/api/monthly", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(init)
    .catch(function () { $("msg").textContent = "Could not load the data."; });
})();
