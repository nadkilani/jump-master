"""Conservation of service during a change of link rate."""

import unittest

from .shock import Switch, link


class ShockTests(unittest.TestCase):
    def test_queued_packet_straddles_drop(self):
        queue = Switch(1, 2, 0.5)
        self.assertEqual(queue.reserve(10, 1), 10.5)
        self.assertEqual(queue.reserve(10, 1.5), 12)
        self.assertEqual(queue.reserve(10, 1), 14)
        self.assertEqual(queue.reserve(16, 1), 18)

    def test_idle_time_and_recovery(self):
        queue = Switch(2, 0.5, 2)
        self.assertEqual(queue.reserve(20, 0.5), 21)
        self.assertEqual(queue.reserve(21.5, 1.25), 22.5)
        self.assertEqual(queue.reserve(25, 1), 25.5)

    def test_wave_clock_is_independent_of_direction(self):
        drop = link(160000, "drop")
        recover = link(160000, "recover")
        self.assertEqual(drop.after, recover.after)
        self.assertEqual(drop.rates, recover.rates[::-1])
        self.assertNotEqual(drop.after, link(160008, "drop").after)
