"""Small offline checks of the adapter, independent of browser speed."""
import copy
import unittest

from replay import Live, bench
from score import validate


class EvidenceTest(unittest.TestCase):
    def test_wrong_receipt_and_extra_action(self):
        case = list(bench.cases(1732, 10))[-1]
        row = dict(reason="cancelled", cancel=True, revised=True, correct=True,
                   outcomes=[r["values"][r["request"]] for r in case["steps"][:2]],
                   latencies=[10,10], duration=150)
        validate(case, row)
        for outcomes in [row["outcomes"][::-1], row["outcomes"] + ["extra"]]:
            with self.assertRaises(AssertionError):
                validate(case, dict(row, outcomes=outcomes, latencies=[10]*len(outcomes)))


class AdapterTest(unittest.IsolatedAsyncioTestCase):
    async def test_reorder_and_guards(self):
        live = Live()
        await live.start()
        self.addAsyncCleanup(live.session.close)
        state = dict(epoch=3, stopped=False, instruction="Preview 37633",
                     labels=["Preview 37633", "Preview 89951"])
        for invalid in [dict(stopped=True), dict(instruction="Paused"), dict(instruction="Waiting"),
                        dict(labels=state["labels"][:1]*2), dict(labels=[])]:
            self.assertIsNone(await live.choose(dict(state, **invalid)))
        self.assertEqual(live.session.live.user_inputs, 0)
        for epoch in range(3, 6):
            state["epoch"] = epoch
            state["labels"].reverse()
            self.assertEqual(await live.choose(copy.deepcopy(state)),
                             dict(epoch=epoch, label=state["instruction"]))


if __name__ == "__main__":
    unittest.main()
