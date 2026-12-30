/* Filters bar of the Pairings and Monthly pages: one set of values, saved in the personal database.
   Each page shows and applies its own filters; the saved values of the filters a page does not show are kept as they are. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  /* [name saved on the server, element id, kind, default] */
  var monthBox = $("f-month");
  var monthDefault = monthBox && monthBox.value;          /* chosen by the server */
  var ALL_FIELDS = [
    ["month", "f-month", "value", monthDefault || ""],
    ["min_credit", "f-credit", "value", ""], ["max_duty", "f-duty", "value", ""], ["destination", "f-dest", "value", ""],
    ["min_days", "f-min-days", "value", ""], ["max_days", "f-max-days", "value", ""], ["weekday", "f-dow", "value", ""],
    ["layover", "f-layover", "check", false], ["usa", "f-usa", "check", false],
    ["report_from", "f-report", "value", ""], ["deadheads", "f-dh", "value", "any"], ["hide_donuts", "f-donut", "check", false],
    ["sort", "f-sort", "value", "pdf"], ["hide_dh", "f-hide-dh", "check", false]
  ];
  var FIELDS = ALL_FIELDS.filter(function (f) { return $(f[1]); });   /* the controls present on this page */
  var saved = {}, listeners = [], fireTimer = null, saveTimer = null, loaded = false;

  function get(f) { var e = $(f[1]); return f[2] === "check" ? e.checked : e.value; }
  function set(f, v) {
    var e = $(f[1]);
    if (f[2] === "check") e.checked = v === true;
    else e.value = typeof v === "string" ? v : f[3];
    if (f[0] === "month" && !e.value) e.value = f[3];     /* a saved month that is no longer imported */
  }
  function read() { var o = Object.assign({}, saved); FIELDS.forEach(function (f) { o[f[0]] = get(f); }); return o; }
  function refreshBadge() { $("filters-active").hidden = !FIELDS.some(function (f) { return f[0] !== "month" && get(f) !== f[3]; }); }

  function changed() {
    refreshBadge();
    clearTimeout(fireTimer);
    fireTimer = setTimeout(function () { listeners.forEach(function (cb) { cb(); }); }, 150);
    if (!loaded) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { window.bidder.send("/api/filters", read()).catch(function () {}); }, 600);
  }

  window.bidderFilters = {
    /* sets the controls from the saved values (called by the page once its data is loaded) */
    apply: function (values) {
      saved = values && typeof values === "object" ? Object.assign({}, values) : {};
      FIELDS.forEach(function (f) { set(f, values ? values[f[0]] : undefined); });
      loaded = true;
      refreshBadge();
      document.dispatchEvent(new Event("bidder:month"));
    },
    onChange: function (cb) { listeners.push(cb); }
  };

  $("filters").addEventListener("input", changed);
  $("filters").addEventListener("change", changed);
  if (monthBox) monthBox.addEventListener("change", function () { document.dispatchEvent(new Event("bidder:month")); });
  $("f-reset").addEventListener("click", function () {
    FIELDS.forEach(function (f) { if (f[0] !== "month") set(f, undefined); });
    changed();
  });
})();
