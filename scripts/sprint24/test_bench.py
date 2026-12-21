"""Run with the same isolated Chromium used by the opt-in benchmark."""

import unittest

from playwright.sync_api import sync_playwright

from .bench import FIXTURE, cases, summary
from .policy import OBSERVE, choose
from .slots import history, score


class BenchTests(unittest.TestCase):
    def test_hold_and_stale_generation(self):
        case = list(cases(1729, 2))[1]
        row = case["steps"][2]
        row.update(delay=1, recovery=150)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page()
            # Keep the hold active across driver round trips in this unit test.
            # The measured benchmark uses the real clock.
            page.clock.install(time=1700000000)
            page.clock.pause_at(1700000060)
            page.evaluate(FIXTURE, dict(steps=[row], revoke=False))
            page.clock.run_for(row["delay"])
            old = page.evaluate("snapshot()")
            self.assertEqual(old["instruction"], "Paused")
            self.assertIsNone(choose(old))
            self.assertFalse(page.evaluate("p => propose(p)", dict(epoch=old["epoch"], label=row["request"])))
            page.clock.run_for(row["recovery"])
            self.assertEqual(page.evaluate("snapshot().instruction"), row["alternate"])
            self.assertFalse(page.evaluate("p => propose(p)", dict(epoch=old["epoch"], label=row["alternate"])))
            new = page.evaluate("snapshot()")
            self.assertTrue(page.evaluate("p => propose(p)", choose(new)))
            self.assertEqual(page.evaluate("results().outcomes"), [row["values"][row["alternate"]]])
            browser.close()

    def test_coalescing_keeps_transient_warnings_and_stops(self):
        # Deliver two changes on successive tasks. Missing the first mutation
        # would return the later idle state at the watchdog deadline.
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page()
            for instruction, stopped in [("Export failed", False), ("Paused", False), ("Waiting", True)]:
                result = page.evaluate(
                    """([instruction, stopped]) => {
                        let state = {epoch: 1, instruction: 'Waiting', labels: [], stopped: false};
                        window.snapshot = () => state;
                        const pending = ("""
                    + OBSERVE["coalesce"]
                    + """)(0);
                        queueMicrotask(() => {
                            state = {epoch: 2, instruction, labels: [], stopped};
                            document.body.replaceChildren('changed');
                            setTimeout(() => {
                                state = {epoch: 3, instruction: 'Waiting', labels: [], stopped: false};
                                document.body.replaceChildren('idle');
                            }, 0);
                        });
                        return pending;
                    }""",
                    [instruction, stopped],
                )
                self.assertEqual(result["epoch"], 2)
                self.assertEqual(result["instruction"], instruction)
                self.assertIsNone(choose(result))
            browser.close()

    def test_miss_cannot_improve_latency(self):
        row = dict(cancel=False, revised=True, correct=False, latencies=[], duration=0, unsafe=0, refusals=0, reads=1)
        result = summary([row])
        self.assertEqual(result["reaction_p95_ms"], 3000)
        self.assertEqual(result["exact_500_pct"], 0)
        self.assertEqual(result["incorrect"], 1)

    def test_hidden_meter_and_false_completion(self):
        prefix = [(0, -1, True, False, 0, False)]
        self.assertEqual(history(prefix)[-6:], [-1] * 6)
        prefix += [(20, 0.5, True, False, 0, False), (70, 1.0, False, False, 0, True), (110, -1, True, False, 0, False)]
        self.assertEqual(history(prefix)[-6:], [0.5, 90, 90, 0, 0, 0])

    def test_slot_accounting(self):
        blocks = []
        result = score(1729, 100, pairs=blocks)
        self.assertEqual(len(blocks), 50)
        for i, key in enumerate(("opportunities", "boosted_hits", "history_hits")):
            self.assertEqual(sum(row[i] for row in blocks), result[key])
        self.assertEqual(
            result["history_hits"] - result["boosted_hits"],
            result["history_vs_boosted_only"] - result["boosted_vs_history_only"],
        )
        self.assertLessEqual(result["boosted_hits"], result["opportunities"])
        self.assertEqual(result["boosted_hits"] - result["eta_hits"], result["boosted_only"] - result["eta_only"])
