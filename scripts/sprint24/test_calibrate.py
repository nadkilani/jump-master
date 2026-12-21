"""Keep web calibration independent of the four-job scheduling decision."""

import unittest
from unittest.mock import patch

import numpy as np

from . import calibrate as study


class CalibrationTests(unittest.TestCase):
    def test_web_fit_corpus_is_disjoint_from_application_holdouts(self):
        with patch.object(study.sim, "generate", side_effect=lambda app, n, seed: [app]) as generator:
            self.assertCountEqual(study.web_rows(2000212), ("gmail", "drive", "calendar", "chrome"))
            self.assertEqual(generator.call_count, 4)
            self.assertTrue(all(c.args[1:] == (8000, 2000212) for c in generator.call_args_list))

    def test_winners_are_paired_first_maxima(self):
        self.assertEqual(study.winners(np.array([0.1, 0.4, 0.4, 0, 0.3, 0.2, 0, 0.8])).tolist(), [1, 7])

    def test_confidence_only_models_preserve_the_selected_subset(self):
        rng = np.random.default_rng(12)
        scores = rng.uniform(0.05, 0.95, (320, 6))
        labels = rng.random(320) < scores[:, -1]
        fits = study.fit(scores, labels)
        # No outcome-dependent indices are passed into stacking.
        np.testing.assert_allclose(study.components(scores), np.log(scores[:, 2:5] / (1 - scores[:, 2:5])))
        self.assertEqual([m.n_features_in_ for m in fits], [1, 1, 3])
        jobs = [([], "ready", 200 if ok else 501) for ok in labels]
        values = np.column_stack((scores, fits[-1].predict_proba(study.components(scores))[:, 1]))
        block = study.temporal.assess(jobs, values)
        report = study.report([block], fits)
        chosen = study.winners(scores[:, -1])
        self.assertEqual(report["blend"]["hits"], labels[chosen].sum())
        self.assertEqual(report["blend"]["selected"]["brier_delta_vs_blend"], [0, 0])
        for key, model in zip(("all_web", "chosen_web"), fits[:2], strict=True):
            p = model.predict_proba(study.logits(scores[chosen, -1]))[:, 1]
            self.assertAlmostEqual(report["blend"][key]["brier"], ((p - labels[chosen]) ** 2).mean())
        with self.assertRaises(ValueError):
            study.temporal.assess(jobs[:-1], values[:-1])
