"""Scoring tests use invented rows and never consume the final evaluation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ux_score import final, grade


class TestGoals(unittest.TestCase):
    def test_thresholds(self):
        for name,metrics in [
            ("base",(10,400,95,100,72)),("stretch",(7,385,97,100,75)),
            ("stretch stretch",(5,370,98,100,80)),("below base",(1,360,99,99,95)),
            ("below base",(10.001,370,100,100,90)),
        ]:
            self.assertEqual(grade(metrics),name)

    def test_blocks_and_stop(self):
        with TemporaryDirectory() as tmp:
            blocks=[]
            for i in range(3):
                seed=100000000+i
                rows=[dict(cancel=j<10, revised=10<=j<50, correct=True,
                           unsafe=0,refusals=0,latencies=[6]*(2 if j<10 else 5),
                           duration=380) for j in range(100)]
                browser=Path(tmp)/f"rows{i}"
                browser.write_text(json.dumps({"event":rows}))
                slots=Path(tmp)/f"slots{i}"
                slots.write_text(json.dumps(dict(seed=seed,groups=2000,
                                                opportunities=800,boosted_hits=600)))
                blocks.append((str(seed),browser,slots))
            self.assertEqual(final(blocks,"event","boosted_hits"),((6,380,100,100,75),"stretch"))
            with self.assertRaises(ValueError):
                final(blocks[:2],"event","boosted_hits")
            rows[0]["correct"]=False
            browser.write_text(json.dumps({"event":rows}))
            with self.assertRaises(ValueError):
                final(blocks,"event","boosted_hits")
