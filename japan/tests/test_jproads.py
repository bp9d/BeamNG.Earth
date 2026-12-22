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


class MotorwayWidthTest(unittest.TestCase):
    def test_the_ordinances_widths(self):
        self.assertAlmostEqual(jproads.motorway_width(2, False, True), 9.0)        # an urban expressway's viaduct
        self.assertAlmostEqual(jproads.motorway_width(2, False, False), 10.75)
        self.assertAlmostEqual(jproads.motorway_width(1, True, True), 6.5)

    def test_only_wide_one_way_motorways(self):
        from collections import namedtuple
        from unittest import mock
        import roads
        Sp = namedtuple("Sp", "cls oneway lanes link width")
        specs = [Sp("motorway", True, 2, False, 14.0), Sp("motorway", True, 2, False, 8.3), Sp("trunk", True, 2, False, 14.0),
                 Sp("motorway", False, 2, False, 14.0), Sp("motorway", True, 1, True, 8.3), None,
                 Sp("motorway", True, 5, True, 27.5)]
        with mock.patch.object(roads, "tag_level_ranges", lambda f, i: [(0.0, 1.0, "bridge")]), \
                mock.patch.object(jproads, "_in_japan", lambda f: True):
            got = jproads.motorway_widths(None, specs)
        with mock.patch.object(jproads, "_in_japan", lambda f: False):
            self.assertIs(jproads.motorway_widths(None, specs), specs)      # (elsewhere as upstream)
        self.assertEqual([s_ and s_.width for s_ in got], [9.0, 8.3, 14.0, 14.0, 6.5, None, 10.0])
        self.assertEqual(got[6].lanes, 2)             # (a toll plaza's booths on a ramp's bridge)
        self.assertIs(got[1], specs[1])


class JunctionTest(unittest.TestCase):
    def test_inside_share(self):
        sq = np.array([[0.0, 0.0], [20.0, 0.0], [20.0, 20.0], [0.0, 20.0]])
        polys = [(sq, sq.min(0), sq.max(0))]
        self.assertGreater(jproads.inside_share(np.array([[2.0, 10.0], [18.0, 10.0]]), polys), 0.99)   # across it
        self.assertAlmostEqual(jproads.inside_share(np.array([[-20.0, 10.0], [20.0, 10.0]]), polys), 0.5, delta=0.05)
        self.assertEqual(jproads.inside_share(np.array([[30.0, 0.0], [60.0, 0.0]]), polys), 0.0)


if __name__ == "__main__":
    unittest.main()
