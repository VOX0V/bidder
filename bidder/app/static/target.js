/* Target bar shared by the Pairings and Monthly pages: figures of the selected pairings inside the month chosen in the Filters bar.
   Computed by the server (/api/summary); refreshed when the Monthly page changes the selection. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var timer = null, latest = 0;

  function hours(minutes) { return window.bidder.minutes(minutes); }
  function money(value) { return value == null ? "n/a" : "$" + value.toFixed(2); }

  function show(d) {
    if (!d.month) { $("target").hidden = true; return; }
    $("target").hidden = false;
    $("t-month").textContent = d.month[0] + " \u2192 " + d.month[1];
    $("t-need").hidden = !!d.position;
    $("t-nodata").hidden = !d.position || d.has_average;
    var targeted = d.low != null;
    $("t-values").hidden = !targeted;
    if (targeted) {
      $("t-target").textContent = hours(d.low) + " \u2013 " + hours(d.high);
      $("t-actual").textContent = hours(d.actual);
      $("t-missing-label").textContent = d.actual > d.high ? "Excess" : "Missing";
      $("t-missing").textContent = hours(d.actual < d.low ? d.low - d.actual : d.actual > d.high ? d.actual - d.high : 0);
    }
    $("t-days").hidden = false;
    $("t-worked").textContent = d.worked;
    $("t-off").textContent = d.off;
    $("t-hours").hidden = false;
    $("t-duty-hours").textContent = hours(d.duty);
    $("t-tafb-hours").textContent = hours(d.tafb);
    $("t-pay").hidden = !d.pay;
    $("t-paynote").hidden = !!d.pay;
    if (d.pay) {
      $("t-net").textContent = money(d.pay.total);
      $("t-day").textContent = money(d.pay.per_day);
      $("t-duty").textContent = money(d.pay.per_duty_hour);
    }
  }

  function load() {
    var ticket = ++latest, box = $("f-month");
    fetch("/api/summary?month=" + encodeURIComponent(box ? box.value : ""), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(function (d) { if (ticket === latest) { show(d); document.dispatchEvent(new Event("bidder:target")); } })
      .catch(function () { $("target").hidden = true; });
  }

  document.addEventListener("bidder:selection", function () { clearTimeout(timer); timer = setTimeout(load, 200); });
  document.addEventListener("bidder:month", load);
  load();
})();
