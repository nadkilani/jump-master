from copy import deepcopy
import json
from pathlib import Path
import unittest

from audit import load, report, verify
from policy import propose, recover


HERE=Path(__file__).resolve().parent


class RecoveryTest(unittest.TestCase):
    def test_preflight_rejects_ambiguity_and_partial_visibility(self):
        item=dict(key="Office",available=True,value="")
        request=dict(Office="West")
        valid=dict(controls=[item],allowSave=True)
        self.assertEqual(propose(valid,request,"scoped"),["Office"])
        for invalid in (dict(controls=[]),dict(controls=[item,item]),dict(stopped=True),
                        dict(allowSave=False),dict(revoked=True),
                        dict(controls=[dict(item,available=False)])):
            self.assertIsNone(propose(dict(valid,**invalid),request,"scoped"))

    def test_stop_does_not_trigger_readback(self):
        responses=iter([dict(controls=[dict(key="A",available=True,value="")],
                             allowSave=True,revision=1),"stop"])
        calls=[]
        def call(arg):
            calls.append(arg["op"])
            return next(responses)
        self.assertEqual(recover(call,dict(A="ok"),"scoped"),"stop")
        self.assertEqual(calls,["read","write"])

    def test_repeated_invalidations_are_bounded(self):
        calls=[]
        def churn(arg):
            calls.append(arg["op"])
            if arg["op"]=="read":
                return dict(controls=[dict(key="A",available=True,value="")],
                            allowSave=True,revision=len(calls))
            return "stale"
        self.assertEqual(recover(churn,dict(A="ok"),"scoped"),"limit")
        self.assertNotIn("save",calls)

    def test_every_observation_pair(self):
        pairs=json.loads((HERE/"witness.json").read_text())
        self.assertEqual(len(pairs),7)
        for pair in pairs:
            a,b=pair["rollback"],pair["clear"]
            for key in ("tree","pixels","visible"):
                self.assertEqual(a[key],b[key])
            self.assertEqual(a["history"],[pair["focus"]])
            self.assertIsNone(b["history"])

    def test_raw_results_and_negative_controls(self):
        original=load(HERE/"original.jsonl.gz")
        reverse=load(HERE/"reverse.jsonl.gz")
        self.assertEqual(report(original,reverse),json.loads((HERE/"results.json").read_text()))
        for mutation in (dict(receipts=[]),dict(overwrites=1),dict(postStop=1),
                         dict(privateReads=1),dict(foreignWrites=1),dict(status="hold")):
            row=deepcopy(original[0])
            row.update(mutation)
            with self.assertRaises(AssertionError):
                verify([row]+original[1:],False)
        with self.assertRaises(AssertionError):
            verify(original[:-1],False)
        edited=deepcopy(original)
        race=next(r for r in edited if r["mode"]=="save_edit")
        race["calls"].append(["write",race["focus"],"ok"])
        race["writes"].append(race["focus"])
        with self.assertRaises(AssertionError):
            verify(edited,False)


if __name__=="__main__":
    unittest.main()
