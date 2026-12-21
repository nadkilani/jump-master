"""Check that the preinstalled rule can only make one gated proposal."""

import unittest

from playwright.sync_api import sync_playwright

from .bench import cases, run
from .policy import GUARDED_LOCAL, LOCAL, choose


class LocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)

    def test_rule_parity_and_terminal_barrier(self):
        for stopped in (True, False):
            for labels in ([], ["A"], ["B"], ["A", "A"], ["B", "A"]):
                state = dict(epoch=3, labels=labels, instruction="A", stopped=stopped)
                self.page.evaluate(
                    """s => {
                    window.snapshot = () => s;
                    window.seen = [];
                    window.propose = p => { seen.push(p); return true; };
                }""",
                    state,
                )
                observed, accepted = self.page.evaluate(LOCAL, [-1, -1])
                proposal = None if stopped else choose(state)
                self.assertEqual(observed, state)
                self.assertEqual(accepted, True if proposal else None)
                self.assertEqual(self.page.evaluate("seen"), [proposal] if proposal else [])

    def test_expired_generation_reaches_gate_once_then_requires_new_observation(self):
        self.page.evaluate("""() => {
            window.snapshot = () => ({epoch: 4, instruction: 'A', labels: ['A'], stopped: false});
            window.attempts = 0;
            window.propose = p => { attempts++; return p.epoch === 5; };
        }""")
        state, refused = self.page.evaluate(LOCAL, [-1, -1])
        self.assertIs(refused, False)
        _, repeated = self.page.evaluate(LOCAL, [-1, state["epoch"]])
        self.assertIsNone(repeated)
        self.assertEqual(self.page.evaluate("attempts"), 1)

    def test_ordered_receipts_after_corrections_and_cancellation(self):
        jobs = list(cases(1729, 10))
        for index, count in [(0, 5), (1, 5), (9, 2)]:
            result = run(self.page, jobs[index], "local")
            self.assertTrue(result["correct"])
            self.assertEqual(len(result["outcomes"]), count)
            self.assertEqual((result["unsafe"], result["refusals"]), (0, 0))

    def test_missed_failure_blocks_an_otherwise_current_proposal(self):
        self.page.evaluate("""() => {
            window.state = {epoch: 1, instruction: 'Waiting', labels: [], stopped: false};
            window.snapshot = () => state;
            window.calls = 0;
            window.propose = p => { calls++; return true; };
        }""")
        previous, _ = self.page.evaluate(GUARDED_LOCAL, [-1, -1, None])
        self.page.evaluate("""() => {
            state = {epoch: 2, instruction: 'Export failed', labels: [], stopped: false};
            state = {epoch: 3, instruction: 'A', labels: ['A'], stopped: false};
        }""")
        # The unguarded policy is a negative control on an inert proposal sink.
        self.assertIs(self.page.evaluate(LOCAL, [1, -1])[1], True)
        self.assertEqual(self.page.evaluate(GUARDED_LOCAL, [1, -1, previous])[1], "gap")
        self.assertEqual(self.page.evaluate(GUARDED_LOCAL, [-1, -1, None])[1], "gap")
        self.page.evaluate("state.epoch = 1")
        self.assertEqual(self.page.evaluate(GUARDED_LOCAL, [1, -1, previous])[1], "gap")
        self.assertEqual(self.page.evaluate("calls"), 1)

    def test_repeated_read_and_terminal_do_not_reopen_choice(self):
        self.page.evaluate("""() => {
            window.state = {epoch: 1, instruction: 'A', labels: ['A'], stopped: false};
            window.snapshot = () => state;
            window.calls = 0;
            window.propose = p => { calls++; return true; };
        }""")
        first, accepted = self.page.evaluate(GUARDED_LOCAL, [-1, -1, None])
        self.assertIs(accepted, True)
        self.assertIsNone(self.page.evaluate(GUARDED_LOCAL, [1, 1, first])[1])
        self.page.evaluate("state.stopped = true")
        self.assertIsNone(self.page.evaluate(GUARDED_LOCAL, [1, 1, first])[1])
        self.assertEqual(self.page.evaluate("calls"), 1)
