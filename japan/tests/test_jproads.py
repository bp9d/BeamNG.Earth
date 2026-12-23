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
                mock.patch.object(jproads, "RAMP_ROOM_ON", False), \
                mock.patch.object(jproads, "_in_japan", lambda f: True):
            got = jproads.motorway_widths(None, specs)
        with mock.patch.object(jproads, "_in_japan", lambda f: False):
            self.assertIs(jproads.motorway_widths(None, specs), specs)      # (elsewhere as upstream)
        self.assertEqual([s_ and s_.width for s_ in got], [9.0, 8.3, 14.0, 14.0, 6.5, None, 10.0])
        self.assertEqual(got[6].lanes, 2)             # (a toll plaza's booths on a ramp's bridge)
        self.assertIs(got[1], specs[1])


class RampRoomTest(unittest.TestCase):
    def rooms(self, rows, bridges=None):
        """rows: (y m, link, lanes, width) of 200 m one-way motorway lines -> [(width, lanes)]."""
        from collections import namedtuple
        from unittest import mock
        import roads
        Sp = namedtuple("Sp", "cls oneway lanes link width")
        lls = [np.array([[130.76 + x / 111320.0 / np.cos(np.radians(33.86)), 33.86 + y / 110540.0] for x in (0.0, 100.0, 200.0)])
               for y, *_ in rows]

        class Feats:
            lonlat = np.concatenate(lls)

            def parts(self, i):
                return [[lls[i]]]
        specs = [Sp("motorway", True, n, k, w) for _y, k, n, w in rows]
        kind = bridges or ["bridge"] * len(rows)
        with mock.patch.object(roads, "tag_level_ranges", lambda f, i: [(0.0, 1.0, kind[i])]):
            got = jproads.ramp_rooms(Feats(), specs)
        return [(round(s_.width, 1), s_.lanes) for s_ in got], got is specs

    def test_ramps_side_by_side_share_the_room(self):
        self.assertEqual(self.rooms([(0, True, 2, 10.0), (6.7, True, 1, 6.5)])[0], [(6.1, 1), (6.1, 1)])     # (Kurosaki)
        self.assertEqual(self.rooms([(0, True, 2, 10.0), (8.0, True, 2, 10.0)])[0], [(7.4, 2), (7.4, 2)])    # (the dome)
        self.assertEqual(self.rooms([(0, True, 1, 6.5), (4.6, True, 1, 6.5)])[0], [(5.0, 1), (5.0, 1)])      # (a lane at least)

    def test_beside_a_main_carriageway(self):
        self.assertEqual(self.rooms([(0, True, 2, 10.0), (8.3, False, 2, 9.0)])[0], [(6.4, 1), (9.0, 2)])
        self.assertTrue(self.rooms([(0, True, 1, 6.5), (6.5, False, 2, 9.0)])[1])       # (a merge's one lane: as it was)

    def test_left_alone(self):
        self.assertTrue(self.rooms([(0, True, 2, 10.0), (12.0, True, 1, 6.5)])[1])      # (room enough)
        self.assertTrue(self.rooms([(0, True, 2, 10.0), (6.7, True, 1, 6.5)], ["bridge", "ground"])[1])  # (one under the other)


class JunctionTest(unittest.TestCase):
    def test_inside_share(self):
        sq = np.array([[0.0, 0.0], [20.0, 0.0], [20.0, 20.0], [0.0, 20.0]])
        polys = [(sq, sq.min(0), sq.max(0))]
        self.assertGreater(jproads.inside_share(np.array([[2.0, 10.0], [18.0, 10.0]]), polys), 0.99)   # across it
        self.assertAlmostEqual(jproads.inside_share(np.array([[-20.0, 10.0], [20.0, 10.0]]), polys), 0.5, delta=0.05)
        self.assertEqual(jproads.inside_share(np.array([[30.0, 0.0], [60.0, 0.0]]), polys), 0.0)


if __name__ == "__main__":
    unittest.main()
