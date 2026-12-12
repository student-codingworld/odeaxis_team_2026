/* System Health Center - lightweight dashboard controls.
   No external libraries. Auto-refresh defaults to the server-provided
   interval and can be disabled; the preference persists per browser. */
(function () {
  "use strict";

  var STORAGE_KEY = "codeaxis.systemHealth.autoRefresh";

  function initAutoRefresh() {
    var toggle = document.querySelector("[data-auto-refresh]");
    if (!toggle) return;

    var interval = parseInt(toggle.getAttribute("data-interval") || "60", 10);
    var stored = null;
    try {
      stored = window.localStorage.getItem(STORAGE_KEY);
    } catch (err) {
      stored = null; // storage unavailable - fall back to defaults
    }

    // Default: enabled when an interval is configured; user choice wins.
    var enabled = stored === null ? interval > 0 : stored === "1";
    toggle.checked = enabled;

    var timer = null;
    function schedule() {
      if (timer) {
        window.clearInterval(timer);
        timer = null;
      }
      if (enabled && interval > 0) {
        timer = window.setInterval(function () {
          // Avoid reloading while a POST form is mid-flight.
          if (document.querySelector("form[data-busy='1']")) return;
          window.location.reload();
        }, interval * 1000);
      }
    }

    toggle.addEventListener("change", function () {
      enabled = toggle.checked;
      try {
        window.localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
      } catch (err) {
        /* preference simply will not persist */
      }
      schedule();
    });

    schedule();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAutoRefresh);
  } else {
    initAutoRefresh();
  }
})();
