"""Keep interruption flags separate from observations within the cue window."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import acttempo


class ActTempoTests(unittest.TestCase):
    def test_grade_and_clicks_are_separate(self):
        outcomes, runs = {}, {}
        for name, switch, success, clicks in (
            ("switch", True, True, [200]),
            ("duplicate", False, False, [100, 150, 6200]),
            ("absent", False, False, [99, 6201]),
            ("end", False, True, [6200]),
        ):
            outcomes[name] = dict(kind="barge_in" if switch else "backchannel", skydive=success)
            runs[name] = dict(result=dict(onset=100, duration=100, events=[[t, "Red"] for t in clicks]))
        payload = json.dumps(dict(outcomes=outcomes, runs=dict(skydive=runs))).encode()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "actions.json"
            path.write_bytes(payload)
            with self.assertRaises(ValueError):
                acttempo.audit(path)
            with patch.dict(acttempo.FILES, {path.name: hashlib.sha256(payload).hexdigest()}):
                result = acttempo.audit(path)
        self.assertEqual(result["correct_continuations"], [1, 3])
        self.assertEqual(result["continuation_trials_with_red"], 2)
        self.assertEqual(result["successful_median_ms"], 100)
