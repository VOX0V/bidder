(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var dur = window.bidder.minutes;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var all = [], pay = {}, marks = {}, groupLabels = {}, payScale = {}, openId = null, lastFocus = null;

  function markKey(id) { return $("f-month").value + "|" + id; }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function dateParts(iso) {
    var p = String(iso).split("-");
    return { month: MONTHS[Number(p[1]) - 1] || "?", day: Number(p[2]) };
  }

  /* ["2027-01-04", "2027-01-05", "2027-02-01"] -> "Jan 4, 5 · Feb 1" */
  function dateList(dates) {
    var groups = [], last = null;
    dates.forEach(function (iso) {
      var d = dateParts(iso);
      if (!last || last.month !== d.month) { last = { month: d.month, days: [] }; groups.push(last); }
      last.days.push(d.day);
    });
    return groups.map(function (g) { return g.month + " " + g.days.join(", "); }).join(" \u00b7 ");
  }

  /* ("2027-01-13", "07:50") -> "Wed Jan 13, 07:50" */
  function stamp(iso, time) {
    var p = String(iso).split("-");
    var wd = WEEKDAYS[new Date(Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2]))).getUTCDay()];
    return wd + " " + MONTHS[Number(p[1]) - 1] + " " + Number(p[2]) + (time ? ", " + time : "");
  }

  function num2(value) { return value == null ? "" : value.toFixed(2); }
  function cash(value, digits) { return "$" + value.toFixed(digits); }
  function toMinutes(hhmm) { var p = hhmm.split(":"); return Number(p[0]) * 60 + Number(p[1]); }

  /* ---- pay: net pay of the credit + per diems (CAD, and US converted), without tax on the per diems ---- */

  function payOf(p) {
    if (pay.hourly_rate == null || pay.tax_percent == null || p.credit == null || !p.days) return null;
    var net = pay.hourly_rate * (1 - pay.tax_percent / 100) * (p.credit / 60);
    var perDiems = (p.meals_cad || 0) + (pay.exchange_rate != null ? (p.meals_us || 0) * pay.exchange_rate : 0);
    var total = net + perDiems;
    return { net: net, perDiems: perDiems, total: total,
             per: { credit: p.credit ? total / (p.credit / 60) : null, day: total / p.days, duty: p.duty ? total / (p.duty / 60) : null, tafb: p.tafb ? total / (p.tafb / 60) : null } };
  }

  /* the four pay values of a card, in display order; sorting and colors work on each of them separately */
  var PAY_VALUES = [["credit", "Pay / credit hour", 2], ["duty", "Pay / duty hour", 2], ["day", "Pay / day", 0], ["tafb", "Pay / TAFB hour", 2]];

  function metric(pr, key) { return pr ? pr.per[key] : null; }

  /* ---- filters (reset at every visit on purpose, so that an active filter is never forgotten) ---- */

  function numOf(id) {
    var v = $(id).value.trim();
    if (v === "") return null;
    var n = Number(v);
    return isNaN(n) ? null : n;
  }

  /* the filters of the Pairings bar */
  function passes(p) {
    if (p.month !== $("f-month").value) return false;
    var from = $("f-report").value;
    if (from !== "" && p.report && toMinutes(p.report) < Number(from) * 60) return false;
    if ($("f-hide-dh").checked && p.dh) return false;
    if ($("f-donut").checked && p.donut) return false;
    var maxDuty = numOf("f-duty");
    if (maxDuty != null && (p.duty == null || p.duty > maxDuty * 60)) return false;
    return true;
  }

  /* ---- list of pairings ---- */

  function stat(parent, label, value) {
    if (value == null || value === "") return;
    var box = el("span", "p-stat");
    box.appendChild(el("small", null, label));
    box.appendChild(el("strong", null, value));
    parent.appendChild(box);
  }

  /* 0 = red ... 120 = green; red/green amounts come from pairings.pay_scale, else the lowest/highest shown */
  function hueOf(key, value, range) {
    var conf = payScale[key], red = conf ? conf.red : range.min, green = conf ? conf.green : range.max;
    if (red === green) return 120;
    return Math.round(120 * Math.max(0, Math.min(1, (value - red) / (green - red))));
  }

  /* one bar per pairing: click opens the details; High / Hide at the right (none pressed = Normal) */
  function bar(p, pr, ranges) {
    var row = el("div", "pbar");
    if (marks[markKey(p.id)]) row.setAttribute("data-mark", marks[markKey(p.id)]);
    var main = el("button", "pbar-main");
    main.type = "button";
    var head = el("div", "p-head");
    head.appendChild(el("strong", null, p.id));
    head.appendChild(el("span", "muted", p.days + "-day"));
    if (p.donut) head.appendChild(el("span", "badge", "donut"));
    if (p.dh) head.appendChild(el("span", "badge", "DH"));
    main.appendChild(head);
    main.appendChild(el("div", "p-dates", dateList(p.dates)));
    if (p.route) main.appendChild(el("div", "muted p-route", p.route));
    var pays = el("div", "p-pays");
    PAY_VALUES.forEach(function (v) {
      var value = metric(pr, v[0]);
      if (value == null) return;
      var box = el("span", "p-stat p-pay");
      box.style.setProperty("--c", "hsl(" + hueOf(v[0], value, ranges[v[0]]) + ", 65%, 42%)");
      box.appendChild(el("small", null, v[1]));
      box.appendChild(el("strong", null, cash(value, v[2])));
      pays.appendChild(box);
    });
    if (pays.childNodes.length) main.appendChild(pays);
    var stats = el("div", "p-stats");
    stat(stats, "Duty", dur(p.duty));
    stat(stats, "Credit", dur(p.credit));
    stat(stats, "TAFB", dur(p.tafb));
    stat(stats, "US", num2(p.meals_us));
    stat(stats, "CAD", num2(p.meals_cad));
    main.appendChild(stats);
    main.addEventListener("click", function () { openDetail(p.id, main); });
    row.appendChild(main);
    var tools = el("div", "pbar-marks");
    [["highlight", "High"], ["hide", "Hide"]].forEach(function (m) {
      var b = el("button", "btn secondary", m[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", marks[markKey(p.id)] === m[0] ? "true" : "false");
      b.addEventListener("click", function () { toggleMark(p.id, m[0]); });
      tools.appendChild(b);
    });
    row.appendChild(tools);
    return row;
  }

  function toggleMark(id, mark) {
    var month = $("f-month").value, key = markKey(id), want = marks[key] === mark ? "none" : mark;
    window.bidder.setMark(id, month, want).then(function () {
      if (want === "none") delete marks[key]; else marks[key] = want;
      updateMarks(); render();
    }).catch(function () { $("msg").textContent = "Could not save the mark."; });
  }

  function groupLabel(n) { return groupLabels[n] || (n + (n === 1 ? " day" : " days") + " pairing"); }

  function render() {
    var items = all.filter(passes).map(function (p) { return { p: p, pr: payOf(p) }; });
    var ranges = {};                                      /* lowest / highest of each pay value among the pairings shown */
    PAY_VALUES.forEach(function (v) {
      var vals = items.map(function (i) { return metric(i.pr, v[0]); }).filter(function (x) { return x != null; });
      ranges[v[0]] = { min: Math.min.apply(null, vals), max: Math.max.apply(null, vals) };
    });
    var key = $("f-sort").value, groups = {};
    items.forEach(function (i) { (groups[i.p.days] = groups[i.p.days] || []).push(i); });
    var list = $("pairings");
    list.replaceChildren();
    Object.keys(groups).map(Number).sort(function (a, b) { return a - b; }).forEach(function (n) {
      var group = groups[n];
      if (key !== "pdf") {                                /* the sort applies inside each group */
        group.sort(function (a, b) {
          var x = metric(a.pr, key), y = metric(b.pr, key);
          return (y == null ? -Infinity : y) - (x == null ? -Infinity : x);
        });
      }
      list.appendChild(el("h3", "p-sep", groupLabel(n)));
      group.forEach(function (i) { list.appendChild(bar(i.p, i.pr, ranges)); });
    });
    $("counts").textContent = items.length + " of " + all.filter(function (p) { return p.month === $("f-month").value; }).length + " pairings";
    $("pay-hint").hidden = pay.hourly_rate != null && pay.tax_percent != null;
    $("fx-hint").hidden = pay.exchange_rate != null || !all.some(function (p) { return p.meals_us; });
    if (!all.length) $("msg").textContent = "No data. An administrator can import a bid package PDF.";
    else $("msg").textContent = items.length ? "" : "No pairing matches the filters.";
  }

  /* ---- details of a pairing (popup or side panel, see pairings.details in fields.yml) ---- */

  function fill(id, d) {
    if (openId !== id) return;
    $("detail-title").textContent = d.id + " \u00b7 " + d.days + "-day pairing";
    $("detail-msg").textContent = "";
    var pr = payOf(d);
    var summary = $("detail-summary");
    summary.replaceChildren();
    [["Route", d.route], ["Duty", dur(d.duty)], ["Credit", dur(d.credit)], ["Fatigue units", dur(d.fat)],
     ["TAFB", dur(d.tafb)], ["Meals US", num2(d.meals_us)], ["Meals CAD", num2(d.meals_cad)],
     ["Deadhead legs", d.dh ? String(d.dh) : ""],
     ["Net pay (credit)", pr ? cash(pr.net, 2) : ""], ["Per diems", pr ? cash(pr.perDiems, 2) : ""],
     ["Total pay", pr ? cash(pr.total, 2) : ""], ["Pay per day", pr ? cash(pr.per.day, 2) : ""],
     ["Pay per credit hour", pr && pr.per.credit != null ? cash(pr.per.credit, 2) : ""],
     ["Pay per duty hour", pr && pr.per.duty != null ? cash(pr.per.duty, 2) : ""],
     ["Pay per TAFB hour", pr && pr.per.tafb != null ? cash(pr.per.tafb, 2) : ""]].forEach(function (item) {
      if (item[1] == null || item[1] === "") return;
      var box = el("div");
      box.appendChild(el("dt", null, item[0]));
      box.appendChild(el("dd", null, item[1]));
      summary.appendChild(box);
    });
    var occ = $("detail-occurrences");
    occ.replaceChildren();
    occ.appendChild(el("h4", null, "Start \u2192 End"));
    d.occurrences.forEach(function (o) {
      var end = o.end_date ? stamp(o.end_date, o.end_time) : "?";
      occ.appendChild(el("p", "occurrence", stamp(o.start_date, o.start_time) + " \u2192 " + end));
    });
    var wrap = $("detail-duties");
    wrap.replaceChildren();
    d.duties.forEach(function (duty) {
      var title = (duty.day != null ? "Day " + duty.day + " \u00b7 " : "") + "report " + (duty.report || "?") + " \u00b7 end " + (duty.end || "?");
      wrap.appendChild(el("h4", null, title));
      var meta = [["Pre-duty", dur(duty.pre)], ["Flight", dur(duty.block)], ["Post-duty", dur(duty.post)],
                  ["Duty", dur(duty.time)], ["Credit", dur(duty.credit) + (duty.credit_type ? " (" + duty.credit_type + ")" : "")],
                  ["Fatigue", dur(duty.fat)]].filter(function (m) { return m[1] && m[1] !== " ()"; })
        .map(function (m) { return m[0] + " " + m[1]; });
      if (meta.length) wrap.appendChild(el("p", "muted", meta.join(" \u00b7 ")));
      if (duty.legs.length) {
        var tw = el("div", "table-wrap"), table = el("table", "data"), head = el("thead"), hr = el("tr"), body = el("tbody");
        ["Flight", "From", "To", "Dep", "Arr", "Block", "Ground", "Credit", "Aircraft"].forEach(function (c) { hr.appendChild(el("th", null, c)); });
        head.appendChild(hr);
        duty.legs.forEach(function (leg) {
          var tr = el("tr", leg.dh ? "dh-leg" : null);
          [leg.flight + (leg.dh ? " (DH)" : ""), leg.dep, leg.arr, leg.dep_time, leg.arr_time, dur(leg.block),
           dur(leg.ground), dur(leg.credit), leg.aircraft].forEach(function (v) { tr.appendChild(el("td", null, v == null ? "" : v)); });
          body.appendChild(tr);
        });
        table.appendChild(head); table.appendChild(body); tw.appendChild(table); wrap.appendChild(tw);
      }
      if (duty.hotel) {
        var parts = ["Hotel: " + duty.hotel];
        if (duty.layover != null) parts.push("layover " + dur(duty.layover));
        if (duty.rest != null) parts.push("rest " + dur(duty.rest));
        wrap.appendChild(el("p", "layover", parts.join(" \u00b7 ")));
      }
    });
  }

  function updateMarks() {
    var current = openId != null && marks[markKey(openId)] ? marks[markKey(openId)] : "none";
    Array.prototype.forEach.call(document.querySelectorAll(".mark-row button"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-mark") === current ? "true" : "false");
    });
  }

  function setMark(mark) {
    if (openId == null) return;
    var id = openId, month = $("f-month").value, key = markKey(id);
    window.bidder.setMark(id, month, mark).then(function () {
      if (mark === "none") delete marks[key]; else marks[key] = mark;
      updateMarks(); render();
      $("detail-msg").textContent = "";
    }).catch(function () { $("detail-msg").textContent = "Could not save the mark."; });
  }

  function openDetail(id, trigger) {
    openId = id;
    updateMarks();
    lastFocus = trigger || document.activeElement;
    $("detail").hidden = false;
    $("detail-title").textContent = "";
    $("detail-msg").textContent = "Loading\u2026";
    ["detail-summary", "detail-occurrences", "detail-duties"].forEach(function (n) { $(n).replaceChildren(); });
    $("detail-close").focus();
    fetch("/api/pairing?id=" + encodeURIComponent(id) + "&month=" + encodeURIComponent($("f-month").value), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(function (d) { fill(id, d); })
      .catch(function () { if (openId === id) $("detail-msg").textContent = "Could not load the pairing."; });
  }

  function closeDetail() {
    $("detail").hidden = true;
    openId = null;
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
    lastFocus = null;
  }

  $("detail-close").addEventListener("click", closeDetail);
  Array.prototype.forEach.call(document.querySelectorAll(".mark-row button"), function (b) {
    b.addEventListener("click", function () { setMark(b.getAttribute("data-mark")); });
  });
  $("detail").addEventListener("click", function (event) {
    if (event.target === $("detail") && $("detail").getAttribute("data-mode") === "popup") closeDetail();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !$("detail").hidden) closeDetail();
  });
  window.bidderFilters.onChange(render);

  fetch("/api/pairings", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(function (payload) {
      window.bidderFilters.apply(payload.filters);
      all = payload.pairings;
      pay = payload.pay || {};
      marks = payload.marks || {};
      groupLabels = payload.group_labels || {};
      payScale = payload.pay_scale || {};
      if (payload.highlight_color) document.documentElement.style.setProperty("--hl", payload.highlight_color);
      $("detail").setAttribute("data-mode", payload.details === "panel" ? "panel" : "popup");
      if (payload.last_upload) $("source").textContent = payload.last_upload.filename + " \u00b7 " + payload.last_upload.uploaded_at + " UTC";
      if (payload.config_error) $("msg").textContent = "Configuration error, defaults used: " + payload.config_error;
      render();
    })
    .catch(function () { $("msg").textContent = "Could not load the pairings."; });
})();
