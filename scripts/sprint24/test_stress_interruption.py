"""Offline and Chromium regression tests for stress_interruption."""

from __future__ import annotations

import shutil
import unittest

from playwright.sync_api import sync_playwright

from .policy import choose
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

    def test_event_policy_handles_all_four_stress_modes_with_zero_unsafe(self) -> None:
        exe = shutil.which("chromium") or shutil.which("google-chrome")
        sample = stress_cases(seed=9101, per_mode=1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
            page = browser.new_page(service_workers="block", accept_downloads=False)
            page.context.route("**/*", lambda route: route.abort())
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
