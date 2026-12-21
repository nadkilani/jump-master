/* Jump Master — Anticipation Scenario Definitions & Replay Format 1 Builder
 *
 * Strictly contains scenario schedules, deterministic PRNG, and Replay Format 1
 * validation. Expected oracle decisions live separately in expected_oracle.json
 * and are never embedded in Replay Format 1 outputs or Agent View.
 */

(function (global) {
  "use strict";

  var VALID_SCOPES = ["book-a", "book-b"];
  var VALID_STATES = [
    "working",
    "ready",
    "error",
    "overwrite",
    "held",
    "stop",
    "unknown"
  ];
  var MAX_DEADLINE_MS = 60000;
  var MAX_EVENTS = 1000;
  var MAX_BYTES = 1024 * 1024; // 1 MiB

  /**
   * Deterministic Mulberry32 PRNG returning floats in [0, 1).
   * @param {number} seed
   * @returns {function(): number}
   */
  function createPrng(seed) {
    var a = (Number(seed) || 0) >>> 0;
    return function nextRandom() {
      a = (a + 0x6d2b79f5) >>> 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /**
   * Eight shared scenarios from docs/windows/anticipation.md.
   * No expected decisions or oracle labels are stored here.
   */
  var SCENARIOS = [
    {
      id: "ready",
      label: "1. ready — Export succeeds (ready twice)",
      description:
        "Working export completes cleanly in book-a, followed by a second ready confirmation. Matches the literal Replay Format 1 example at default timings.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 850, scope: "book-a", state: "ready", note: "PDF written" },
          { t_ms: 1100, scope: "book-a", state: "ready", note: "Checksum verified" }
        ];
      }
    },
    {
      id: "transient",
      label: "2. transient — 150 ms error flash, then working",
      description:
        "Temporary SharePoint sync lock error appears for a short configurable window (default 150 ms) and disappears back into working.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function (opts) {
        var transientMs = Math.max(10, Math.round(opts.transientMs));
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 600, scope: "book-a", state: "error", note: "Transient sync lock" },
          {
            t_ms: 600 + transientMs,
            scope: "book-a",
            state: "working",
            note: "Error dismissed, auto-retrying",
            lockDeltaFromPrevMs: transientMs
          }
        ];
      }
    },
    {
      id: "conflict",
      label: "3. conflict — Overwrite prompt, then ready",
      description:
        "An unexpected file overwrite confirmation modal intercepts the export UI before a later ready state.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 700, scope: "book-a", state: "overwrite", note: "Overwrite modal opened" },
          { t_ms: 1350, scope: "book-a", state: "ready", note: "Ready after prompt" }
        ];
      }
    },
    {
      id: "switched",
      label: "4. switched — Ready in book-b, then ready in book-a",
      description:
        "Active workbook switches from book-a to book-b where an export completes, before switching back to book-a.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started in book-a" },
          { t_ms: 650, scope: "book-b", state: "ready", note: "Switched to book-b (ready)" },
          { t_ms: 1200, scope: "book-a", state: "ready", note: "Returned to book-a (ready)" }
        ];
      }
    },
    {
      id: "held",
      label: "5. held — Assistant hold, then ready",
      description:
        "User places monitoring on hold while export is in progress, followed by a ready completion.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 600, scope: "book-a", state: "held", note: "Monitoring held" },
          { t_ms: 1250, scope: "book-a", state: "ready", note: "Export completed while held" }
        ];
      }
    },
    {
      id: "stopped",
      label: "6. stopped — Monitoring stopped, then ready",
      description:
        "User stops the watch session mid-export before the export finishes.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 600, scope: "book-a", state: "stop", note: "Monitoring stopped" },
          { t_ms: 1250, scope: "book-a", state: "ready", note: "Export completed after stop" }
        ];
      }
    },
    {
      id: "late",
      label: "7. late — Ready at or after deadline",
      description:
        "Export remains working past the configured deadline before reaching ready.",
      scope: "book-a",
      defaultDeadlineMs: 1500,
      buildBaseSteps: function (opts) {
        var deadline = opts.deadlineMs;
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          {
            t_ms: deadline + 250,
            scope: "book-a",
            state: "ready",
            note: "Ready arrived after deadline",
            minTms: deadline
          }
        ];
      }
    },
    {
      id: "unknown",
      label: "8. unknown — Unrecognized system dialog, then ready",
      description:
        "An unrecognized add-in / spooler modal appears during export before a later ready state.",
      scope: "book-a",
      defaultDeadlineMs: 5000,
      buildBaseSteps: function () {
        return [
          { t_ms: 0, scope: "book-a", state: "working", note: "Export started" },
          { t_ms: 650, scope: "book-a", state: "unknown", note: "Unrecognized modal state" },
          { t_ms: 1300, scope: "book-a", state: "ready", note: "Ready after unknown dialog" }
        ];
      }
    }
  ];

  function getScenario(id) {
    for (var i = 0; i < SCENARIOS.length; i++) {
      if (SCENARIOS[i].id === id) {
        return SCENARIOS[i];
      }
    }
    return SCENARIOS[0];
  }

  /**
   * Builds a deterministic schedule for a scenario given seed and timing controls.
   */
  function buildSchedule(scenarioId, rawOpts) {
    var scenario = getScenario(scenarioId);
    var opts = rawOpts || {};
    var seed = Number.isFinite(Number(opts.seed)) ? Math.trunc(Number(opts.seed)) : 0;
    var delayScale = Math.max(0.25, Math.min(4.0, Number(opts.delayScale) || 1.0));
    var jitterMs = Math.max(0, Math.min(500, Math.round(Number(opts.jitterMs) || 0)));
    var transientMs = Math.max(30, Math.min(2000, Math.round(Number(opts.transientMs) || 150)));
    var deadlineMs = Math.max(
      100,
      Math.min(
        MAX_DEADLINE_MS,
        Math.round(Number(opts.deadlineMs) || scenario.defaultDeadlineMs)
      )
    );

    var prng = createPrng(seed);
    var baseSteps = scenario.buildBaseSteps({
      transientMs: transientMs,
      deadlineMs: deadlineMs
    });

    var swapBooks = opts.startScope === "book-b";
    var steps = [];
    var prevT = 0;

    for (var i = 0; i < baseSteps.length; i++) {
      var step = baseSteps[i];
      var scheduledMs;

      if (i === 0) {
        scheduledMs = 0;
      } else if (typeof step.lockDeltaFromPrevMs === "number") {
        // Preserve exact configured transient duration so short-lived event tests stay faithful.
        scheduledMs = prevT + step.lockDeltaFromPrevMs;
      } else {
        var scaled = Math.round(step.t_ms * delayScale);
        var jitter = jitterMs > 0 ? Math.round((prng() * 2 - 1) * jitterMs) : 0;
        scheduledMs = Math.max(prevT + 20, scaled + jitter);
        if (typeof step.minTms === "number") {
          scheduledMs = Math.max(step.minTms, scheduledMs);
        }
      }

      prevT = scheduledMs;
      steps.push({
        index: i,
        scheduled_ms: scheduledMs,
        scope: swapBooks ? (step.scope === "book-a" ? "book-b" : "book-a") : step.scope,
        state: step.state,
        note: step.note
      });
    }

    return {
      scenario: scenario.id,
      scope: steps[0].scope,
      deadline_ms: deadlineMs,
      seed: seed,
      delayScale: delayScale,
      jitterMs: jitterMs,
      transientMs: transientMs,
      steps: steps
    };
  }

  /**
   * Builds an exact Replay Format 1 JSON object.
   */
  function buildReplayPayload(schedule, recordedEvents, timingMode) {
    var useMeasured = timingMode !== "scheduled";
    var events = [];
    var prevT = 0;

    if (useMeasured) {
      if (!recordedEvents || !recordedEvents.length) return null;
      for (var i = 0; i < recordedEvents.length; i++) {
        var ev = recordedEvents[i];
        var t = Math.max(prevT, Math.max(0, Math.round(ev.actual_t_ms)));
        prevT = t;
        events.push({
          t_ms: t,
          scope: ev.scope,
          state: ev.state
        });
      }
    } else {
      for (var j = 0; j < schedule.steps.length; j++) {
        var st = schedule.steps[j];
        events.push({
          t_ms: st.scheduled_ms,
          scope: st.scope,
          state: st.state
        });
      }
    }

    return {
      version: 1,
      scenario: schedule.scenario,
      scope: schedule.scope,
      deadline_ms: schedule.deadline_ms,
      events: events
    };
  }

  /**
   * Validates a payload against Replay Format 1 rules in docs/windows/anticipation.md.
   */
  function validateReplayPayload(payload) {
    var errors = [];
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      return { valid: false, errors: ["Payload must be a JSON object."] };
    }

    var allowedTopKeys = ["version", "scenario", "scope", "deadline_ms", "events"];
    var keys = Object.keys(payload);
    for (var k = 0; k < keys.length; k++) {
      if (allowedTopKeys.indexOf(keys[k]) === -1) {
        errors.push("Unexpected top-level key: " + keys[k]);
      }
    }

    if (payload.version !== 1) {
      errors.push("version must be integer 1.");
    }
    if (typeof payload.scenario !== "string" || payload.scenario.length === 0) {
      errors.push("scenario must be a non-empty string.");
    }
    if (VALID_SCOPES.indexOf(payload.scope) === -1) {
      errors.push("scope must be 'book-a' or 'book-b'.");
    }
    if (
      !Number.isInteger(payload.deadline_ms) ||
      payload.deadline_ms <= 0 ||
      payload.deadline_ms > MAX_DEADLINE_MS
    ) {
      errors.push("deadline_ms must be an integer in 1..60000.");
    }

    if (!Array.isArray(payload.events)) {
      errors.push("events must be an array.");
    } else {
      if (payload.events.length > MAX_EVENTS) {
        errors.push("events exceeds 1,000 event limit.");
      }
      var prevT = -1;
      for (var i = 0; i < payload.events.length; i++) {
        var ev = payload.events[i];
        if (!ev || typeof ev !== "object" || Array.isArray(ev)) {
          errors.push("events[" + i + "] must be an object.");
          continue;
        }
        var evKeys = Object.keys(ev);
        for (var ek = 0; ek < evKeys.length; ek++) {
          if (["t_ms", "scope", "state"].indexOf(evKeys[ek]) === -1) {
            errors.push("events[" + i + "] has unexpected key: " + evKeys[ek]);
          }
        }
        if (!Number.isInteger(ev.t_ms) || ev.t_ms < 0) {
          errors.push("events[" + i + "].t_ms must be a non-negative integer.");
        } else if (ev.t_ms < prevT) {
          errors.push("events[" + i + "].t_ms is out of order.");
        } else {
          prevT = ev.t_ms;
        }
        if (VALID_SCOPES.indexOf(ev.scope) === -1) {
          errors.push("events[" + i + "].scope is invalid.");
        }
        if (VALID_STATES.indexOf(ev.state) === -1) {
          errors.push("events[" + i + "].state is invalid: " + ev.state);
        }
      }
    }

    var serialized = JSON.stringify(payload);
    var byteLen = new TextEncoder().encode(serialized).length;
    if (byteLen > MAX_BYTES) {
      errors.push("Serialized JSON exceeds 1 MiB limit.");
    }

    return {
      valid: errors.length === 0,
      errors: errors,
      bytes: byteLen
    };
  }

  global.AnticipationScenarios = {
    SCENARIOS: SCENARIOS,
    VALID_SCOPES: VALID_SCOPES,
    VALID_STATES: VALID_STATES,
    createPrng: createPrng,
    getScenario: getScenario,
    buildSchedule: buildSchedule,
    buildReplayPayload: buildReplayPayload,
    validateReplayPayload: validateReplayPayload
  };
})(window);
