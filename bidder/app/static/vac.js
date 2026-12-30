(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };

  function cell(tr, content) {
    var td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    tr.appendChild(td);
    return td;
  }

  function save(from, to, type) {
    window.bidder.send("/api/day", { from: from, to: to, type: type }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      $("msg").textContent = "";
      load();
    }).catch(function () { $("msg").textContent = "Could not save the date."; });
  }

  function render(payload) {
    var colors = {};
    payload.types.forEach(function (t) { colors[t.code] = t.color; });
    var body = $("v-rows");
    body.replaceChildren();
    /* consecutive days of the same type are shown as one period */
    var periods = [];
    Object.keys(payload.days).sort().forEach(function (day) {
      var code = payload.days[day], last = periods[periods.length - 1];
      var follows = last && last.code === code && Date.parse(day) - Date.parse(last.to) === 86400000;
      if (follows) last.to = day; else periods.push({ from: day, to: day, code: code });
    });
    periods.forEach(function (period) {
      var tr = document.createElement("tr"), one = period.from === period.to;
      cell(tr, one ? period.from : period.from + " \u2192 " + period.to);
      cell(tr, window.bidder.weekday(period.from) + (one ? "" : " \u2192 " + window.bidder.weekday(period.to)));
      var tag = document.createElement("span");
      tag.className = "vac-tag";
      tag.textContent = period.code;
      tag.style.setProperty("--vac", colors[period.code] || "#ff9800");
      cell(tr, tag);
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn secondary";
      remove.textContent = "Remove";
      remove.addEventListener("click", function () { save(period.from, period.to, ""); });
      cell(tr, remove);
      body.appendChild(tr);
    });
  }

  function load() {
    fetch("/api/vac", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("load failed"); return r.json(); })
      .then(render)
      .catch(function () { $("msg").textContent = "Could not load your dates."; });
  }

  $("v-add").addEventListener("click", function () {
    if (!$("v-day").value) { $("msg").textContent = "Choose a date."; return; }
    save($("v-day").value, $("v-to").value, $("v-type").value);
  });
  load();
})();
