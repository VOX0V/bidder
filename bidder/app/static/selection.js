(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var trips = [];

  function cell(tr, text, cls) {
    var td = document.createElement("td");
    td.textContent = text == null ? "" : String(text);
    if (cls) td.className = cls;
    tr.appendChild(td);
    return td;
  }

  function removeButton(key) {
    var b = document.createElement("button");
    b.type = "button"; b.className = "btn secondary"; b.textContent = "Remove";
    b.addEventListener("click", function () {
      window.bidder.send("/api/selection", { trip_key: key, selected: false }).then(function (r) {
        if (!r.ok) throw new Error("save failed");
        load();
      }).catch(function () { $("msg").textContent = "Could not save your selection."; });
    });
    return b;
  }

  function render(payload) {
    trips = payload.trips;
    var body = $("rows"), sum = { credit: 0, block: 0, duty: 0 };
    body.replaceChildren();
    trips.forEach(function (t) {
      sum.credit += t.t_credit_min || 0; sum.block += t.t_block_min || 0; sum.duty += t.t_duty_min || 0;
      var tr = document.createElement("tr");
      cell(tr, t.t_id); cell(tr, (t.t_start || "") + (t.t_end && t.t_end !== t.t_start ? " → " + t.t_end : ""));
      cell(tr, t.t_dow); cell(tr, t.t_days, "num");
      cell(tr, window.bidder.minutes(t.t_credit_min), "num"); cell(tr, window.bidder.minutes(t.t_block_min), "num");
      cell(tr, window.bidder.minutes(t.t_duty_min), "num"); cell(tr, t.t_dests);
      cell(tr, t.t_layover ? "yes" : ""); cell(tr, t.t_usa ? "yes" : "");
      var td = document.createElement("td"); td.appendChild(removeButton(t.trip_key)); tr.appendChild(td);
      body.appendChild(tr);
    });
    if (!trips.length) {
      var empty = document.createElement("tr"), td = document.createElement("td");
      td.colSpan = 11; td.textContent = "No trip selected. Pick trips with ☆ in the monthly table."; empty.appendChild(td); body.appendChild(empty);
    }
    $("t-count").textContent = trips.length;
    $("t-credit").textContent = window.bidder.minutes(sum.credit) || "0:00";
    $("t-block").textContent = window.bidder.minutes(sum.block) || "0:00";
    $("t-duty").textContent = window.bidder.minutes(sum.duty) || "0:00";
    $("export").disabled = !trips.length;

    var missing = $("missing"), list = $("missing-rows");
    list.replaceChildren();
    missing.hidden = !payload.missing.length;
    payload.missing.forEach(function (key) {
      var tr = document.createElement("tr"); cell(tr, key);
      var td = document.createElement("td"); td.appendChild(removeButton(key)); tr.appendChild(td); list.appendChild(tr);
    });
  }

  function csvCell(value) {
    var s = value == null ? "" : String(value);
    if (/^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s)) s = "'" + s;   // neutralise spreadsheet formulas
    return '"' + s.replace(/"/g, '""') + '"';
  }

  function exportCsv() {
    var head = ["Trip", "Start", "End", "Weekday", "Days", "Credit", "Block", "Duty", "Destinations", "Layover", "USA"];
    var lines = [head.map(csvCell).join(",")];
    trips.forEach(function (t) {
      lines.push([t.t_id, t.t_start, t.t_end, t.t_dow, t.t_days, window.bidder.minutes(t.t_credit_min),
        window.bidder.minutes(t.t_block_min), window.bidder.minutes(t.t_duty_min), t.t_dests,
        t.t_layover ? "yes" : "", t.t_usa ? "yes" : ""].map(csvCell).join(","));
    });
    var blob = new Blob([lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "selection.csv";
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
  }

  function load() {
    fetch("/api/selection", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(render)
      .catch(function () { $("msg").textContent = "Could not load your selection."; });
  }

  $("export").addEventListener("click", exportCsv);
  load();
})();
