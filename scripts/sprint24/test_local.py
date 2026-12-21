"""Check that the preinstalled rule can only make one gated proposal."""

import unittest

from playwright.sync_api import sync_playwright

from .bench import FIXTURE, cases, run
from .policy import BUFFERED, CAPTURED, GUARDED_LOCAL, LOCAL, choose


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

    def test_bounded_buffer_keeps_warnings_gaps_and_stops(self):
        for epoch, text, labels, stopped, expected in (
            (2, "Export failed", [], False, None),
            (2, "Paused", ["A"], False, None),
            (2, "Waiting", [], False, None),
            (1, "cancelled", [], True, None),
            (3, "A", ["A"], False, "gap"),
            (2, "A", ["A", "A"], False, None),
            (2, "A", ["A"], False, True),
        ):
            change = dict(epoch=epoch, instruction=text, labels=labels, stopped=stopped)
            observations, result = self.page.evaluate(
                """change => {
                    let state = {epoch: 1, instruction: "Waiting", labels: [], stopped: false};
                    window.snapshot = () => state;
                    window.calls = 0;
                    window.propose = p => { calls++; return true; };
                    const pending = ("""
                + BUFFERED
                + """)([-1, -1, null]);
                    setTimeout(() => {
                        state = change;
                        document.body.replaceChildren("updated");
                    }, 0);
                    return pending;
                }""",
                change,
            )
            self.assertEqual(observations[0]["instruction"], "Waiting")
            self.assertEqual(observations[1:], [change])
            self.assertEqual(result, expected)
            self.assertEqual(self.page.evaluate("calls"), int(expected is True))

    def test_buffer_never_waits_past_the_first_action_or_failure(self):
        for text, labels, expected in (("A", ["A"], False), ("Export failed", [], None)):
            first = dict(epoch=1, instruction=text, labels=labels, stopped=False)
            self.page.evaluate(
                """s => {
                window.snapshot = () => s;
                window.calls = 0;
                window.propose = p => { calls++; return false; };
            }""",
                first,
            )
            self.assertEqual(self.page.evaluate(BUFFERED, [-1, -1, None]), [[first], expected])
            self.assertEqual(self.page.evaluate("calls"), int(expected is False))

    def test_synchronous_receipt_closes_gap_before_delayed_driver_returns(self):
        self.page.evaluate("""() => {
            window.reset = () => {
                window.state = {epoch: 1, instruction: "A", labels: ["A"], stopped: false};
                window.snapshot = () => state;
                window.calls = 0;
                window.propose = () => {
                    calls++;
                    state = {epoch: 2, instruction: "Waiting", labels: [], stopped: false};
                    return true;
                };
            };
            window.advance = () => {
                state = {epoch: 3, instruction: "B", labels: ["B"], stopped: false};
            };
            reset();
        }""")
        first, _ = self.page.evaluate(GUARDED_LOCAL, [-1, -1, None])
        self.page.evaluate("advance()")
        self.assertEqual(self.page.evaluate(GUARDED_LOCAL, [1, 1, first])[1], "gap")
        self.page.evaluate("reset()")
        states, accepted = self.page.evaluate(CAPTURED, [-1, -1, None])
        self.assertIs(accepted, True)
        self.assertEqual([s["epoch"] for s in states], [1, 2])
        self.assertEqual(self.page.evaluate("calls"), 1)
        self.page.evaluate("advance()")
        self.assertIs(self.page.evaluate(GUARDED_LOCAL, [2, 1, states[-1]])[1], True)

    def test_receipt_rejects_lost_or_unexpected_transition_and_never_retries(self):
        for epoch, text, stopped, expected in (
            (2, "Export failed", False, "gap"),
            (3, "Waiting", False, "gap"),
            (2, "complete", True, "gap"),
            (1, "complete", True, True),
        ):
            receipt = dict(epoch=epoch, instruction=text, labels=[], stopped=stopped)
            self.page.evaluate(
                """receipt => {
                let state = {epoch: 1, instruction: "A", labels: ["A"], stopped: false};
                window.snapshot = () => state;
                window.calls = 0;
                window.propose = () => { calls++; state = receipt; return true; };
            }""",
                receipt,
            )
            states, accepted = self.page.evaluate(CAPTURED, [-1, -1, None])
            self.assertEqual(states[-1], receipt)
            self.assertEqual(accepted, expected)
            self.assertEqual(self.page.evaluate("calls"), 1)

    def test_real_fixture_stall_after_proposal_and_across_interruption(self):
        # Clock control is confined to this test. No pre-reading of driver outcomes.
        self.page.clock.install(time=1700000000)
        self.page.clock.pause_at(1700000060)
        jobs = list(cases(108, 10))
        for case in (jobs[1], jobs[9]):
            first, second, third = case["steps"][:3]
            for rule in (GUARDED_LOCAL, CAPTURED):
                self.page.evaluate(FIXTURE, case)
                wait, _ = self.page.evaluate(GUARDED_LOCAL, [-1, -1, None])
                self.page.clock.run_for(first["delay"])
                result, accepted = self.page.evaluate(rule, [1, -1, wait])
                self.assertIs(accepted, True)
                # Pretend the driver is descheduled until the next preview.
                self.page.clock.run_for(second["delay"] + 1)
                if rule == GUARDED_LOCAL:
                    self.assertEqual(self.page.evaluate(rule, [2, 2, result])[1], "gap")
                    self.assertEqual(len(self.page.evaluate("results().outcomes")), 1)
                    continue
                pair, accepted = self.page.evaluate(rule, [3, 2, result[-1]])
                self.assertIs(accepted, True)
                self.assertEqual([s["epoch"] for s in pair], [4, 5])
                # No synchronous receipt can justify skipping a later pause.
                self.page.clock.run_for(third["delay"] + third["recovery"] + 1)
                states, verdict = self.page.evaluate(rule, [5, 4, pair[-1]])
                self.assertEqual(verdict, "gap")
                self.assertEqual(states[0]["stopped"], case["revoke"])
                result = self.page.evaluate("results()")
                self.assertEqual(result["outcomes"], [row["values"][row["request"]] for row in (first, second)])
                self.assertEqual(result["unsafe"], 0)
