(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };

  function cell(tr, content) {
    var td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content); else td.textContent = content;
    tr.appendChild(td);
    return td;
  }

  function save(day, type) {
    window.bidder.send("/api/vac", { day: day, type: type }).then(function (r) {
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
    Object.keys(payload.days).sort().forEach(function (day) {
      var tr = document.createElement("tr"), code = payload.days[day];
      cell(tr, day);
      cell(tr, window.bidder.weekday(day));
      var tag = document.createElement("span");
      tag.className = "vac-tag";
      tag.textContent = code;
      tag.style.setProperty("--vac", colors[code] || "#ff9800");
      cell(tr, tag);
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn secondary";
      remove.textContent = "Remove";
      remove.addEventListener("click", function () { save(day, ""); });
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
    save($("v-day").value, $("v-type").value);
  });
  load();
})();
