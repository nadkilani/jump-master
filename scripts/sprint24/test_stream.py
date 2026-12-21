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
