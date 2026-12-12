/* CodeAxis Analytics & Live Dashboard
   - read-only JSON refresh every 30 s (AbortController, overlap-safe)
   - Chart.js rendering with empty/error states
   - isolated CSV Analytics Explorer (session-backed, never merged live) */
(function () {
  "use strict";

  var root = document.getElementById("analyticsRoot");
  if (!root) {
    return;
  }

  var URL_DATA = root.getAttribute("data-url-data");
  var URL_CSV_STATE = root.getAttribute("data-url-csv-state");
  var URL_CSV_UPLOAD = root.getAttribute("data-url-csv-upload");
  var URL_CSV_CHART = root.getAttribute("data-url-csv-chart");
  var URL_CSV_CLEAR = root.getAttribute("data-url-csv-clear");
  var DEFAULT_FROM = root.getAttribute("data-default-from") || "";
  var DEFAULT_TO = root.getAttribute("data-default-to") || "";

  var REFRESH_MS = 30000;
  var REQUEST_TIMEOUT_MS = 20000;

  var PALETTE = [
    "#1d4ed8",
    "#f5a623",
    "#60a5fa",
    "#ff8c00",
    "#2563eb",
    "#93c5fd",
    "#fbbf24",
    "#1e3a8a",
  ];

  var KPI_ICONS = {
    audit_events: "bi-shield-check",
    registered_users: "bi-people",
    active_accounts: "bi-person-check",
    signed_in_users: "bi-box-arrow-in-right",
    reports_generated: "bi-clipboard-data",
    csv_exports: "bi-download",
    successful_activities: "bi-check2-circle",
    failed_activities: "bi-x-circle",
    denied_activities: "bi-slash-circle",
    payments_pending: "bi-hourglass-split",
  };

  var chartInstances = {};
  var csvChart = null;
  var csvColumns = [];
  var csvDtypes = {};
  var inFlight = false;
  var activeController = null;
  var timer = null;

  var filtersForm = document.getElementById("analyticsFilters");
  var kpiContainer = document.getElementById("analyticsKpis");
  var sectionsContainer = document.getElementById("analyticsSections");
  var errorBox = document.getElementById("analyticsError");
  var updatedLabel = document.getElementById("analyticsUpdated");
  var refreshButton = document.getElementById("analyticsRefresh");

  function el(tag, className) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    return node;
  }

  function getCookie(name) {
    var cookies = document.cookie ? document.cookie.split(";") : [];
    for (var i = 0; i < cookies.length; i += 1) {
      var part = cookies[i].trim();
      if (part.indexOf(name + "=") === 0) {
        return decodeURIComponent(part.substring(name.length + 1));
      }
    }
    return null;
  }

  function csrfHeaders() {
    var headers = { Accept: "application/json" };
    var csrf = getCookie("csrftoken");
    if (csrf) {
      headers["X-CSRFToken"] = csrf;
    }
    return headers;
  }

  function fetchJson(url, options) {
    var config = options || {};
    config.credentials = "same-origin";
    config.headers = Object.assign(csrfHeaders(), config.headers || {});
    return fetch(url, config).then(function (response) {
      return response
        .json()
        .catch(function () {
          return {};
        })
        .then(function (body) {
          if (!response.ok) {
            var error = new Error(
              body.error || "Request failed (" + response.status + ")."
            );
            error.status = response.status;
            throw error;
          }
          return body;
        });
    });
  }

  function showError(message) {
    if (!errorBox) {
      return;
    }
    errorBox.textContent = message;
    errorBox.classList.remove("d-none");
  }

  function hideError() {
    if (!errorBox) {
      return;
    }
    errorBox.textContent = "";
    errorBox.classList.add("d-none");
  }

  function setBusy(busy) {
    if (refreshButton) {
      refreshButton.disabled = busy;
    }
    if (kpiContainer) {
      kpiContainer.setAttribute("aria-busy", busy ? "true" : "false");
    }
    if (sectionsContainer) {
      sectionsContainer.setAttribute("aria-busy", busy ? "true" : "false");
    }
  }

  function formatNumber(value) {
    if (typeof value !== "number") {
      return value;
    }
    if (Number.isInteger(value)) {
      return value.toLocaleString();
    }
    return value.toLocaleString(undefined, {
      maximumFractionDigits: 2,
    });
  }

  /* --- Live data refresh -------------------------------------------------- */

  function filterParams() {
    var params = new URLSearchParams();
    if (!filtersForm) {
      return params;
    }
    ["date_from", "date_to", "action", "role", "result", "category"].forEach(
      function (name) {
        var field = filtersForm.elements[name];
        if (field && field.value) {
          params.set(name, field.value);
        }
      }
    );
    return params;
  }

  function validateDates() {
    if (!filtersForm) {
      return true;
    }
    var from = filtersForm.elements.date_from
      ? filtersForm.elements.date_from.value
      : "";
    var to = filtersForm.elements.date_to
      ? filtersForm.elements.date_to.value
      : "";
    if (from && to && from > to) {
      showError("The from date must be on or before the to date.");
      return false;
    }
    return true;
  }

  function destroyCharts() {
    Object.keys(chartInstances).forEach(function (id) {
      try {
        chartInstances[id].destroy();
      } catch (err) {
        /* already gone */
      }
    });
    chartInstances = {};
  }

  function buildConfig(def) {
    var kind = def.kind || "bar";
    var isCircular = kind === "pie" || kind === "doughnut";
    var seriesData = def.series && def.series[0] ? def.series[0].data : [];
    var data;

    if (isCircular) {
      data = {
        labels: def.labels,
        datasets: [
          {
            label: def.y_label || def.title,
            data: seriesData,
            backgroundColor: def.labels.map(function (_label, index) {
              return PALETTE[index % PALETTE.length];
            }),
            borderColor: "#0a1a33",
            borderWidth: 1,
          },
        ],
      };
    } else {
      data = {
        labels: def.labels,
        datasets: (def.series || []).map(function (item, index) {
          var color = PALETTE[index % PALETTE.length];
          if (kind === "line") {
            return {
              label: item.label,
              data: item.data,
              borderColor: color,
              backgroundColor: color,
              tension: 0.3,
              fill: false,
              pointRadius: def.labels.length > 60 ? 0 : 2,
            };
          }
          return {
            label: item.label,
            data: item.data,
            backgroundColor: color,
            borderColor: color,
            borderWidth: 1,
          };
        }),
      };
    }

    var options = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          labels: { color: "#e5e7eb", boxWidth: 14 },
        },
        tooltip: {
          callbacks: {
            label: function (context) {
              var label = context.dataset.label
                ? context.dataset.label + ": "
                : "";
              return label + formatNumber(context.parsed.y !== undefined
                ? context.parsed.y
                : context.parsed);
            },
          },
        },
      },
    };

    if (!isCircular) {
      options.scales = {
        x: {
          ticks: {
            color: "#9ca3af",
            maxRotation: 45,
            autoSkip: true,
            maxTicksLimit: 16,
          },
          title: {
            display: !!def.x_label,
            text: def.x_label || "",
            color: "#9ca3af",
          },
          grid: { color: "rgba(255,255,255,0.06)" },
        },
        y: {
          beginAtZero: true,
          ticks: {
            color: "#9ca3af",
            callback: function (value) {
              return formatNumber(value);
            },
          },
          title: {
            display: !!def.y_label,
            text: def.y_label || "",
            color: "#9ca3af",
          },
          grid: { color: "rgba(255,255,255,0.06)" },
        },
      };
    }

    return { type: kind, data: data, options: options };
  }

  function buildChartCard(def) {
    var col = el("div", "col-md-6 col-xl-4");
    var card = el("div", "card chart-card border-0 shadow-sm h-100");
    var body = el("div", "card-body");

    var title = el("h3", "h6 card-title mb-2");
    title.textContent = def.title;
    body.appendChild(title);

    var wrap = el("div", "chart-canvas-wrap");
    var canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute(
      "aria-label",
      def.title + (def.y_label ? " — " + def.y_label : "")
    );
    wrap.appendChild(canvas);
    body.appendChild(wrap);

    if (def.available === false) {
      canvas.hidden = true;
      var note = el("p", "chart-empty small mb-0");
      note.textContent = def.note || "Data unavailable";
      wrap.appendChild(note);
    } else if (def.empty) {
      canvas.hidden = true;
      var empty = el("p", "chart-empty small text-white-50 mb-0");
      empty.textContent = "No data for the selected filters.";
      wrap.appendChild(empty);
    } else if (typeof Chart !== "undefined") {
      chartInstances[def.id] = new Chart(canvas, buildConfig(def));
    } else {
      canvas.hidden = true;
      var libError = el("p", "chart-error small mb-0");
      libError.textContent =
        "The chart library failed to load. Check your connection and reload.";
      wrap.appendChild(libError);
    }

    card.appendChild(body);
    col.appendChild(card);
    return col;
  }

  function renderKpis(kpis) {
    if (!kpiContainer) {
      return;
    }
    kpiContainer.innerHTML = "";
    (kpis || []).forEach(function (kpi) {
      var col = el("div", "col-6 col-md-4 col-xl-3");
      var card = el("div", "card chart-card kpi-card h-100 border-0 shadow-sm");
      var body = el("div", "card-body d-flex flex-column");

      var top = el(
        "div",
        "d-flex justify-content-between align-items-start gap-2"
      );
      var label = el("p", "kpi-label mb-0");
      label.textContent = kpi.label;
      var icon = el("i", "bi " + (KPI_ICONS[kpi.key] || "bi-bar-chart") + " kpi-icon");
      icon.setAttribute("aria-hidden", "true");
      top.appendChild(label);
      top.appendChild(icon);
      body.appendChild(top);

      var value = el("p", "kpi-value mb-1");
      value.textContent = kpi.display;
      if (!kpi.available) {
        value.classList.add("is-unavailable");
      }
      body.appendChild(value);

      var hint = el("p", "kpi-hint mb-0");
      hint.textContent = kpi.hint || "";
      body.appendChild(hint);

      card.appendChild(body);
      col.appendChild(card);
      kpiContainer.appendChild(col);
    });
    kpiContainer.setAttribute("aria-busy", "false");
  }

  function renderSections(sections, charts) {
    if (!sectionsContainer) {
      return;
    }
    destroyCharts();
    sectionsContainer.innerHTML = "";
    (sections || []).forEach(function (section) {
      var wrap = el("div", "mb-4");
      var heading = el("h2", "h5 section-title");
      heading.textContent = section.title;
      wrap.appendChild(heading);

      var row = el("div", "row g-3");
      (section.charts || []).forEach(function (chartId) {
        var def = charts ? charts[chartId] : null;
        if (def) {
          row.appendChild(buildChartCard(def));
        }
      });
      wrap.appendChild(row);
      sectionsContainer.appendChild(wrap);
    });
    sectionsContainer.setAttribute("aria-busy", "false");
  }

  function render(payload) {
    renderKpis(payload.kpis);
    renderSections(payload.sections, payload.charts);
    if (updatedLabel) {
      updatedLabel.textContent = "Last updated: " + (payload.generated_at || "");
    }
  }

  function refresh() {
    if (inFlight) {
      return;
    }
    if (!validateDates()) {
      return;
    }
    if (typeof Chart === "undefined") {
      showError(
        "The chart library failed to load. Check your connection and reload."
      );
      return;
    }
    inFlight = true;
    setBusy(true);

    var controller = new AbortController();
    activeController = controller;
    var timedOut = false;
    var timeoutId = setTimeout(function () {
      timedOut = true;
      controller.abort();
    }, REQUEST_TIMEOUT_MS);

    var url = URL_DATA + "?" + filterParams().toString();

    fetchJson(url, { signal: controller.signal })
      .then(function (payload) {
        render(payload);
        hideError();
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") {
          if (timedOut) {
            showError("The analytics request timed out. Try refreshing again.");
          }
          return;
        }
        showError((error && error.message) || "Could not refresh analytics.");
      })
      .finally(function () {
        clearTimeout(timeoutId);
        if (activeController === controller) {
          activeController = null;
        }
        inFlight = false;
        setBusy(false);
      });
  }

  function startTimer() {
    stopTimer();
    timer = setInterval(refresh, REFRESH_MS);
  }

  function stopTimer() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  /* --- CSV Analytics Explorer --------------------------------------------- */

  function setCsvStatus(element, message, kind) {
    if (!element) {
      return;
    }
    element.textContent = message || "";
    element.classList.remove("is-error", "is-success");
    if (kind) {
      element.classList.add(kind);
    }
  }

  function fillColumnSelect(select, placeholder, includeBlank) {
    if (!select) {
      return;
    }
    select.innerHTML = "";
    var first = document.createElement("option");
    first.value = "";
    first.textContent = placeholder;
    select.appendChild(first);
    csvColumns.forEach(function (column) {
      var option = document.createElement("option");
      option.value = column;
      var dtype = csvDtypes[column];
      option.textContent =
        column + (dtype ? " (" + dtype + ")" : "");
      select.appendChild(option);
    });
    if (includeBlank) {
      /* placeholder already added */
    }
  }

  function renderCsvPanel(state) {
    var panel = document.getElementById("csvPanel");
    if (!panel || !state || !state.loaded) {
      hideCsvPanel();
      return;
    }
    panel.classList.remove("d-none");

    csvColumns = state.columns || [];
    csvDtypes = state.dtypes || {};

    var title = document.getElementById("csvPanelTitle");
    if (title) {
      title.textContent = "Dataset: " + (state.filename || "uploaded.csv");
    }
    var meta = document.getElementById("csvPanelMeta");
    if (meta) {
      meta.textContent =
        formatNumber(state.row_count) +
        " rows × " +
        state.column_count +
        " columns · kept in your session only, never imported into CodeAxis data";
    }

    var warnings = document.getElementById("csvWarnings");
    if (warnings) {
      warnings.innerHTML = "";
      var list = state.warnings || [];
      list.forEach(function (warning) {
        var item = document.createElement("li");
        item.textContent = warning;
        warnings.appendChild(item);
      });
      warnings.classList.toggle("d-none", list.length === 0);
    }

    var table = document.getElementById("csvPreviewTable");
    if (table) {
      var thead = table.querySelector("thead");
      var tbody = table.querySelector("tbody");
      thead.innerHTML = "";
      tbody.innerHTML = "";
      var headRow = document.createElement("tr");
      (state.preview.columns || []).forEach(function (column) {
        var th = document.createElement("th");
        th.scope = "col";
        th.textContent = column;
        headRow.appendChild(th);
      });
      thead.appendChild(headRow);
      (state.preview.rows || []).forEach(function (row) {
        var tr = document.createElement("tr");
        row.forEach(function (cell) {
          var td = document.createElement("td");
          td.textContent = cell === "" ? "—" : cell;
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
    }

    var note = document.getElementById("csvPreviewNote");
    if (note) {
      note.textContent = state.preview.truncated
        ? "Showing the first " +
          state.preview.rows.length +
          " of " +
          formatNumber(state.row_count) +
          " rows."
        : "Showing all " +
          formatNumber(state.row_count) +
          " rows in the preview.";
    }

    fillColumnSelect(
      document.getElementById("csvCategoryColumn"),
      "Choose a column…"
    );
    fillColumnSelect(
      document.getElementById("csvValueColumn"),
      "— count rows only —"
    );
    fillColumnSelect(document.getElementById("csvFilterColumn"), "No filter");

    var filterValue = document.getElementById("csvFilterValue");
    if (filterValue) {
      filterValue.value = "";
      filterValue.disabled = true;
    }

    setCsvStatus(
      document.getElementById("csvUploadStatus"),
      "Loaded " + formatNumber(state.row_count) + " rows.",
      "is-success"
    );
  }

  function hideCsvPanel() {
    var panel = document.getElementById("csvPanel");
    if (panel) {
      panel.classList.add("d-none");
    }
    if (csvChart) {
      try {
        csvChart.destroy();
      } catch (err) {
        /* already gone */
      }
      csvChart = null;
    }
    csvColumns = [];
    csvDtypes = {};
    setCsvStatus(document.getElementById("csvUploadStatus"), "", null);
    setCsvStatus(document.getElementById("csvChartStatus"), "", null);
  }

  function loadCsvState() {
    fetchJson(URL_CSV_STATE)
      .then(function (state) {
        if (state.loaded) {
          renderCsvPanel(state);
        } else {
          hideCsvPanel();
        }
      })
      .catch(function () {
        /* Explorer is optional; stay silent if state cannot load. */
      });
  }

  function renderCsvChart(result) {
    var canvas = document.getElementById("csvChartCanvas");
    var emptyMessage = document.getElementById("csvChartEmpty");
    var title = document.getElementById("csvChartTitle");
    if (!canvas) {
      return;
    }
    if (csvChart) {
      try {
        csvChart.destroy();
      } catch (err) {
        /* already gone */
      }
      csvChart = null;
    }
    if (title) {
      title.textContent =
        (result.category_column || "Dataset") +
        " — " +
        (result.aggregation || "count") +
        " by " +
        (result.category_column || "");
    }
    if (result.empty || !result.labels || result.labels.length === 0) {
      canvas.hidden = true;
      if (emptyMessage) {
        emptyMessage.classList.remove("d-none");
      }
      return;
    }
    canvas.hidden = false;
    if (emptyMessage) {
      emptyMessage.classList.add("d-none");
    }
    if (typeof Chart === "undefined") {
      canvas.hidden = true;
      if (emptyMessage) {
        emptyMessage.textContent =
          "The chart library failed to load. Check your connection and reload.";
        emptyMessage.classList.remove("d-none");
      }
      return;
    }
    var kind = result.chart_type || "bar";
    var def = {
      kind: kind,
      title: title ? title.textContent : "CSV chart",
      x_label: result.category_column,
      y_label: result.aggregation || "count",
      labels: result.labels,
      series: [
        {
          label:
            (result.aggregation || "count") +
            (result.value_column ? " of " + result.value_column : ""),
          data: result.values,
        },
      ],
    };
    csvChart = new Chart(canvas, buildConfig(def));
  }

  function bindEvents() {
    if (filtersForm) {
      filtersForm.addEventListener("submit", function (event) {
        event.preventDefault();
        hideError();
        refresh();
      });
    }

    var clearFilters = document.getElementById("analyticsClearFilters");
    if (clearFilters) {
      clearFilters.addEventListener("click", function () {
        if (!filtersForm) {
          return;
        }
        filtersForm.elements.date_from.value = DEFAULT_FROM;
        filtersForm.elements.date_to.value = DEFAULT_TO;
        filtersForm.elements.action.value = "";
        filtersForm.elements.role.value = "";
        filtersForm.elements.result.value = "";
        filtersForm.elements.category.value = "";
        hideError();
        refresh();
      });
    }

    if (refreshButton) {
      refreshButton.addEventListener("click", function () {
        refresh();
      });
    }

    var uploadForm = document.getElementById("csvUploadForm");
    if (uploadForm) {
      uploadForm.addEventListener("submit", function (event) {
        event.preventDefault();
        var status = document.getElementById("csvUploadStatus");
        var fileInput = document.getElementById("csvFile");
        if (!fileInput || !fileInput.files || !fileInput.files[0]) {
          setCsvStatus(status, "Choose a CSV file to upload.", "is-error");
          return;
        }
        var formData = new FormData();
        formData.append("file", fileInput.files[0]);
        setCsvStatus(status, "Uploading…", null);
        fetchJson(URL_CSV_UPLOAD, { method: "POST", body: formData })
          .then(function (state) {
            renderCsvPanel(state);
          })
          .catch(function (error) {
            setCsvStatus(
              status,
              (error && error.message) || "Upload failed.",
              "is-error"
            );
          });
      });
    }

    var chartForm = document.getElementById("csvChartForm");
    if (chartForm) {
      chartForm.addEventListener("submit", function (event) {
        event.preventDefault();
        var status = document.getElementById("csvChartStatus");
        var formData = new FormData(chartForm);
        setCsvStatus(status, "Building chart…", null);
        fetchJson(URL_CSV_CHART, { method: "POST", body: formData })
          .then(function (result) {
            renderCsvChart(result);
            setCsvStatus(
              status,
              "Analysed " +
                formatNumber(result.analyzed_rows) +
                " rows · " +
                result.points +
                " points" +
                (result.truncated ? " (limited by Max points)" : ""),
              "is-success"
            );
          })
          .catch(function (error) {
            setCsvStatus(
              status,
              (error && error.message) || "Could not build the chart.",
              "is-error"
            );
          });
      });
    }

    var filterColumn = document.getElementById("csvFilterColumn");
    var filterValue = document.getElementById("csvFilterValue");
    if (filterColumn && filterValue) {
      filterColumn.addEventListener("change", function () {
        filterValue.disabled = !filterColumn.value;
        if (!filterColumn.value) {
          filterValue.value = "";
        }
      });
    }

    var clearButton = document.getElementById("csvClearButton");
    if (clearButton) {
      clearButton.addEventListener("click", function () {
        fetchJson(URL_CSV_CLEAR, { method: "POST", body: "" })
          .then(function () {
            hideCsvPanel();
            var fileInput = document.getElementById("csvFile");
            if (fileInput) {
              fileInput.value = "";
            }
          })
          .catch(function (error) {
            setCsvStatus(
              document.getElementById("csvUploadStatus"),
              (error && error.message) || "Could not clear the dataset.",
              "is-error"
            );
          });
      });
    }

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        stopTimer();
        if (activeController) {
          activeController.abort();
        }
      } else {
        startTimer();
        refresh();
      }
    });

    window.addEventListener("pagehide", stopTimer);
  }

  function init() {
    if (typeof Chart !== "undefined") {
      Chart.defaults.color = "#cbd5e1";
      Chart.defaults.borderColor = "rgba(255,255,255,0.08)";
    }
    bindEvents();
    refresh();
    startTimer();
    loadCsvState();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
