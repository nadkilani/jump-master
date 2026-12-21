"""Check attribution and counterfactual sensor shifts independently of outcomes."""

import unittest
from itertools import islice

import numpy as np

from scripts.forecast import challenge

from . import profile_shift as ps


class ProfileTests(unittest.TestCase):
    def test_credit_matches_unshuffled_jobs(self):
        for seed in (1912, 1921):
            sources = {app: ps.sim.generate(app, 5, 2**32 + seed) for app in ps.WEB + ps.OFFICE}
            sources["media"] = challenge.generate(5, 2**32 + seed)
            tags = list(ps.app_order(seed, 10))
            self.assertEqual([next(sources[t]) for t in tags], list(ps._jobs(seed, 10)))

    def test_warning_ablation_removes_only_cues(self):
        rows = list(ps._jobs(1948, 10))
        silent = list(ps.degraded(rows, "silent"))
        self.assertEqual(ps.without_cues(ps.matrix(rows, ps.ROBUST)).tolist(), ps.matrix(silent, ps.ROBUST).tolist())
        for mode in ("silent", "unrelated", "coarse"):
            for (prefix, e, d), (new, ne, nd) in zip(rows, ps.degraded(rows, mode), strict=True):
                self.assertEqual((e, d), (ne, nd))
                for old, changed in zip(prefix, new, strict=True):
                    self.assertEqual((old[0], old[2], old[5]), (changed[0], changed[2], changed[5]))
                    if mode == "coarse":
                        self.assertEqual(old[3:5], changed[3:5])
                        self.assertLessEqual(changed[1], old[1])
                        self.assertLess(old[1] - changed[1], 0.101)
                    else:
                        self.assertEqual(old[1], changed[1])

    def test_training_never_samples_office_parameters(self):
        jobs = list(islice(ps.profiles(201), 128))
        reference = [ps.sim._JOBS[k] for k in ps.WEB]
        self.assertTrue(any(job not in reference for job in jobs))
        for column, web in zip(zip(*jobs), zip(*reference), strict=True):
            self.assertEqual(set(column), set(web))
        rows = ps.randomized_rows(10, 201)
        self.assertEqual(len(rows), 40)
        self.assertEqual(rows, ps.randomized_rows(10, 201))
        self.assertTrue(np.isfinite(ps.matrix(rows, ps.ROBUST)).all())

    def test_capability_is_separate_from_observed_false_and_jobs_stay_in_place(self):
        rows = list(ps._jobs(1958, 10))
        mixed, known = ps.partial(rows, 1958)
        np.testing.assert_array_equal(known.reshape(-1, 4).sum(axis=1), 2)
        x = ps.matrix(rows, ps.ROBUST)
        actual = ps.mark(ps.matrix(mixed, ps.ROBUST), known)
        np.testing.assert_array_equal(actual, ps.mark(x, known))
        np.testing.assert_array_equal(actual[known], x[known])
        np.testing.assert_array_equal(actual[np.ix_(~known, ps.CUES)], -1)
        np.testing.assert_array_equal(ps.mark(x, np.ones(len(rows), dtype=bool)), x)
        self.assertEqual([r[1:] for r in rows], [r[1:] for r in mixed])
