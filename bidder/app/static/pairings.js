(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var dur = window.bidder.minutes;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var all = [], pay = {}, openId = null, lastFocus = null;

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
             per: { day: total / p.days, duty: p.duty ? total / (p.duty / 60) : null, tafb: p.tafb ? total / (p.tafb / 60) : null } };
  }

  var UNIT_LABELS = { day: "Pay / day", duty: "Pay / duty hour", tafb: "Pay / TAFB hour" };

  /* value of the pay unit chosen in "Pay per" (null when it cannot be computed) */
  function metric(pr) { return pr ? pr.per[$("f-unit").value] : null; }

  /* ---- filters (reset at every visit on purpose, so that an active filter is never forgotten) ---- */

  function chosenDays() {
    return Array.prototype.filter.call($("f-days").querySelectorAll("input"), function (i) { return i.checked; })
      .map(function (i) { return Number(i.value); });
  }

  function isActive() {
    var boxes = $("f-days").querySelectorAll("input");
    return !!$("f-report").value || chosenDays().length !== boxes.length || $("f-dh").value !== "any" ||
      $("f-donut").checked || $("f-sort").value !== "pdf";
  }

  function passes(p) {
    var from = $("f-report").value;
    if (from && p.report && toMinutes(p.report) < toMinutes(from)) return false;
    if (chosenDays().indexOf(p.days) < 0) return false;
    var dh = $("f-dh").value;
    if ((dh === "without" && p.dh) || (dh === "only" && !p.dh)) return false;
    if ($("f-donut").checked && p.donut) return false;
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

  function card(p, pr, hue) {
    var b = el("button", "pairing");
    b.type = "button";
    if (hue != null) { b.setAttribute("data-pay", ""); b.style.setProperty("--pay", "hsl(" + hue + ", 65%, 42%)"); }
    var head = el("div", "p-head");
    head.appendChild(el("strong", null, p.id));
    head.appendChild(el("span", "muted", p.days + "-day"));
    if (p.donut) head.appendChild(el("span", "badge", "donut"));
    if (p.dh) head.appendChild(el("span", "badge", "DH"));
    b.appendChild(head);
    b.appendChild(el("div", "p-dates", dateList(p.dates)));
    if (p.route) b.appendChild(el("div", "muted p-route", p.route));
    var stats = el("div", "p-stats");
    var value = metric(pr);
    if (value != null) stat(stats, UNIT_LABELS[$("f-unit").value], cash(value, $("f-unit").value === "day" ? 0 : 2));
    stat(stats, "Duty", dur(p.duty));
    stat(stats, "Credit", dur(p.credit));
    stat(stats, "TAFB", dur(p.tafb));
    stat(stats, "US", num2(p.meals_us));
    stat(stats, "CAD", num2(p.meals_cad));
    b.appendChild(stats);
    b.addEventListener("click", function () { openDetail(p.id, b); });
    return b;
  }

  function render() {
    var items = all.filter(passes).map(function (p) { return { p: p, pr: payOf(p) }; });
    if ($("f-sort").value === "pay") {
      items.sort(function (a, b) {
        var x = metric(a.pr), y = metric(b.pr);
        return (y == null ? -Infinity : y) - (x == null ? -Infinity : x);
      });
    }
    var paid = items.filter(function (i) { return metric(i.pr) != null; }).map(function (i) { return metric(i.pr); });
    var min = Math.min.apply(null, paid), max = Math.max.apply(null, paid);
    var list = $("pairings");
    list.replaceChildren();
    items.forEach(function (i) {
      var hue = null;                                     /* 0 = red (lowest pay) ... 120 = green (highest pay) */
      var v = metric(i.pr);
      if (v != null) hue = max > min ? Math.round(120 * (v - min) / (max - min)) : 120;
      list.appendChild(card(i.p, i.pr, hue));
    });
    $("counts").textContent = items.length + " of " + all.length + " pairings";
    $("filters-active").hidden = !isActive();
    $("pay-hint").hidden = pay.hourly_rate != null && pay.tax_percent != null;
    $("fx-hint").hidden = pay.exchange_rate != null || !all.some(function (p) { return p.meals_us; });
    if (!all.length) $("msg").textContent = "No data. An administrator can import a bid package PDF.";
    else $("msg").textContent = items.length ? "" : "No pairing matches the filters.";
  }

  function reset() {
    $("f-report").value = "";
    Array.prototype.forEach.call($("f-days").querySelectorAll("input"), function (i) { i.checked = true; });
    $("f-dh").value = "any";
    $("f-donut").checked = false;
    $("f-sort").value = "pdf";
    $("f-unit").value = "day";
    render();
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

  function openDetail(id, trigger) {
    openId = id;
    lastFocus = trigger || document.activeElement;
    $("detail").hidden = false;
    $("detail-title").textContent = "";
    $("detail-msg").textContent = "Loading\u2026";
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
  ["f-report", "f-dh", "f-donut", "f-sort", "f-unit"].forEach(function (id) { $(id).addEventListener("change", render); });
  $("f-report").addEventListener("input", render);
  $("f-reset").addEventListener("click", reset);

  fetch("/api/pairings", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(function (payload) {
      all = payload.pairings;
      pay = payload.pay || {};
      $("detail").setAttribute("data-mode", payload.details === "panel" ? "panel" : "popup");
      if (payload.last_upload) $("source").textContent = payload.last_upload.filename + " \u00b7 " + payload.last_upload.uploaded_at + " UTC";
      if (payload.config_error) $("msg").textContent = "Configuration error, defaults used: " + payload.config_error;
      var days = [];
      all.forEach(function (p) { if (days.indexOf(p.days) < 0) days.push(p.days); });
      days.sort(function (a, b) { return a - b; }).forEach(function (n) {
        var label = el("label"), box = el("input");
        box.type = "checkbox"; box.value = String(n); box.checked = true;
        box.addEventListener("change", render);
        label.appendChild(box);
        label.appendChild(document.createTextNode(" " + n));
        $("f-days").appendChild(label);
      });
      render();
    })
    .catch(function () { $("msg").textContent = "Could not load the pairings."; });
})();
