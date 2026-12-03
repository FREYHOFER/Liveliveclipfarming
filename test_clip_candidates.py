import unittest
from clip_candidates import candidates

class CandidateTests(unittest.TestCase):
    def test_short(self):
        self.assertEqual(candidates(10)[0]["end"], 10)
        self.assertEqual(len(candidates(10)), 1)
    def test_tail(self):
        clips = candidates(62)
        self.assertEqual([c["start"] for c in clips], [0,15,30,32])
        self.assertEqual(clips[-1]["end"], 62)
    def test_invalid(self):
        for value in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                candidates(value)

if __name__ == "__main__":
    unittest.main()
