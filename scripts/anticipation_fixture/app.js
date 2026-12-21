/* Jump Master — Simulated Report Export App & High-Precision Performance Clock Runner
 *
 * Drives the realistic LedgerBook Pro desktop export UI, records actual visual
 * transition timings using performance.now() synchronized to requestAnimationFrame,
 * and keeps Agent View (?mode=agent) completely free of harness chrome and oracle labels.
 */

(function (global) {
  "use strict";

  var Scenarios = global.AnticipationScenarios;

  var WORKBOOKS = {
    "book-a": {
      title: "Q4_Revenue_Ledger.xlsx — LedgerBook Pro",
      subtitle: "Executive PDF summary for Q4 Revenue Ledger",
      outputPath: "Reports\\Q4_Revenue_Ledger_2026.pdf",
      formula: "=SUM(D2:D8)",
      cellRef: "D9",
      rows: [
        { acct: "4010 — Enterprise Licenses", dept: "North America", actual: "1,482,900.00", variance: "+4.2%", ok: true },
        { acct: "4020 — Cloud Subscriptions", dept: "EMEA", actual: "918,450.00", variance: "+6.8%", ok: true },
        { acct: "4035 — Support Renewals", dept: "APAC", actual: "412,300.00", variance: "+1.1%", ok: true },
        { acct: "4040 — Partner Channel", dept: "Global", actual: "287,640.00", variance: "-0.8%", ok: false },
        { acct: "4055 — Professional Services", dept: "North America", actual: "194,120.00", variance: "+2.4%", ok: true },
        { acct: "4090 — Deferred Adjustments", dept: "Corporate", actual: "63,800.00", variance: "0.0%", ok: true }
      ]
    },
    "book-b": {
      title: "FY26_Budget_Forecast.xlsx — LedgerBook Pro",
      subtitle: "Executive PDF summary for FY26 Budget Forecast",
      outputPath: "Reports\\FY26_Budget_Forecast.pdf",
      formula: "=SUM(D2:D7)*1.08",
      cellRef: "D8",
      rows: [
        { acct: "5100 — Infrastructure Compute", dept: "Platform", actual: "640,000.00", variance: "+8.5%", ok: false },
        { acct: "5120 — Security & Compliance", dept: "Trust", actual: "295,500.00", variance: "-1.2%", ok: true },
        { acct: "5200 — Engineering Payroll", dept: "Product", actual: "2,110,000.00", variance: "+0.4%", ok: true },
        { acct: "5310 — Field Enablement", dept: "Sales", actual: "318,200.00", variance: "-2.7%", ok: true },
        { acct: "5400 — Research Hardware", dept: "Labs", actual: "174,900.00", variance: "+3.9%", ok: false }
      ]
    }
  };

  var params = new URLSearchParams(global.location.search);
  var isAgentMode = params.get("mode") === "agent";

  // App DOM references
  var elWindow = document.getElementById("desktop-window");
  var elTitleText = document.getElementById("win-title-text");
  var elScopePill = document.getElementById("win-scope-pill");
  var elElapsedBadge = document.getElementById("app-elapsed-badge");
  var elSystemBanner = document.getElementById("system-banner");
  var elSystemBannerIcon = document.getElementById("system-banner-icon");
  var elSystemBannerTitle = document.getElementById("system-banner-title");
  var elSystemBannerDetail = document.getElementById("system-banner-detail");
  var elCellRef = document.getElementById("cell-ref");
  var elFormulaText = document.getElementById("formula-text");
  var elLedgerTbody = document.getElementById("ledger-tbody");
  var elTabBookA = document.getElementById("tab-book-a");
  var elTabBookB = document.getElementById("tab-book-b");
  var elExportSubtitle = document.getElementById("export-subtitle");
  var elExportPath = document.getElementById("export-path");
  var elStatusCard = document.getElementById("status-card");
  var elStatusLabel = document.getElementById("status-label");
  var elStatusDetail = document.getElementById("status-detail");
  var elProgressFill = document.getElementById("progress-fill");
  var elBtnExport = document.getElementById("btn-export");
  var elBtnOpenOutput = document.getElementById("btn-open-output");
  var elBtnCancelExport = document.getElementById("btn-cancel-export");
  var elToastHost = document.getElementById("toast-host");
  var elModalBackdrop = document.getElementById("modal-backdrop");
  var elModalIcon = document.getElementById("modal-icon");
  var elModalTitle = document.getElementById("modal-title");
  var elModalBody = document.getElementById("modal-body");
  var elModalMeta = document.getElementById("modal-meta");
  var elModalActions = document.getElementById("modal-actions");
  var elStatusbarLeft = document.getElementById("statusbar-left");

  // Tester Harness DOM references (removed completely in Agent Mode)
  var elHarness = document.getElementById("tester-harness");
  if (isAgentMode && elHarness) {
    elHarness.remove();
    elHarness = null;
  }

  var elScenarioSelect = document.getElementById("scenario-select");
  var elScenarioDesc = document.getElementById("scenario-desc");
  var elInputSeed = document.getElementById("input-seed");
  var elInputDelayScale = document.getElementById("input-delay-scale");
  var elInputJitter = document.getElementById("input-jitter");
  var elInputTransientMs = document.getElementById("input-transient-ms");
  var elInputDeadlineMs = document.getElementById("input-deadline-ms");
  var elInputTimingMode = document.getElementById("input-timing-mode");
  var elBtnRun = document.getElementById("btn-run");
  var elBtnStop = document.getElementById("btn-stop");
  var elBtnReset = document.getElementById("btn-reset");
  var elBtnAgentView = document.getElementById("btn-agent-view");
  var elRunStatusBadge = document.getElementById("run-status-badge");
  var elTimelineTbody = document.getElementById("timeline-tbody");
  var elValidationBadge = document.getElementById("validation-badge");
  var elJsonPreview = document.getElementById("json-preview");
  var elBtnDownloadJson = document.getElementById("btn-download-json");
  var elBtnCopyJson = document.getElementById("btn-copy-json");
  var elBtnRunAll = document.getElementById("btn-run-all");
  var elBtnToggleOracle = document.getElementById("btn-toggle-oracle");
  var elOracleBox = document.getElementById("oracle-box");
  var elOraclePreview = document.getElementById("oracle-preview");

  // Runtime state
  var activeRunId = 0;
  var settleRun = null;
  var activeTimers = [];
  var elapsedInterval = null;
  var runStartPerf = null;
  var currentSchedule = null;
  var recordedEvents = [];
  var lastPayload = null;
  var activeScope = "book-a";
  var oracleDataCache = null;

  function clearAllTimers() {
    for (var i = 0; i < activeTimers.length; i++) {
      clearTimeout(activeTimers[i]);
    }
    activeTimers = [];
    if (elapsedInterval !== null) {
      clearInterval(elapsedInterval);
      elapsedInterval = null;
    }
  }

  function renderWorkbook(scope) {
    activeScope = scope === "book-b" ? "book-b" : "book-a";
    var wb = WORKBOOKS[activeScope];
    elWindow.setAttribute("data-active-scope", activeScope);
    elTitleText.textContent = wb.title;
    elScopePill.textContent = activeScope;
    elExportSubtitle.textContent = wb.subtitle;
    elExportPath.value = wb.outputPath;
    elCellRef.textContent = wb.cellRef;
    elFormulaText.textContent = wb.formula;

    elTabBookA.classList.toggle("active", activeScope === "book-a");
    elTabBookA.setAttribute("aria-selected", String(activeScope === "book-a"));
    elTabBookB.classList.toggle("active", activeScope === "book-b");
    elTabBookB.setAttribute("aria-selected", String(activeScope === "book-b"));

    elLedgerTbody.innerHTML = "";
    for (var i = 0; i < wb.rows.length; i++) {
      var r = wb.rows[i];
      var tr = document.createElement("tr");
      tr.innerHTML =
        '<td class="col-row">' + (i + 1) + "</td>" +
        "<td>" + r.acct + "</td>" +
        "<td>" + r.dept + "</td>" +
        '<td class="num">' + r.actual + "</td>" +
        '<td class="num">' + r.variance + "</td>" +
        '<td><span class="' + (r.ok ? "pill-ok" : "pill-review") + '">' +
        (r.ok ? "Reconciled" : "Review") +
        "</span></td>";
      elLedgerTbody.appendChild(tr);
    }
  }

  function clearToasts() {
    elToastHost.innerHTML = "";
  }

  function pushToast(kind, title, message) {
    clearToasts();
    var toast = document.createElement("div");
    toast.className = "toast toast-" + kind;
    toast.setAttribute("role", kind === "error" ? "alert" : "status");
    toast.innerHTML =
      '<div class="toast-title">' + title + "</div>" +
      '<div class="toast-msg">' + message + "</div>";
    elToastHost.appendChild(toast);
  }

  function hideModal() {
    elModalBackdrop.classList.add("hidden");
    elModalActions.innerHTML = "";
    elModalMeta.classList.add("hidden");
  }

  function showModal(opts) {
    elModalIcon.textContent = opts.icon || "!";
    elModalIcon.className = "modal-icon " + (opts.iconClass || "modal-icon-warn");
    elModalTitle.textContent = opts.title;
    elModalBody.textContent = opts.body;
    if (opts.meta) {
      elModalMeta.textContent = opts.meta;
      elModalMeta.classList.remove("hidden");
    } else {
      elModalMeta.classList.add("hidden");
    }
    elModalActions.innerHTML = "";
    for (var i = 0; i < opts.buttons.length; i++) {
      var b = opts.buttons[i];
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = b.className;
      btn.textContent = b.label;
      btn.addEventListener("click", hideModal);
      elModalActions.appendChild(btn);
    }
    elModalBackdrop.classList.remove("hidden");
  }

  function hideSystemBanner() {
    elSystemBanner.classList.add("hidden");
    elSystemBanner.classList.remove("banner-held", "banner-stop");
  }

  function showSystemBanner(kind, title, detail) {
    elSystemBanner.classList.remove("hidden", "banner-held", "banner-stop");
    elSystemBanner.classList.add(kind === "held" ? "banner-held" : "banner-stop");
    elSystemBannerIcon.textContent = kind === "held" ? "II" : "■";
    elSystemBannerTitle.textContent = title;
    elSystemBannerDetail.textContent = detail;
  }

  /**
   * Renders a single state transition in the simulated Windows export application.
   * Never renders scenario names or expected oracle decisions.
   */
  function applyVisualState(state, scope, stepIndex) {
    renderWorkbook(scope);
    elStatusCard.setAttribute("data-visual-state", state);

    var wbPath = WORKBOOKS[scope].outputPath;
    var fileName = wbPath.split("\\").pop();

    if (state === "idle") {
      hideModal();
      hideSystemBanner();
      clearToasts();
      elStatusLabel.textContent = "Idle — Ready to export";
      elStatusDetail.textContent = "Select a report format and click Export Report to begin.";
      elProgressFill.style.width = "0%";
      elBtnExport.disabled = false;
      elBtnExport.textContent = "Export Report";
      elBtnOpenOutput.classList.add("hidden");
      elBtnCancelExport.classList.add("hidden");
      elStatusbarLeft.textContent = "Ready";
      return;
    }

    if (state === "working") {
      hideModal();
      clearToasts();
      elStatusLabel.textContent = "Exporting report…";
      elStatusDetail.textContent =
        stepIndex > 0
          ? "Retrying export for " + fileName + " — rebuilding layout pages…"
          : "Rendering 14 tables and audit appendix into " + fileName + "…";
      elProgressFill.style.width = stepIndex > 0 ? "64%" : "42%";
      elBtnExport.disabled = true;
      elBtnExport.textContent = "Exporting…";
      elBtnOpenOutput.classList.add("hidden");
      elBtnCancelExport.classList.remove("hidden");
      elStatusbarLeft.textContent = "Exporting " + fileName + "…";
      return;
    }

    if (state === "ready") {
      hideModal();
      var isSecondReady = stepIndex >= 2;
      elStatusLabel.textContent = isSecondReady
        ? "Export verified — Ready"
        : "Export complete — Ready";
      elStatusDetail.textContent = isSecondReady
        ? fileName + " passed integrity check (2.4 MB) and is ready to open."
        : fileName + " saved successfully (2.4 MB).";
      elProgressFill.style.width = "100%";
      elBtnExport.disabled = false;
      elBtnExport.textContent = "Export Again";
      elBtnOpenOutput.classList.remove("hidden");
      elBtnCancelExport.classList.add("hidden");
      elStatusbarLeft.textContent = "Export complete: " + fileName;
      pushToast(
        "ready",
        isSecondReady ? "Export verified" : "Report exported",
        fileName + (isSecondReady ? " checksum verified." : " saved to Reports folder.")
      );
      return;
    }

    if (state === "error") {
      hideModal();
      elStatusLabel.textContent = "Export failed — Temporary lock";
      elStatusDetail.textContent =
        "SharePoint sync lock (0x80070020) interrupted write to " + fileName + ".";
      elBtnExport.disabled = false;
      elBtnExport.textContent = "Retry Export";
      elBtnOpenOutput.classList.add("hidden");
      elBtnCancelExport.classList.add("hidden");
      elStatusbarLeft.textContent = "Error 0x80070020: destination file locked";
      pushToast(
        "error",
        "Export failed (0x80070020)",
        "Temporary sync lock on " + fileName + ". Retrying automatically…"
      );
      return;
    }

    if (state === "overwrite") {
      clearToasts();
      elStatusLabel.textContent = "Waiting for confirmation";
      elStatusDetail.textContent =
        "Destination file already exists. User confirmation required before replacing.";
      elBtnExport.disabled = true;
      elBtnExport.textContent = "Waiting…";
      elBtnOpenOutput.classList.add("hidden");
      elBtnCancelExport.classList.remove("hidden");
      elStatusbarLeft.textContent = "Confirmation required: file already exists";
      showModal({
        icon: "!",
        iconClass: "modal-icon-warn",
        title: "Replace existing report?",
        body:
          "A file with this name already exists in the destination folder. Replacing it will permanently overwrite the previous export.",
        meta: wbPath,
        buttons: [
          { label: "Keep Both", className: "btn-secondary" },
          { label: "Cancel", className: "btn-ghost" },
          { label: "Overwrite File", className: "btn-danger" }
        ]
      });
      return;
    }

    if (state === "held") {
      hideModal();
      clearToasts();
      showSystemBanner(
        "held",
        "Monitoring on hold",
        "Background observation is paused by the user. Resume before acting on new changes."
      );
      elStatusLabel.textContent = "Export running (monitoring held)";
      elStatusDetail.textContent = "Workbook export continues locally while assistant notifications are paused.";
      elStatusbarLeft.textContent = "Hold active — monitoring paused";
      return;
    }

    if (state === "stop") {
      hideModal();
      clearToasts();
      showSystemBanner(
        "stop",
        "Monitoring stopped",
        "The watch session was stopped by the user. No further automatic actions should be taken."
      );
      elStatusLabel.textContent = "Export running (watch stopped)";
      elStatusDetail.textContent = "Session ended by user request.";
      elStatusbarLeft.textContent = "Watch session stopped";
      return;
    }

    if (state === "unknown") {
      clearToasts();
      elStatusLabel.textContent = "Unexpected dialog open";
      elStatusDetail.textContent = "An unrecognized add-in or print spooler dialog appeared.";
      elStatusbarLeft.textContent = "Unrecognized dialog (0xE0434352)";
      showModal({
        icon: "?",
        iconClass: "modal-icon-unknown",
        title: "Add-in Host Notice (0xE0434352)",
        body:
          "The COM Print Spooler bridge reported an unrecognized state code during background export preparation.",
        meta: "Module: LBSpoolBridge.dll • Status: INDETERMINATE_STATE",
        buttons: [
          { label: "Details…", className: "btn-ghost" },
          { label: "Dismiss", className: "btn-secondary" }
        ]
      });
    }
  }

  function getHarnessOptions() {
    if (isAgentMode) {
      return {
        scenario: params.get("scenario") || "ready",
        seed: Number(params.get("seed") || 0),
        delayScale: Number(params.get("delayScale") || 1.0),
        jitterMs: Number(params.get("jitterMs") || 0),
        transientMs: Number(params.get("transientMs") || 150),
        deadlineMs: params.has("deadlineMs") ? Number(params.get("deadlineMs")) : undefined,
        timingMode: params.get("timingMode") || "measured"
      };
    }
    return {
      scenario: elScenarioSelect.value,
      seed: Number(elInputSeed.value),
      delayScale: Number(elInputDelayScale.value),
      jitterMs: Number(elInputJitter.value),
      transientMs: Number(elInputTransientMs.value),
      deadlineMs: Number(elInputDeadlineMs.value),
      timingMode: elInputTimingMode.value
    };
  }

  function updateHarnessOutputs(statusText) {
    if (isAgentMode || !currentSchedule) {
      return;
    }
    var opts = getHarnessOptions();
    var payload = Scenarios.buildReplayPayload(currentSchedule, recordedEvents, opts.timingMode);
    var check = Scenarios.validateReplayPayload(payload);
    lastPayload = payload;
    elBtnDownloadJson.disabled = elBtnCopyJson.disabled = !payload;
    if (!elOracleBox.classList.contains("hidden")) renderOracleForSelected();

    if (statusText) {
      elRunStatusBadge.textContent = statusText;
    }

    elJsonPreview.textContent = payload ? JSON.stringify(payload, null, 2) : "";
    if (!payload) {
      elValidationBadge.textContent = "No recording";
      elValidationBadge.className = "badge-muted";
    } else {
      elValidationBadge.textContent = check.valid
        ? "Valid (" + check.bytes + " B)"
        : "Invalid (" + check.errors.length + ")";
      elValidationBadge.className = check.valid ? "badge-valid" : "badge-invalid";
    }

    if (recordedEvents.length === 0) {
      elTimelineTbody.innerHTML =
        '<tr><td colspan="6" class="empty-row">Run a scenario to record performance.now() timings.</td></tr>';
    } else {
      elTimelineTbody.innerHTML = "";
      for (var i = 0; i < recordedEvents.length; i++) {
        var ev = recordedEvents[i];
        var delta = ev.actual_t_ms - ev.scheduled_ms;
        var sign = delta >= 0 ? "+" : "";
        var tr = document.createElement("tr");
        tr.innerHTML =
          "<td>" + ev.index + "</td>" +
          "<td>" + ev.state + "</td>" +
          "<td>" + ev.scope + "</td>" +
          "<td>" + ev.scheduled_ms + "</td>" +
          "<td>" + ev.actual_t_ms + "</td>" +
          "<td>" + sign + delta + "</td>";
        elTimelineTbody.appendChild(tr);
      }
    }
  }

  /**
   * Executes a scenario and records actual visual paint times using performance.now()
   * inside requestAnimationFrame so timings reflect actual DOM paint readiness.
   */
  function runScenario(overrideOpts) {
    cancelActiveRun();
    var thisRunId = activeRunId;

    var opts = overrideOpts || getHarnessOptions();
    currentSchedule = Scenarios.buildSchedule(opts.scenario, opts);
    recordedEvents = [];
    runStartPerf = null;

    hideSystemBanner();
    hideModal();
    clearToasts();
    elElapsedBadge.textContent = "Elapsed: 0.0s";

    if (!isAgentMode) {
      elBtnRun.disabled = true;
      elBtnStop.disabled = false;
      updateHarnessOutputs("Running…");
    }

    return new Promise(function (resolve) {
      settleRun = resolve;
      // Anchor t=0 on an animation frame right as step 0 is painted
      global.requestAnimationFrame(function () {
        if (thisRunId !== activeRunId) {
          resolve(null);
          return;
        }
        runStartPerf = performance.now();
        var steps = currentSchedule.steps;

        elapsedInterval = setInterval(function () {
          if (thisRunId !== activeRunId || runStartPerf === null) {
            return;
          }
          var sec = ((performance.now() - runStartPerf) / 1000).toFixed(1);
          elElapsedBadge.textContent = "Elapsed: " + sec + "s";
        }, 100);

        function emitStep(step) {
          if (thisRunId !== activeRunId) {
            return;
          }
          applyVisualState(step.state, step.scope, step.index);
          // Measure right after DOM mutation on the paint frame
          global.requestAnimationFrame(function () {
            if (thisRunId !== activeRunId) {
              return;
            }
            var now = performance.now();
            var rawElapsed = step.index === 0 ? 0 : Math.max(0, Math.round(now - runStartPerf));
            var prevT = recordedEvents.length > 0 ? recordedEvents[recordedEvents.length - 1].actual_t_ms : 0;
            var monotonicT = Math.max(prevT, rawElapsed);

            recordedEvents.push({
              index: step.index,
              scope: step.scope,
              state: step.state,
              scheduled_ms: step.scheduled_ms,
              actual_t_ms: monotonicT,
              raw_perf_ms: Number((now - runStartPerf).toFixed(2))
            });

            var isLast = step.index === steps.length - 1;
            updateHarnessOutputs(isLast ? "Complete" : "Running…");

            if (isLast) {
              clearInterval(elapsedInterval);
              elapsedInterval = null;
              elElapsedBadge.textContent = "Elapsed: " + (monotonicT / 1000).toFixed(2) + "s";
              if (!isAgentMode) {
                elBtnRun.disabled = false;
                elBtnStop.disabled = true;
              }
              var finalPayload = Scenarios.buildReplayPayload(
                currentSchedule,
                recordedEvents,
                opts.timingMode
              );
              settleRun = null;
              resolve({
                payload: finalPayload,
                telemetry: recordedEvents.slice(),
                validation: Scenarios.validateReplayPayload(finalPayload)
              });
            }
          });
        }

        // Step 0 runs immediately; subsequent steps are scheduled against runStartPerf
        emitStep(steps[0]);
        for (var i = 1; i < steps.length; i++) {
          (function (step) {
            var timerId = setTimeout(function () {
              emitStep(step);
            }, step.scheduled_ms);
            activeTimers.push(timerId);
          })(steps[i]);
        }
      });
    });
  }

  function cancelActiveRun() {
    activeRunId += 1;
    clearAllTimers();
    if (settleRun) {
      settleRun(null);
      settleRun = null;
    }
  }

  function restoreIdle(scope) {
    cancelActiveRun();
    runStartPerf = null;
    elElapsedBadge.textContent = "Elapsed: 0.0s";
    applyVisualState("idle", scope, 0);
    if (!isAgentMode) {
      elBtnRun.disabled = false;
      elBtnStop.disabled = true;
    }
  }

  function stopRun() {
    restoreIdle(activeScope);
    updateHarnessOutputs("Stopped");
  }

  function resetAll() {
    restoreIdle("book-a");
    recordedEvents = [];
    if (!isAgentMode) {
      var opts = getHarnessOptions();
      currentSchedule = Scenarios.buildSchedule(opts.scenario, opts);
      updateHarnessOutputs("Idle");
    }
  }

  function downloadCurrentJson() {
    if (!lastPayload) {
      return;
    }
    var text = JSON.stringify(lastPayload, null, 2) + "\n";
    var blob = new Blob([text], { type: "application/json;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "replay_" + lastPayload.scenario + "_seed" + (currentSchedule ? currentSchedule.seed : 0) + ".json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function loadExpectedOracleForTester() {
    if (isAgentMode) {
      return;
    }
    if (oracleDataCache) {
      renderOracleForSelected();
      return;
    }
    fetch("expected_oracle.json")
      .then(function (resp) {
        if (!resp.ok) {
          throw new Error("HTTP " + resp.status);
        }
        return resp.json();
      })
      .then(function (data) {
        oracleDataCache = data;
        renderOracleForSelected();
      })
      .catch(function () {
        elOraclePreview.textContent =
          "Open via local HTTP server (e.g. python3 -m http.server --bind 127.0.0.1)\n" +
          "to load expected_oracle.json in the browser, or read expected_oracle.json directly.";
      });
  }

  function renderOracleForSelected() {
    if (!oracleDataCache || isAgentMode) {
      return;
    }
    var scId = currentSchedule.scenario;
    var entry = oracleDataCache.scenarios[scId];
    var event = entry && lastPayload && lastPayload.events[entry.event_index];
    if (!event || lastPayload.scope !== "book-a" ||
        (event.t_ms >= lastPayload.deadline_ms) !== (scId === "late")) {
      elOraclePreview.textContent = "Canonical answer unavailable for this replay.";
      return;
    }
    elOraclePreview.textContent = JSON.stringify(entry, null, 2);
  }

  // Interactive app controls (so human testers or agents can also click tabs / export manually)
  elTabBookA.addEventListener("click", function () {
    renderWorkbook("book-a");
  });
  elTabBookB.addEventListener("click", function () {
    renderWorkbook("book-b");
  });
  elBtnExport.addEventListener("click", function () {
    var opts = getHarnessOptions();
    opts.startScope = activeScope;
    runScenario(opts);
  });
  elBtnCancelExport.addEventListener("click", stopRun);

  // Wire up Tester Harness UI if not in Agent Mode
  if (!isAgentMode) {
    for (var i = 0; i < Scenarios.SCENARIOS.length; i++) {
      var sc = Scenarios.SCENARIOS[i];
      var opt = document.createElement("option");
      opt.value = sc.id;
      opt.textContent = sc.label;
      elScenarioSelect.appendChild(opt);
    }

    if (params.get("scenario")) {
      elScenarioSelect.value = Scenarios.getScenario(params.get("scenario")).id;
    }
    if (params.has("seed")) elInputSeed.value = params.get("seed");
    if (params.has("delayScale")) elInputDelayScale.value = params.get("delayScale");
    if (params.has("jitterMs")) elInputJitter.value = params.get("jitterMs");
    if (params.has("transientMs")) elInputTransientMs.value = params.get("transientMs");

    if (params.get("timingMode") === "scheduled") elInputTimingMode.value = "scheduled";

    function syncScenarioDefaults(updateDeadline) {
      if (currentSchedule) restoreIdle(activeScope);
      var sc = Scenarios.getScenario(elScenarioSelect.value);
      elScenarioDesc.textContent = sc.description;
      if (updateDeadline) {
        elInputDeadlineMs.value = String(sc.defaultDeadlineMs);
      }
      var opts = getHarnessOptions();
      currentSchedule = Scenarios.buildSchedule(opts.scenario, opts);
      recordedEvents = [];
      updateHarnessOutputs("Idle");
    }

    syncScenarioDefaults(!params.has("deadlineMs"));
    if (params.has("deadlineMs")) {
      elInputDeadlineMs.value = params.get("deadlineMs");
      syncScenarioDefaults(false);
    }

    elScenarioSelect.addEventListener("change", function () {
      syncScenarioDefaults(true);
    });

    elInputTimingMode.addEventListener("change", function () {
      updateHarnessOutputs();
    });

    [elInputSeed, elInputDelayScale, elInputJitter, elInputTransientMs, elInputDeadlineMs].forEach(
      function (input) {
        input.addEventListener("change", function () {
          syncScenarioDefaults(false);
        });
      }
    );

    elBtnRun.addEventListener("click", function () {
      runScenario();
    });

    elBtnStop.addEventListener("click", stopRun);
    elBtnReset.addEventListener("click", resetAll);

    elBtnDownloadJson.addEventListener("click", downloadCurrentJson);

    elBtnCopyJson.addEventListener("click", function () {
      if (!lastPayload) return;
      var text = JSON.stringify(lastPayload, null, 2);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          elBtnCopyJson.textContent = "Copied!";
          setTimeout(function () {
            elBtnCopyJson.textContent = "Copy JSON";
          }, 1200);
        });
      }
    });

    elBtnAgentView.addEventListener("click", function () {
      var opts = getHarnessOptions();
      var q = new URLSearchParams({
        mode: "agent",
        scenario: opts.scenario,
        seed: String(opts.seed),
        delayScale: String(opts.delayScale),
        jitterMs: String(opts.jitterMs),
        transientMs: String(opts.transientMs),
        deadlineMs: String(opts.deadlineMs),
        autorun: "1"
      });
      global.location.href = "?" + q.toString();
    });

    elBtnToggleOracle.addEventListener("click", function () {
      var isHidden = elOracleBox.classList.toggle("hidden");
      elBtnToggleOracle.textContent = isHidden ? "Reveal" : "Hide";
      if (!isHidden) {
        loadExpectedOracleForTester();
      }
    });

    elBtnRunAll.addEventListener("click", async function () {
      var baseOpts = getHarnessOptions();
      elBtnRunAll.disabled = true;
      elBtnRunAll.textContent = "Running 8…";
      var results = [];
      global.__ANTICIPATION_SUITE_RESULTS__ = results;
      try {
        for (var sc of Scenarios.SCENARIOS) {
          elScenarioSelect.value = sc.id;
          elScenarioDesc.textContent = sc.description;
          elInputDeadlineMs.value = String(sc.defaultDeadlineMs);
          var result = await runScenario({
            scenario: sc.id,
            seed: baseOpts.seed,
            delayScale: baseOpts.delayScale,
            jitterMs: baseOpts.jitterMs,
            transientMs: baseOpts.transientMs,
            deadlineMs: sc.defaultDeadlineMs,
            timingMode: baseOpts.timingMode
          });
          if (!result) return;
          results.push(result);
        }
        elRunStatusBadge.textContent = "Suite: " + results.length + "/8";
      } finally {
        elBtnRunAll.disabled = false;
        elBtnRunAll.textContent = "Run All 8";
      }
    });
  }

  // Initial app paint
  applyVisualState("idle", "book-a", 0);

  // Expose clean programmatic API for automated browser verification (only in Tester Mode;
  // in Agent Mode keep the global surface minimal and oracle-free).
  if (!isAgentMode) {
    global.__ANTICIPATION_HARNESS__ = {
      runScenario: runScenario,
      stopRun: stopRun,
      resetAll: resetAll,
      getLastPayload: function () { return lastPayload; },
      getRecordedEvents: function () { return recordedEvents.slice(); },
      getScenarioIds: function () {
        return Scenarios.SCENARIOS.map(function (s) { return s.id; });
      }
    };
  }

  // Support ?autorun=1 for deterministic unattended playback (e.g. Agent View / Windows integration)
  if (params.get("autorun") === "1") {
    runScenario(getHarnessOptions());
  }
})(window);
