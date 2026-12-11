(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var selected = new Set();
  var table = null;

  function column(f) {
    var def = { field: f.field, title: f.label, headerSort: true };
    if (f.kind === "duration") {
      def.formatter = function (cell) { return window.bidder.minutes(cell.getValue()); };
      def.headerFilter = "number"; def.headerFilterFunc = ">="; def.headerFilterPlaceholder = "≥ min";
    } else if (f.kind === "int") {
      def.headerFilter = "number";
    } else if (f.kind === "bool") {
      def.formatter = "tickCross"; def.hozAlign = "center"; def.headerFilter = "tickCross";
      def.headerFilterParams = { tristate: true }; def.headerFilterEmptyCheck = function (v) { return v === null; };
    } else if (f.kind === "longtext") {
      def.headerFilter = "input"; def.maxWidth = 320; def.formatter = "plaintext"; def.tooltip = true;
    } else {
      def.headerFilter = "input";
    }
    return def;
  }

  function num(id) {
    var v = $(id).value.trim();
    if (v === "") return null;
    var n = Number(v);
    return isNaN(n) ? null : n;
  }

  function tripFilter(d) {
    var minCredit = num("f-credit"), maxDuty = num("f-duty"), minDays = num("f-min-days"), maxDays = num("f-max-days");
    if (minCredit != null && (d.t_credit_min == null || d.t_credit_min < minCredit * 60)) return false;
    if (maxDuty != null && (d.t_duty_min == null || d.t_duty_min > maxDuty * 60)) return false;
    if (minDays != null && (d.t_days == null || d.t_days < minDays)) return false;
    if (maxDays != null && (d.t_days == null || d.t_days > maxDays)) return false;
    var dest = $("f-dest").value.trim().toUpperCase();
    if (dest && (d.t_airports || "").split(" ").indexOf(dest) < 0) return false;
    var dow = $("f-dow").value;
    if (dow && d.t_dow !== dow) return false;
    if ($("f-layover").checked && !d.t_layover) return false;
    if ($("f-usa").checked && !d.t_usa) return false;
    return true;
  }

  function updateCounts() {
    var rows = table.getRows("active"), trips = new Set();
    rows.forEach(function (r) { trips.add(r.getData().trip_key); });
    $("counts").textContent = rows.length + " legs, " + trips.size + " trips shown";
    $("sel-count").textContent = selected.size;
  }

  function toggle(key) {
    var want = !selected.has(key);
    window.bidder.send("/api/selection", { trip_key: key, selected: want }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      if (want) selected.add(key); else selected.delete(key);
      table.getRows().forEach(function (row) { if (row.getData().trip_key === key) row.reformat(); });
      updateCounts();
      $("msg").textContent = "";
    }).catch(function () { $("msg").textContent = "Could not save your selection."; });
  }

  function init(payload) {
    payload.selected.forEach(function (k) { selected.add(k); });
    if (payload.config_error) $("msg").textContent = "The fields configuration is invalid; defaults are used. " + payload.config_error;
    var dows = [];
    payload.rows.forEach(function (r) { if (r.t_dow && dows.indexOf(r.t_dow) < 0) dows.push(r.t_dow); });
    dows.sort().forEach(function (d) {
      var o = document.createElement("option"); o.value = d; o.textContent = d; $("f-dow").appendChild(o);
    });
    if (payload.last_upload) $("source").textContent = payload.last_upload.filename + " · " + payload.last_upload.uploaded_at + " UTC";
    var pick = {
      title: "Pick", field: "trip_key", width: 70, hozAlign: "center", headerSort: false, frozen: true,
      formatter: function (cell) { return selected.has(cell.getValue()) ? "★" : "☆"; },
      cellClick: function (e, cell) { toggle(cell.getValue()); }
    };
    table = new Tabulator("#grid", {
      data: payload.rows, index: "id", columns: [pick].concat(payload.columns.map(column)),
      layout: "fitDataStretch", height: "68vh", movableColumns: true,
      pagination: true, paginationSize: 200, paginationSizeSelector: [100, 200, 500, 1000],
      placeholder: "No data. An administrator can import a .bbv file."
    });
    table.on("tableBuilt", function () { table.setFilter(tripFilter); updateCounts(); });
    table.on("dataFiltered", updateCounts);
    var timer = null;
    function refilter() { clearTimeout(timer); timer = setTimeout(function () { table.setFilter(tripFilter); }, 150); }
    ["f-credit", "f-duty", "f-dest", "f-min-days", "f-max-days", "f-dow", "f-layover", "f-usa"].forEach(function (id) {
      $(id).addEventListener("input", refilter); $(id).addEventListener("change", refilter);
    });
    $("f-clear").addEventListener("click", function () {
      ["f-credit", "f-duty", "f-dest", "f-min-days", "f-max-days", "f-dow"].forEach(function (id) { $(id).value = ""; });
      $("f-layover").checked = false; $("f-usa").checked = false; refilter();
    });
  }

  fetch("/api/data", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(init)
    .catch(function () { $("msg").textContent = "Could not load the data."; });
})();
