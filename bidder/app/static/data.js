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
      placeholder: "No data. An administrator can import a bid package PDF."
    });
    table.on("tableBuilt", updateCounts);
    table.on("dataFiltered", updateCounts);
  }

  fetch("/api/data", { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
    .then(init)
    .catch(function () { $("msg").textContent = "Could not load the data."; });
})();
