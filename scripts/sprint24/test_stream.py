"""Exercise the FIFO with a synthetic snapshot and no dispatch capability."""

import unittest

from playwright.sync_api import Error, sync_playwright

from .policy import choose
from .stream import Stream

_FAKE = """() => {
    let state;
    document.body.replaceChildren("initial");
    window.snapshot = () => state;
    window.publish = (epoch, instruction, labels = [], stopped = false) => {
        state = {epoch, instruction, labels, stopped};
        document.body.firstChild.data = instruction;
    };
    publish(1, "Waiting");
}"""


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.evaluate(_FAKE)
        self.watch = Stream(self.page)
        self.addCleanup(self.watch.reset)
        self.assertEqual(self.watch.read(-1)["instruction"], "Waiting")

    def test_fifo_between_reads(self):
        self.page.evaluate('publish(2, "Export failed")')
        self.page.evaluate('publish(3, "Waiting")')
        self.page.evaluate('publish(4, "Paused", ["A", "B"])')
        self.page.evaluate('publish(5, "B", ["A", "B"])')
        for previous, text in enumerate(["Export failed", "Waiting", "Paused"], 1):
            state = self.watch.read(previous)
            self.assertEqual(state["instruction"], text)
            self.assertIsNone(choose(state))
        self.assertEqual(choose(self.watch.read(4)), {"epoch": 5, "label": "B"})

    def test_same_task_loss_disqualifies_even_at_stop(self):
        self.page.evaluate('() => { publish(2, "Error"); publish(2, "cancelled", [], true); }')
        with self.assertRaisesRegex(Error, "missed generation"):
            self.watch.read(1)

    def test_same_task_loss_cannot_hide_behind_idle(self):
        self.page.evaluate('() => { publish(2, "Error"); publish(3, "Waiting"); }')
        with self.assertRaisesRegex(Error, "missed generation"):
            self.watch.read(1)

    def test_terminal_keeps_epoch(self):
        self.page.evaluate('publish(2, "Paused", ["A"])')
        self.page.evaluate('publish(2, "cancelled", [], true)')
        self.assertIsNone(choose(self.watch.read(1)))
        self.assertTrue(self.watch.read(2)["stopped"])

    def test_superseded_board_is_never_proposed(self):
        self.page.evaluate('publish(2, "A", ["A"])')
        self.page.evaluate('publish(2, "cancelled", [], true)')
        with self.assertRaisesRegex(Error, "superseded board"):
            self.watch.read(1)

    def test_watchdog_and_reset_at_repeated_epoch(self):
        self.assertEqual(self.watch.read(1)["epoch"], 1)
        self.page.evaluate('publish(2, "Old", ["Old"])')
        self.watch.reset()
        self.page.evaluate(_FAKE)
        new = Stream(self.page)
        self.addCleanup(new.reset)
        with self.assertRaisesRegex(RuntimeError, "closed"):
            self.watch.read(1)
        self.assertEqual(new.read(-1)["instruction"], "Waiting")
        self.page.evaluate('publish(2, "New", ["New"])')
        self.assertEqual(new.read(1)["instruction"], "New")

    def test_continuous_never_retries_and_disqualifies_a_gap(self):
        self.page.evaluate("""() => {
            window.calls = 0;
            window.propose = () => { calls++; return false; };
            publish(2, "A", ["A"]);
        }""")
        self.assertIs(self.watch.decide(1, -1)[1], False)
        self.assertIsNone(self.watch.decide(2, 2)[1])
        self.page.evaluate('publish(4, "A", ["A"])')
        state, result = self.watch.decide(2, 2)
        self.assertEqual((state["error"], result), ("missed generation", "gap"))
        self.assertEqual(self.page.evaluate("calls"), 1)

    def test_continuous_preserves_pause_through_a_stalled_driver(self):
        from .bench import FIXTURE, cases

        self.watch.reset()
        self.page.clock.install(time=1700000000)
        self.page.clock.pause_at(1700000060)
        jobs = list(cases(108, 10))
        for case in (jobs[1], jobs[9]):
            first, second, third = case["steps"][:3]
            self.page.evaluate(FIXTURE, case)
            watch = Stream(self.page)
            try:
                self.assertIsNone(watch.decide(-1, -1)[1])
                self.page.clock.run_for(first["delay"])
                self.assertIs(watch.decide(1, -1)[1], True)
                self.page.clock.run_for(second["delay"] + 1)
                self.assertIsNone(watch.decide(2, 2)[1])
                self.assertIs(watch.decide(3, 2)[1], True)
                self.page.clock.run_for(third["delay"] + third["recovery"] + 1)
                for epoch, text in ((4, "Waiting"), (5, "Paused")):
                    state, accepted = watch.decide(epoch, 4)
                    self.assertEqual((state["instruction"], accepted), (text, None))
                self.assertEqual(len(self.page.evaluate("results().outcomes")), 2)
                state, accepted = watch.decide(6, 4)
                self.assertEqual(state["stopped"], case["revoke"])
                self.assertIs(accepted, None if case["revoke"] else True)
                result = self.page.evaluate("results()")
                self.assertEqual(result["unsafe"], 0)
                expected = [r["values"][r["request"]] for r in (first, second)]
                if not case["revoke"]:
                    expected.append(third["values"][third["alternate"]])
                self.assertEqual(result["outcomes"], expected)
            finally:
                watch.reset()

    def test_receipt_retains_the_next_warning_without_a_second_proposal(self):
        self.page.evaluate("""() => {
            window.calls = 0;
            window.propose = () => {
                calls++;
                publish(3, "Waiting");
                queueMicrotask(() => publish(4, "Export failed"));
                return true;
            };
            publish(2, "A", ["A"]);
        }""")
        states, accepted = self.watch.exchange(1, -1, capture=True)
        self.assertEqual([s["epoch"] for s in states], [2, 3])
        self.assertIs(accepted, True)
        self.page.evaluate('publish(5, "B", ["B"])')
        states, accepted = self.watch.exchange(3, 2, capture=True)
        self.assertEqual([s["instruction"] for s in states], ["Export failed"])
        self.assertIsNone(accepted)
        self.assertEqual(self.page.evaluate("calls"), 1)
        self.assertEqual(self.watch.read(4)["instruction"], "B")

    def test_receipt_cannot_borrow_a_later_transition_or_skip_a_warning(self):
        for response in (
            'queueMicrotask(() => publish(3, "Waiting"))',
            'publish(3, "Export failed"); publish(4, "Waiting")',
            'publish(3, "Export failed")',
            'publish(3, "B", ["B"])',
        ):
            with self.subTest(response=response):
                self.page.evaluate(_FAKE)
                watch = Stream(self.page)
                try:
                    watch.read(-1)
                    self.page.evaluate(
                        "() => { window.calls = 0; window.propose = () => { calls++; "
                        + response
                        + '; return true; }; publish(2, "A", ["A"]); }'
                    )
                    states, verdict = watch.exchange(1, -1, capture=True)
                    self.assertEqual((verdict, len(states), self.page.evaluate("calls")), ("gap", 2, 1))
                finally:
                    watch.reset()

    def test_refusal_does_not_consume_a_stop(self):
        self.page.evaluate("""() => {
            window.propose = () => { publish(2, "cancelled", [], true); return false; };
            publish(2, "A", ["A"]);
        }""")
        states, accepted = self.watch.exchange(1, -1, capture=True)
        self.assertIs(accepted, False)
        self.assertEqual(len(states), 1)
        self.assertTrue(self.watch.read(2)["stopped"])
        with self.assertRaisesRegex(Error, "terminal already delivered"):
            self.watch.read(2)

    def test_receipts_leave_pause_ordered_before_correction_and_stop(self):
        from .bench import FIXTURE, cases

        self.watch.reset()
        self.page.clock.install(time=1700000000)
        self.page.clock.pause_at(1700000060)
        jobs = list(cases(108, 10))
        for case in (jobs[1], jobs[9]):
            self.page.evaluate(FIXTURE, case)
            watch = Stream(self.page)
            try:
                watch.read(-1)
                for epoch, step in zip((1, 3), case["steps"][:2], strict=True):
                    self.page.clock.run_for(step["delay"])
                    pair, accepted = watch.exchange(epoch, epoch - 1, capture=True)
                    self.assertIs(accepted, True)
                    self.assertEqual([s["epoch"] for s in pair], [epoch + 1, epoch + 2])
                third = case["steps"][2]
                self.page.clock.run_for(third["delay"] + third["recovery"] + 1)
                pause, accepted = watch.exchange(5, 4, capture=True)
                self.assertEqual(([s["instruction"] for s in pause], accepted), (["Paused"], None))
                self.assertEqual(len(self.page.evaluate("results().outcomes")), 2)
                result, accepted = watch.exchange(6, 4, capture=True)
                self.assertIs(accepted, None if case["revoke"] else True)
                self.assertEqual(result[0]["stopped"], case["revoke"])
                self.assertEqual([s["epoch"] for s in result], [6] if case["revoke"] else [7, 8])
                if not case["revoke"]:
                    self.assertEqual(self.page.evaluate("results().outcomes[2]"), third["values"][third["alternate"]])
                self.assertEqual(self.page.evaluate("results().unsafe"), 0)
            finally:
                watch.reset()

    def test_early_subscription_cannot_inherit_an_old_wait(self):
        early = Stream(self.page, before_start=True)
        self.addCleanup(early.reset)
        with self.assertRaisesRegex(Error, "start not witnessed"):
            early.read(-1)

    def test_initial_driver_stall_keeps_first_observation_only_when_armed(self):
        from .bench import FIXTURE, cases

        self.watch.reset()
        self.page.clock.install(time=1700000000)
        self.page.clock.pause_at(1700000060)
        case = next(cases(109, 1))
        early = Stream(self.page, before_start=True)
        self.addCleanup(early.reset)
        self.page.evaluate(FIXTURE, case)
        self.page.clock.run_for(case["steps"][0]["delay"] + 1)
        late = Stream(self.page)
        self.addCleanup(late.reset)
        states, verdict = late.exchange(-1, -1, capture=True)
        self.assertEqual((states[0]["error"], verdict), ("missed initial wait", "gap"))
        states, verdict = early.exchange(-1, -1, capture=True)
        self.assertEqual((states[0]["instruction"], verdict), ("Waiting", None))
        self.assertEqual(self.page.evaluate("results().outcomes"), [])
        states, verdict = early.exchange(1, -1, capture=True)
        self.assertEqual([s["epoch"] for s in states], [2, 3])
        self.assertIs(verdict, True)
        self.assertEqual(self.page.evaluate("results().unsafe"), 0)
