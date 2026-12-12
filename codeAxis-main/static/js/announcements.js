/* CodeAxis team announcement dashboard feed (async progressive load). */
(function () {
  "use strict";

  var FEED_URL = "/announcements/dashboard/";
  var DISMISS_URL_TEMPLATE = "/announcements/{id}/dismiss/";
  var POPUP_STORAGE_PREFIX = "ca_announcement_seen_";
  var loaded = false;

  function storageAvailable() {
    try {
      var key = "__ca_probe__";
      window.localStorage.setItem(key, "1");
      window.localStorage.removeItem(key);
      return true;
    } catch (err) {
      return false;
    }
  }

  var hasStorage = storageAvailable();

  function getCookie(name) {
    var cookies = document.cookie ? document.cookie.split(";") : [];
    for (var i = 0; i < cookies.length; i += 1) {
      var cookie = cookies[i].trim();
      if (cookie.indexOf(name + "=") === 0) {
        return decodeURIComponent(cookie.substring(name.length + 1));
      }
    }
    return null;
  }

  function dismissUrl(id) {
    return DISMISS_URL_TEMPLATE.replace("{id}", String(id));
  }

  function postDismiss(id) {
    if (!id) {
      return Promise.resolve();
    }
    var csrf = getCookie("csrftoken");
    var headers = {
      Accept: "application/json",
      "X-Requested-With": "XMLHttpRequest",
    };
    if (csrf) {
      headers["X-CSRFToken"] = csrf;
    }
    return fetch(dismissUrl(id), {
      method: "POST",
      credentials: "same-origin",
      headers: headers,
      body: "",
    }).then(function (response) {
      if (!response.ok && response.status !== 400) {
        throw new Error("Dismiss failed: " + response.status);
      }
      return response;
    });
  }

  function seenKey(id) {
    return POPUP_STORAGE_PREFIX + String(id);
  }

  function hasSeen(id) {
    if (!hasStorage) {
      return false;
    }
    return window.localStorage.getItem(seenKey(id)) === "1";
  }

  function markSeen(id) {
    if (!hasStorage) {
      return;
    }
    try {
      window.localStorage.setItem(seenKey(id), "1");
    } catch (err) {
      /* Quota or private mode — server dismissal is the source of truth. */
    }
  }

  function injectHtml(container, htmlList) {
    if (!container || !htmlList || !htmlList.length) {
      return false;
    }
    var wrapper = document.createElement("div");
    wrapper.innerHTML = htmlList.join("");
    while (wrapper.firstChild) {
      container.appendChild(wrapper.firstChild);
    }
    container.hidden = false;
    return true;
  }

  function clearSlotIfEmpty(container) {
    if (container && container.children.length === 0) {
      container.hidden = true;
    }
  }

  function removeAnnouncementNode(root, id) {
    if (!root || !id) {
      return;
    }
    var nodes = root.querySelectorAll(
      '[data-announcement-id="' + String(id) + '"]'
    );
    nodes.forEach(function (node) {
      node.remove();
    });
    clearSlotIfEmpty(root);
  }

  function bindPopupDismiss(popup) {
    if (!popup) {
      return;
    }
    var id = popup.getAttribute("data-announcement-id");
    var dismissible = popup.getAttribute("data-announcement-dismissible") === "1";
    if (!dismissible || !id) {
      return;
    }
    popup.addEventListener("hide.bs.modal", function () {
      markSeen(id);
      postDismiss(id).catch(function () {
        /* Keep local hide; next feed load still excludes after success. */
      });
    });
  }

  function showFirstPopup(container) {
    if (!container) {
      return;
    }
    var popup = container.querySelector(".announcement-popup");
    if (!popup) {
      return;
    }
    var id = popup.getAttribute("data-announcement-id");
    var dismissible = popup.getAttribute("data-announcement-dismissible") === "1";
    // Server already excludes dismissed items; localStorage is a fast path
    // for the same browser between feed refreshes.
    if (id && dismissible && hasSeen(id)) {
      popup.remove();
      clearSlotIfEmpty(container);
      return;
    }
    if (typeof window.bootstrap === "undefined" || !window.bootstrap.Modal) {
      return;
    }
    var modal = window.bootstrap.Modal.getOrCreateInstance(popup, {
      backdrop: dismissible ? true : "static",
      keyboard: dismissible,
    });
    bindPopupDismiss(popup);
    // Defer one frame so the dashboard shell paints first.
    window.requestAnimationFrame(function () {
      modal.show();
    });
  }

  function bindDismissButtons(root) {
    if (!root) {
      return;
    }
    root.querySelectorAll(".announcement-dismiss").forEach(function (button) {
      button.addEventListener("click", function () {
        var id = button.getAttribute("data-announcement-id");
        if (id) {
          markSeen(id);
          postDismiss(id)
            .then(function () {
              removeAnnouncementNode(root, id);
            })
            .catch(function () {
              /* Still hide locally so the UI stays responsive. */
              removeAnnouncementNode(root, id);
            });
        } else {
          var card = button.closest("[data-announcement-id]");
          if (card) {
            card.remove();
          }
          clearSlotIfEmpty(root);
        }
      });
    });
  }

  function loadFeed() {
    if (loaded) {
      return;
    }
    loaded = true;
    var bannerSlot = document.getElementById("announcementBanners");
    var cardSlot = document.getElementById("announcementCards");
    var popupSlot = document.getElementById("announcementPopups");
    if (!bannerSlot && !cardSlot && !popupSlot) {
      return;
    }

    fetch(FEED_URL, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Feed request failed: " + response.status);
        }
        return response.json();
      })
      .then(function (data) {
        injectHtml(bannerSlot, data.banners);
        injectHtml(cardSlot, data.cards);
        injectHtml(popupSlot, data.popups);
        bindDismissButtons(bannerSlot);
        bindDismissButtons(cardSlot);
        showFirstPopup(popupSlot);
      })
      .catch(function () {
        /* Silent: dashboard remains fully usable without announcements. */
      });
  }

  function init() {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", loadFeed);
    } else {
      loadFeed();
    }
  }

  init();
})();
