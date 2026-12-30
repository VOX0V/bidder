(function () {
  "use strict";
  document.addEventListener("submit", function (event) {
    var message = event.target.getAttribute("data-confirm") ||
      (event.submitter && event.submitter.getAttribute("data-confirm"));
    if (message && !window.confirm(message)) event.preventDefault();
  });
  window.bidder = {
    csrf: function () {
      var meta = document.querySelector('meta[name="csrf-token"]');
      return meta ? meta.content : "";
    },
    send: function (url, body) {
      return fetch(url, {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": window.bidder.csrf() },
        body: JSON.stringify(body || {})
      });
    },
    /* Normal / Highlight / Hide of a pairing in one bid month, saved in the personal database */
    setMark: function (id, month, mark) {
      return window.bidder.send("/api/pairing-mark", { pairing_id: id, month: month, mark: mark }).then(function (r) {
        if (!r.ok) throw new Error("save failed");
      });
    },
    minutes: function (value) {
      if (value == null) return "";
      return Math.floor(value / 60) + ":" + String(value % 60).padStart(2, "0");
    },
    /* "2027-01-04" -> "Mon" (calendar weekday of an ISO date; "" if the text is not a date) */
    weekday: function (iso) {
      var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
      if (!m) return "";
      return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))).getUTCDay()];
    }
  };
})();
/* height of the fixed top, used to scroll below it */
(function () {
  "use strict";
  var top = document.querySelector(".sticky-top");
  if (top && window.ResizeObserver) {
    new ResizeObserver(function () { document.documentElement.style.setProperty("--top-h", (top.offsetHeight + 6) + "px"); }).observe(top);
  }
})();
