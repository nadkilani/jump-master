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
