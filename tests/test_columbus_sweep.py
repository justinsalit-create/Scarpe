import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_sweep as cs  # noqa: E402


class MissingBoundaries(unittest.TestCase):
    def test_covered_and_radius_towns_are_not_reported(self):
        towns = ["Mount Gilead", "Lewis Center", "Delaware", "Nowhere"]
        polys = {"Delaware": object()}
        self.assertEqual(cs.missing_boundaries(towns, polys), ["Nowhere"])

    def test_covering_remainder_is_a_sweep_town(self):
        for town, rest in cs.COVERED_ELSEWHERE.items():
            self.assertIn(town, cs.TOWNS)
            self.assertIn(rest, cs.TOWNS)


if __name__ == "__main__":
    unittest.main()
