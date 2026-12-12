(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var dur = window.bidder.minutes;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var openId = null, lastFocus = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  /* "2027-01-04" -> month label + day number */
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
    return groups.map(function (g) { return g.month + " " + g.days.join(", "); }).join(" · ");
  }

  var WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  /* ("2027-01-13", "07:50") -> "Wed Jan 13, 07:50" */
  function stamp(iso, time) {
    var p = String(iso).split("-");
    var wd = WEEKDAYS[new Date(Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2]))).getUTCDay()];
    return wd + " " + MONTHS[Number(p[1]) - 1] + " " + Number(p[2]) + (time ? ", " + time : "");
  }

  function money(value) { return value == null ? "" : value.toFixed(2); }

  /* ---- list of pairings ---- */

  function stat(parent, label, value) {
    if (value == null || value === "") return;
    var box = el("span", "p-stat");
    box.appendChild(el("small", null, label));
    box.appendChild(el("strong", null, value));
    parent.appendChild(box);
  }

  function card(p) {
    var b = el("button", "pairing");
    b.type = "button";
    var head = el("div", "p-head");
    head.appendChild(el("strong", null, p.id));
    head.appendChild(el("span", "muted", p.days + "-day"));
    if (p.dh) head.appendChild(el("span", "badge", "DH"));
    b.appendChild(head);
    b.appendChild(el("div", "p-dates", dateList(p.dates)));
    if (p.route) b.appendChild(el("div", "muted p-route", p.route));
    var stats = el("div", "p-stats");
    stat(stats, "Duty", dur(p.duty));
    stat(stats, "Credit", dur(p.credit));
    stat(stats, "TAFB", dur(p.tafb));
    stat(stats, "US", money(p.meals_us));
    stat(stats, "CAD", money(p.meals_cad));
    b.appendChild(stats);
    b.addEventListener("click", function () { openDetail(p.id, b); });
    return b;
  }

  /* ---- details of a pairing (popup or side panel, see pairings.details in fields.yml) ---- */

  function fill(id, d) {
    if (openId !== id) return;
    $("detail-title").textContent = d.id + " · " + d.days + "-day pairing";
    $("detail-msg").textContent = "";
    var summary = $("detail-summary");
    summary.replaceChildren();
    [["Route", d.route], ["Duty", dur(d.duty)], ["Credit", dur(d.credit)], ["Fatigue units", dur(d.fat)],
     ["TAFB", dur(d.tafb)], ["Meals US", money(d.meals_us)], ["Meals CAD", money(d.meals_cad)],
     ["Deadhead legs", d.dh ? String(d.dh) : ""]].forEach(function (item) {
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
      var title = (duty.day != null ? "Day " + duty.day + " · " : "") + "report " + (duty.report || "?") + " · end " + (duty.end || "?");
      wrap.appendChild(el("h4", null, title));
      var meta = [["Pre-duty", dur(duty.pre)], ["Flight", dur(duty.block)], ["Post-duty", dur(duty.post)],
                  ["Duty", dur(duty.time)], ["Credit", dur(duty.credit) + (duty.credit_type ? " (" + duty.credit_type + ")" : "")],
                  ["Fatigue", dur(duty.fat)]].filter(function (m) { return m[1] && m[1] !== " ()"; })
        .map(function (m) { return m[0] + " " + m[1]; });
      if (meta.length) wrap.appendChild(el("p", "muted", meta.join(" · ")));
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
        wrap.appendChild(el("p", "layover", parts.join(" · ")));
      }
    });
  }

  function openDetail(id, trigger) {
    openId = id;
    lastFocus = trigger || document.activeElement;
    $("detail").hidden = false;
    $("detail-title").textContent = "";
    $("detail-msg").textContent = "Loading…";
    ["detail-summary", "detail-occurrences", "detail-duties"].forEach(function (n) { $(n).replaceChildren(); });
    $("detail-close").focus();
    fetch("/api/pairing?id=" + encodeURIComponent(id), { credentials: "same-origin" })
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
  $("detail").addEventListener("click", function (event) {
    if (event.target === $("detail") && $("detail").getAttribute("data-mode") === "popup") closeDetail();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !$("detail").hidden) closeDetail();
  });

  fetch("/api/pairings", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(function (payload) {
      $("detail").setAttribute("data-mode", payload.details === "panel" ? "panel" : "popup");
      if (payload.last_upload) $("source").textContent = payload.last_upload.filename + " · " + payload.last_upload.uploaded_at + " UTC";
      if (payload.config_error) $("msg").textContent = "Configuration error, defaults used: " + payload.config_error;
      var list = $("pairings");
      payload.pairings.forEach(function (p) { list.appendChild(card(p)); });
      $("counts").textContent = payload.pairings.length + " pairings";
      if (!payload.pairings.length) $("msg").textContent = "No data. An administrator can import a bid package PDF.";
    })
    .catch(function () { $("msg").textContent = "Could not load the pairings."; });
})();
