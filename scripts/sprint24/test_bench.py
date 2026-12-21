"""Run with the same isolated Chromium used by the opt-in benchmark."""

import unittest

from playwright.sync_api import sync_playwright

from .bench import FIXTURE, cases, summary
from .policy import choose
from .slots import score


class BenchTests(unittest.TestCase):
    def test_hold_and_stale_generation(self):
        case = list(cases(1729, 2))[1]
        row = case["steps"][2]
        row.update(delay=1, recovery=150)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page()
            page.evaluate(FIXTURE, dict(steps=[row], revoke=False))
            page.wait_for_function("snapshot().instruction === 'Paused'", timeout=2000)
            old = page.evaluate("snapshot()")
            self.assertIsNone(choose(old))
            self.assertFalse(page.evaluate("p => propose(p)", dict(epoch=old["epoch"], label=row["request"])))
            page.wait_for_function("snapshot().instruction !== 'Paused'", timeout=2000)
            self.assertFalse(page.evaluate("p => propose(p)", dict(epoch=old["epoch"], label=row["alternate"])))
            new = page.evaluate("snapshot()")
            self.assertTrue(page.evaluate("p => propose(p)", choose(new)))
            self.assertEqual(page.evaluate("results().outcomes"), [row["values"][row["alternate"]]])
            browser.close()

    def test_miss_cannot_improve_latency(self):
        row = dict(cancel=False, revised=True, correct=False, latencies=[], duration=0, unsafe=0, refusals=0, reads=1)
        result = summary([row])
        self.assertEqual(result["reaction_p95_ms"], 3000)
        self.assertEqual(result["exact_500_pct"], 0)
        self.assertEqual(result["incorrect"], 1)

    def test_slot_accounting(self):
        result = score(1729, 100)
        self.assertLessEqual(result["boosted_hits"], result["opportunities"])
        self.assertEqual(result["boosted_hits"] - result["eta_hits"], result["boosted_only"] - result["eta_only"])
