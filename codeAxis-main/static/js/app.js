/* CodeAxis shared frontend behaviour. */
(function () {
  "use strict";

  var loadingEvents = {
    start: "codeaxis:loading:start",
    stop: "codeaxis:loading:stop",
    progressStart: "codeaxis:loading:progress:start",
    progressStop: "codeaxis:loading:progress:stop"
  };
  var loadingStates = new WeakMap();
  var progressBar = document.querySelector("[data-loading-progress]");
  var progressCount = 0;
  var buttonTemplate = document.getElementById("buttonLoadingTemplate");

  function dispatchLoadingEvent(name, detail) {
    document.dispatchEvent(new CustomEvent(name, { detail: detail || {} }));
  }

  function resolveLoadingTarget(target) {
    var element = typeof target === "string" ? document.querySelector(target) : target;
    if (!(element instanceof Element)) {
      throw new TypeError("A loading target must be an element or a matching selector.");
    }
    return element;
  }

  function startElementLoading(element, label) {
    if (loadingStates.has(element)) {
      return;
    }
    var state = {
      wasLoading: element.classList.contains("is-loading"),
      ariaBusy: element.getAttribute("aria-busy"),
      disabled: "disabled" in element ? element.disabled : undefined,
      hidden: element.hidden
    };

    if (element.matches("[data-loading-skeleton]")) {
      element.hidden = false;
    } else if (element instanceof HTMLButtonElement) {
      state.content = element.innerHTML;
      element.replaceChildren(buttonTemplate.content.cloneNode(true));
      element.querySelector("[data-loading-label]").textContent = label || "Working…";
    } else if (element instanceof HTMLInputElement && element.type === "submit") {
      state.value = element.value;
      element.value = label || "Working…";
    }

    if ("disabled" in element) {
      element.disabled = true;
    }
    element.classList.add("is-loading");
    element.setAttribute("aria-busy", "true");
    loadingStates.set(element, state);
  }

  function stopElementLoading(element) {
    var state = loadingStates.get(element);
    if (!state) {
      return;
    }
    if (state.content !== undefined) {
      element.innerHTML = state.content;
    } else if (state.value !== undefined) {
      element.value = state.value;
    }
    if (state.disabled !== undefined) {
      element.disabled = state.disabled;
    }
    element.hidden = state.hidden;
    if (state.ariaBusy === null) {
      element.removeAttribute("aria-busy");
    } else {
      element.setAttribute("aria-busy", state.ariaBusy);
    }
    if (!state.wasLoading) {
      element.classList.remove("is-loading");
    }
    loadingStates.delete(element);
  }

  document.addEventListener(loadingEvents.start, function (event) {
    var detail = event.detail || {};
    startElementLoading(resolveLoadingTarget(detail.target), detail.label);
  });
  document.addEventListener(loadingEvents.stop, function (event) {
    var detail = event.detail || {};
    stopElementLoading(resolveLoadingTarget(detail.target));
  });
  document.addEventListener(loadingEvents.progressStart, function () {
    progressCount += 1;
    if (progressBar) {
      progressBar.hidden = false;
    }
  });
  document.addEventListener(loadingEvents.progressStop, function () {
    progressCount = Math.max(0, progressCount - 1);
    if (progressBar && progressCount === 0) {
      progressBar.hidden = true;
    }
  });

  window.CodeAxisLoading = {
    start: function (target, options) {
      var element = resolveLoadingTarget(target);
      dispatchLoadingEvent(loadingEvents.start, {
        target: element,
        label: options && options.label
      });
    },
    stop: function (target) {
      dispatchLoadingEvent(loadingEvents.stop, { target: resolveLoadingTarget(target) });
    },
    showSkeleton: function (target) {
      dispatchLoadingEvent(loadingEvents.start, {
        target: resolveLoadingTarget(target)
      });
    },
    hideSkeleton: function (target) {
      dispatchLoadingEvent(loadingEvents.stop, {
        target: resolveLoadingTarget(target)
      });
    },
    startProgress: function () {
      dispatchLoadingEvent(loadingEvents.progressStart);
    },
    stopProgress: function () {
      dispatchLoadingEvent(loadingEvents.progressStop);
    }
  };

  // Confirmation dialogs for destructive POST forms (data-confirm="..."),
  // plus a loading indicator: submit buttons are disabled and replaced
  // with a spinner while the request is in flight (POST only).
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) {
      return;
    }
    var message = form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      event.preventDefault();
      return;
    }
    if (event.defaultPrevented) {
      return; // an inline onsubmit already cancelled it
    }
    if ((form.getAttribute("method") || "get").toLowerCase() === "get") {
      return; // page navigates immediately; no busy state needed
    }
    if (form.hasAttribute("data-no-loading")) {
      return;
    }
    var loadingLabel = form.getAttribute("data-loading-text") || "Working…";
    var buttons = form.querySelectorAll(
      'button:not([disabled]), input[type="submit"]:not([disabled])'
    );
    buttons.forEach(function (button) {
      window.CodeAxisLoading.start(button, { label: loadingLabel });
    });
    if (!form.hasAttribute("data-no-progress")) {
      window.CodeAxisLoading.startProgress();
    }
  });

  // Restore buttons if the page returns from bfcache.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll(".is-loading, [data-loading-skeleton]:not([hidden])").forEach(function (element) {
      stopElementLoading(element);
    });
    progressCount = 0;
    if (progressBar) {
      progressBar.hidden = true;
    }
  });

  // Responsive sidebar: off-canvas toggle on mobile, static rail on desktop.
  function initSidebar() {
    var toggle = document.getElementById("sidebarToggle");
    var sidebar = document.getElementById("appSidebar");
    var backdrop = document.getElementById("sidebarBackdrop");
    if (!toggle || !sidebar) {
      return;
    }
    var setOpen = function (open) {
      sidebar.classList.toggle("is-open", open);
      if (backdrop) {
        backdrop.hidden = !open;
      }
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute(
        "aria-label",
        open ? "Close dashboard navigation" : "Open dashboard navigation"
      );
      document.body.classList.toggle("sidebar-open", open);
    };
    toggle.addEventListener("click", function () {
      setOpen(!sidebar.classList.contains("is-open"));
    });
    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setOpen(false);
      });
    }
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    });
    sidebar.addEventListener("click", function (event) {
      if (event.target.closest("a")) {
        setOpen(false);
      }
    });
    window.addEventListener("resize", function () {
      if (window.innerWidth >= 992) {
        setOpen(false);
      }
    });
  }

  // Auto-dismiss alerts after 6 seconds, but keep them readable first.
  document.addEventListener("DOMContentLoaded", function () {
    initSidebar();
    document.querySelectorAll(".alert-dismissible").forEach(function (el) {
      window.setTimeout(function () {
        try {
          var alert = bootstrap.Alert.getOrCreateInstance(el);
          alert.close();
        } catch (e) {
          /* bootstrap not loaded - leave the alert in place */
        }
      }, 6000);
    });
  });
})();
