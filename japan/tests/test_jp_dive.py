"""jproads.dive_shifts: a motorway ramp diving under the carriageway beside it is moved off it; a merge stays."""
import sys
import unittest
from collections import namedtuple
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jproads  # noqa: E402

Spec = namedtuple("Spec", "cls link width")
MAIN, RAMP = Spec("motorway", False, 9.0), Spec("motorway", True, 6.0)


def line(y, z, x0=0.0, x1=100.0):
    x = np.linspace(x0, x1, 21)
    return np.c_[x, np.full(21, float(y)), np.full(21, float(z))]


class DiveTest(unittest.TestCase):
    def shifts(self, ramp, main=None, spec=RAMP):
        lines = [line(0.0, 10.0) if main is None else main, ramp]
        decks = [("m", MAIN, lines[0], None), ("r", spec, lines[1], None)]
        return jproads.dive_shifts(decks, dict(enumerate(lines))).get(1)

    def test_under_and_close_moves_away_from_either_side(self):
        for y in (6.25, -6.25):
            got = self.shifts(line(y, 8.0))
            want = (9.0 + 6.0) / 2 + jproads.DIVE_CLEAR_M - 6.25
            # (+ is the ramp's left, +y here: away from the carriageway at y = 0)
            np.testing.assert_allclose(got, np.sign(y) * want)

    def test_a_merge_at_one_height_stays(self):
        self.assertIsNone(self.shifts(line(6.25, 10.0)))

    def test_left_alone(self):
        self.assertIsNone(self.shifts(line(2.0, 8.0)))                  # (on it: one surface)
        self.assertIsNone(self.shifts(line(9.0, 8.0)))                  # (room enough)
        self.assertIsNone(self.shifts(line(6.25, 5.0)))                 # (deep under it)
        self.assertIsNone(self.shifts(line(6.25, 12.0)))                # (over it)
        self.assertIsNone(self.shifts(line(6.25, 8.0), spec=MAIN))      # (no ramp)

    def test_eased_along_the_ramp(self):
        ramp = line(6.25, 10.0)
        ramp[8:13, 2] = 8.0                                             # (under for 20 m only)
        got = self.shifts(ramp)
        self.assertLessEqual(np.abs(np.diff(got)).max(), jproads.DIVE_RATE * 5.0 + 1e-9)
        self.assertAlmostEqual(float(got[10]), (9.0 + 6.0) / 2 + jproads.DIVE_CLEAR_M - 6.25)
        self.assertAlmostEqual(float(got[5]), float(got[8]) - jproads.DIVE_RATE * 15.0)
        self.assertEqual(float(got[0]), 0.0)

    def test_the_same_from_a_clipped_carriageway(self):
        ramp = line(6.25, 8.0, 40.0, 60.0)
        np.testing.assert_allclose(self.shifts(ramp), self.shifts(ramp, line(0.0, 10.0, 20.0, 80.0)))


if __name__ == "__main__":
    unittest.main()
