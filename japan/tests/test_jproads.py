"""japan/jproads.py: one-way pieces capped against their own continuation."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))

import jproads  # noqa: E402


class BesideTest(unittest.TestCase):
    NB = np.array([[-7.0, -39.0], [-5.0, -28.0], [2.0, 13.0]])         # Kokura's northbound way (m)

    def test_continuation_is_no_partner(self):
        on = np.array([[-9.0, -49.0], [-7.0, -39.0]])                  # the 10 m piece past the junction
        self.assertIsNone(jproads.beside(self.NB, on))

    def test_other_carriageway_is(self):
        sb = self.NB + [15.0, 0.0]
        gap = jproads.beside(self.NB, sb[::-1])
        self.assertIsNotNone(gap)
        self.assertAlmostEqual(gap, 15.0 * np.cos(np.arctan2(7.0, 41.0)), delta=0.5)

    def test_crossing_street_is_not(self):
        across = np.array([[-30.0, -10.0], [30.0, -10.0]])
        self.assertIsNone(jproads.beside(self.NB, across))


if __name__ == "__main__":
    unittest.main()
