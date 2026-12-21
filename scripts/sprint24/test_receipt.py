"""Exercise post-proposal observations on an isolated synthetic page."""

import unittest

from playwright.sync_api import Error, sync_playwright

from .bench import RECEIPT, cases, run
from .policy import choose


class ReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)

    def test_ordinary_corrected_and_cancelled_jobs_on_one_page(self):
        jobs = list(cases(1729, 10))
        for index, count in [(0, 5), (1, 5), (9, 2)]:
            result = run(self.page, jobs[index], "receipt")
            self.assertTrue(result["correct"])
            self.assertEqual(len(result["outcomes"]), count)
            self.assertEqual((result["unsafe"], result["refusals"]), (0, 0))
            # At least one choice and one post-dispatch snapshot per acceptance.
            self.assertGreaterEqual(result["reads"], 2 * count)

    def test_preserve_immediate_failure_pause_and_terminal_state(self):
        for text, labels, stopped in [("Export failed", [], False), ("Paused", ["A"], False), ("cancelled", [], True)]:
            expected = dict(epoch=1 if stopped else 2, instruction=text, labels=labels, stopped=stopped)
            self.page.evaluate(
                """next => {
                    let state;
                    window.propose = () => {
                        state = next;
                        queueMicrotask(() => { state = null; });
                        return true;
                    };
                    window.snapshot = () => state;
                }""",
                expected,
            )
            state = self.page.evaluate(RECEIPT, {"epoch": 1, "label": "A"})
            self.assertEqual(state, expected)
            self.assertIsNone(choose(state))

    def test_refusal_never_supplies_a_receipt_and_stale_acceptance_fails(self):
        self.page.evaluate("""() => {
            window.propose = p => p.epoch === 2;
            window.snapshot = () => ({epoch: 2, instruction: "A", labels: ["A"], stopped: false});
        }""")
        self.assertIsNone(self.page.evaluate(RECEIPT, {"epoch": 1, "label": "A"}))
        with self.assertRaisesRegex(Error, "unexpected receipt epoch"):
            self.page.evaluate(RECEIPT, {"epoch": 2, "label": "A"})
