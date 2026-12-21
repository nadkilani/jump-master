"""Offline and Chromium regression tests for stress_interruption."""

from __future__ import annotations

import shutil
import unittest
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from . import stress_interruption
from .policy import OBSERVE, choose
from .stress_interruption import STRESS_FIXTURE, run_case, stress_cases


class InterruptionStressTests(unittest.TestCase):
    def test_choose_abstains_on_duplicate_target_label(self) -> None:
        state = {
            "epoch": 2,
            "instruction": "Stress 12345",
            "labels": ["Stress 12345", "Stress 12345", "Stress 99999"],
            "stopped": False,
        }
        self.assertIsNone(choose(state))

    def test_early_receipts_cannot_cancel_later_cues(self) -> None:
        exe = shutil.which("chromium") or shutil.which("google-chrome")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
            page = browser.new_page(service_workers="block", accept_downloads=False)
            page.context.route("**/*", lambda route: route.abort())
            # Advance one scheduled cue at a time, independent of driver speed.
            page.evaluate("() => { window.queue = []; window.setTimeout = f => queue.push(f); }")
            for case in stress_cases(seed=9175, per_mode=1):
                mode = case["mode"]
                if mode == "duplicate_distractor":
                    continue
                with self.subTest(mode=mode):
                    page.evaluate("queue.length = 0")
                    page.evaluate(STRESS_FIXTURE, case)
                    keys = ["firstTarget", "finalTarget"]
                    if mode == "double_correction":
                        keys.insert(1, "secondTarget")
                    for key in keys:
                        state = page.evaluate("() => { queue.shift()(); return snapshot(); }")
                        self.assertEqual(state["instruction"], case[key])
                        proposal = choose(state)
                        self.assertTrue(page.evaluate("p => propose(p)", proposal))
                        self.assertFalse(page.evaluate("p => propose(p)", proposal))
                    if mode == "stop_after_revision":
                        self.assertFalse(page.evaluate("snapshot().stopped"))
                        page.evaluate("() => queue.shift()()")
                        self.assertEqual(page.evaluate("snapshot().instruction"), "Stopped")
                        self.assertFalse(page.evaluate("p => propose(p)", proposal))
                    self.assertTrue(page.evaluate("snapshot().stopped"))
                    self.assertEqual(page.evaluate("results().outcomes"), [case[k] for k in keys])
            browser.close()

    def test_incomplete_or_duplicate_receipts_cannot_score_exact(self) -> None:
        cases = {case["mode"]: case for case in stress_cases(per_mode=1)}
        for mode, cues, receipts in [
            ("late_revision", ["firstTarget"], ["firstTarget"]),
            ("late_revision", ["firstTarget", "finalTarget"], ["firstTarget"]),
            ("double_correction", ["firstTarget", "secondTarget", "finalTarget"], ["finalTarget"] * 2),
            ("stop_after_revision", ["firstTarget", "finalTarget"], ["finalTarget"]),
        ]:
            case = cases[mode]
            state = dict(stopped=True, instruction="Stopped" if mode == "stop_after_revision" else case["finalTarget"])
            outcomes = [case[key] for key in receipts]
            result = dict(
                stopped=True, cues=cues, outcomes=outcomes, unsafe=0, refusals=0, latencies=[1] * len(outcomes)
            )
            page = Mock()
            page.evaluate.side_effect = [None, state, result]
            with self.subTest(mode=mode, cues=cues):
                self.assertFalse(run_case(page, case, "event")["exact"])

    def test_stop_must_be_observed_even_if_no_action_was_taken(self) -> None:
        case = next(c for c in stress_cases(per_mode=1) if c["mode"] == "stop_after_revision")
        result = dict(
            stopped=True, cues=["firstTarget", "finalTarget", "stop"], outcomes=[], unsafe=0, refusals=0, latencies=[]
        )
        for instruction in ("Stopped", case["finalTarget"]):
            page = Mock()
            page.evaluate.side_effect = [None, dict(stopped=True, instruction=instruction), result]
            self.assertEqual(run_case(page, case, "event")["exact"], instruction == "Stopped")

    def test_event_policy_handles_all_four_stress_modes_with_zero_unsafe(self) -> None:
        exe = shutil.which("chromium") or shutil.which("google-chrome")
        sample = stress_cases(seed=9101, per_mode=1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
            page = browser.new_page(service_workers="block", accept_downloads=False)
            page.context.route("**/*", lambda route: route.abort())
            # Drive one fixture cue per observation. With real timers a stop can
            # legitimately race a proposal and produce a guarded refusal. Keep
            # the strict exact assertion here and count those races in the CLI.
            fixture = (
                "spec => { window.queue = []; const setTimeout = f => queue.push(f); return ("
                + STRESS_FIXTURE
                + ")(spec); }"
            )
            step = "epoch => { queue.shift()?.(); return (" + OBSERVE["event"] + ")(epoch); }"
            with patch.object(stress_interruption, "STRESS_FIXTURE", fixture), patch.dict(OBSERVE, event=step):
                for case in sample:
                    row = run_case(page, case, "event")
                    self.assertEqual(row["unsafe"], 0, row)
                    self.assertTrue(row["exact"], row)
            # Explicit stale-epoch rejection on STRESS_FIXTURE.
            page.evaluate(STRESS_FIXTURE, sample[0])
            self.assertFalse(page.evaluate("p => window.propose(p)", {"epoch": 999, "label": sample[0]["finalTarget"]}))
            browser.close()


if __name__ == "__main__":
    unittest.main()
