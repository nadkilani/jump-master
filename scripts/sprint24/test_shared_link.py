"""Queue accounting and independence of client workloads from shared capacity."""

import unittest

from .shared_link import CHUNKS, FIRST, Link, schedule


class SharedLinkTests(unittest.TestCase):
    def test_reservations_cannot_overlap_and_idle_time_is_not_credit(self):
        link = Link()
        self.assertEqual(link.reserve(1, 2), 3)
        self.assertEqual(link.reserve(1, 4), 7)
        self.assertEqual(link.reserve(2, 1), 8)
        self.assertEqual(link.reserve(20, 3), 23)

    def test_one_capacity_per_block_of_eight(self):
        rates = []
        corruption = set()
        for index in range(FIRST, FIRST + 64):
            corrupt, packets = schedule(index)
            self.assertEqual(schedule(index), (corrupt, packets))
            corruption.add(corrupt)
            rate = packets[0][1] / packets[0][2]
            if index % 8 == 0:
                rates.append(rate)
            self.assertAlmostEqual(rates[-1], rate)
            self.assertEqual(sum(n for _, _, n in packets), CHUNKS)
            for wait, service, n in packets:
                self.assertGreaterEqual(wait, 0)
                self.assertAlmostEqual(service, rate * n)
        self.assertEqual(len(set(rates)), 8)
        self.assertEqual(corruption, {False, True})
