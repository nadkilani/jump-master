"""Check cache invalidation and ambiguity independently from browser truth."""

import unittest
from unittest.mock import patch
from engine import Scope, Specialist, choose


class TestLookahead(unittest.TestCase):
    def test_ambiguous(self):
        self.assertIsNone(choose([(0.97, 10, 10), (0.96, 60, 10)], (0.9, 0.03)))
        self.assertIsNone(choose([(0.77, 10, 10)], (0.9, 0.03)))
        self.assertEqual(choose([(0.97, 10, 10), (0.96, 11, 10)], (0.9, 0.03)), (10, 10))

    def test_scope(self):
        agent = Specialist.__new__(Specialist)
        agent.calls = agent.hits = 0
        agent.cut = (0.8, 0.1)
        agent.invalidate()
        scope = Scope(1, 1, "inbox")
        with (
            patch("engine.propose", return_value=([(10, 12)], None)) as vision,
            patch.object(agent, "model", create=True) as model,
        ):
            model.score.return_value = []
            with patch("engine.ranked", return_value={"add": [(0.9, 10, 12)]}):
                agent.prepare(b"first", scope)
                self.assertEqual(agent.lookup("add", b"first", scope), (10, 12))
                self.assertEqual(agent.hits, 1)
                agent.lookup("add", b"changed", scope)
                agent.lookup("add", b"changed", Scope(1, 2, "inbox"))
                agent.lookup("add", b"changed", Scope(1, 2, "drive"))
                agent.lookup("add", b"changed", Scope(2, 2, "drive"))
                self.assertEqual(vision.call_count, 5)
                self.assertIsNone(agent.lookup("add", b"changed", Scope(2, 2, "drive", False)))
                self.assertIsNone(agent.lookup("unknown", b"changed", scope))
                self.assertIsNone(agent._key)
                self.assertEqual(vision.call_count, 5)


if __name__ == "__main__":
    unittest.main()
