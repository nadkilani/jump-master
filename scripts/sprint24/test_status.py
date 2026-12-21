"""Training corruption affects only the two optional observation signals."""

import unittest
from .status import overlay, perturb


def reading(t, n):
    return t, 0.3, True, True, n, True


class StatusTests(unittest.TestCase):
    def test_cut_alignment_and_stale_reads(self):
        source = [reading(t, 7) for t in (0, 10, 20, 30, 40)]
        donor = [(0, 0, False, True, 1, False), (11, 0, False, False, 2, False), (30, 0, False, True, 3, False)]
        changed = overlay(source, donor)
        self.assertEqual([r[3:5] for r in changed], [(False, 0), (True, 1), (True, 1), (False, 2), (True, 3)])
        self.assertEqual([r[:3] + r[5:] for r in changed], [r[:3] + r[5:] for r in source])

    def test_matched_recipients_and_distinct_donors(self):
        rows = [((reading(0, i + 1),), "failed", i) for i in range(40)]
        dropped, foreign, blind = [perturb(rows, 257, mode) for mode in ("drop", "foreign", "blind")]
        self.assertEqual(foreign, perturb(rows, 257, "foreign"))
        self.assertEqual([r[1:] for r in rows], [r[1:] for r in foreign])
        indices = [i for i, r in enumerate(dropped) if r != rows[i]]
        self.assertEqual(indices, [i for i, r in enumerate(foreign) if r != rows[i]])
        self.assertEqual(len(indices), 20)
        self.assertCountEqual([foreign[i][0][0][4] for i in indices], [i + 1 for i in range(40) if i not in indices])
        self.assertTrue(all(r[0][0][3:5] == (False, 0) for r in blind))
        self.assertTrue(all(r[0][0][3] for r in rows))
        with self.assertRaises(ValueError):
            perturb(rows[:-1], 257, "drop")

    def test_shared_banner_comes_from_other_group_in_same_block(self):
        from .status_shift import broadcast

        rows = [((reading(0, i),), "ready", i) for i in range(16)]
        moved = list(broadcast(rows))
        self.assertEqual([r[0][-1][4] for r in moved], [7] * 4 + [3] * 4 + [15] * 4 + [11] * 4)
        self.assertEqual([r[1:] for r in moved], [r[1:] for r in rows])
        with self.assertRaises(ValueError):
            list(broadcast(rows[:-4]))
