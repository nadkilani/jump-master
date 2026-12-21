import unittest
from selector import METHODS, replay, bucket


def block(i,stamp,winner):
    return dict(block=i,utc=stamp,rows=[["a","b",1,2,*range(1,13)]],
                hits={m:([0] if m==winner else []) for m in METHODS})


class TestSelector(unittest.TestCase):
    def test_freeze_before_scoring(self):
        rows=[block(0,0,"recent"),block(1,100,"eta"),block(2,480,"trend"),
              block(3,950,"trend"),block(4,960,"recent")]
        result=replay(rows)
        self.assertEqual(result[0]["blocks"],[2,3])
        self.assertEqual(result[0]["methods"]["0,1"],"eta")
        self.assertEqual(result[0]["hits"]["selector"],0)
        self.assertEqual(result[1]["methods"]["0,1"],"trend")
        self.assertEqual(replay(rows[:-1]),result[:1])

    def test_scored_outcomes_cannot_change_policy(self):
        for winner in METHODS:
            result=replay([block(1,1,"window"),block(2,500,winner)])
            self.assertEqual(result[0]["methods"]["0,1"],"window")
            self.assertEqual(result[0]["hits"]["selector"],int(winner=="window"))

    def test_buckets(self):
        self.assertEqual(bucket([1000]*3+[1500]*3),(0,2))
        self.assertEqual(bucket([80000]*3+[30000]*3),(2,0))


if __name__=="__main__":
    unittest.main()
