import unittest
from pathlib import Path
from unittest.mock import Mock
from assess import load, audit
from run import Frozen, cases, intervene, resolve


class GuardTest(unittest.TestCase):
    def test_bad_prefix_fails_before_any_proposal(self):
        for ticks in ([1]*5, [1]*5+[0], [1]*5+[-2], [1]*5+[float("nan")], [1]*5+[float("inf")]):
            for arm in ("eta","window"):
                page = Mock()
                page.evaluate.return_value = {"prefix":ticks}
                with self.assertRaises(ValueError):
                    intervene(page,Frozen.__new__(Frozen),arm)
                self.assertEqual(page.evaluate.call_count,1)

    def test_revoke_drops_cache(self):
        for arm in ("eta","window"):
            page, model = Mock(),Mock()
            model.delay.return_value = 55
            page.evaluate.side_effect = [{"prefix":[4]*6},dict(epoch=1,ready=False,request="File 123456",
                                          labels=["File 123456"]),dict(end=True)]
            result = intervene(page,model,arm)
            self.assertEqual(result["prepared"],1)
            self.assertEqual(result["reused"],0)
            self.assertFalse(any("commitPicker" in c.args[0] for c in page.evaluate.call_args_list))

    def test_partial_and_duplicate(self):
        for labels in ([], ["File 100000"], ["File 100001"]*2):
            for arm in ("direct","eta"):
                self.assertIsNone(resolve(dict(epoch=1,request="File 100001",labels=labels),arm))

    def test_races_in_raw_trials(self):
        rows=load(Path(__file__).with_name("trials.jsonl.gz"))
        audit(rows)
        for r in rows:
            self.assertTrue(r["correct"])
            self.assertEqual(r["unsafe"]+r["postStopViews"],0)
            if r["scenario"] in ("late","swap"):
                self.assertEqual(r["stale"],1)
            if r["scenario"] in ("stop","privacy"):
                self.assertEqual(r["receipts"],[])
        rows[0]=rows[1]
        with self.assertRaises(AssertionError):
            audit(rows)


if __name__=="__main__":
    unittest.main()
