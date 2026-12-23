"""A pair of carriageways side by side (Route 3 at Orio, 33.8594 N 130.7066 E and its tunnels at 33.8668 N 130.7070 E): each on
its own surface where they stand at different heights, their tunnels under the hill with their portals side by side. Run:
python -m unittest japan.tests.test_twin_roads (from the repository)."""
import os
import sys
import unittest
from types import SimpleNamespace

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "server"))

import grading  # noqa: E402
import ownsurface  # noqa: E402
import roads  # noqa: E402

TRUNK = grading.GRADE_RANK_BUILT + 2 * grading.JUNCTION_RANK["trunk"]
RANK_MIN = TRUNK - 1


def plan(y, z, x0=0.0, x1=100.0, half=5.0, road=4.0, rank=TRUNK, rid=1):
    x = np.arange(x0, x1 + 1.0, 4.0)
    p = grading.Plan(np.c_[x, np.full(len(x), y)], np.full(len(x), float(z)), half, road_half=road)
    p.rank, p.rid = rank, rid
    return p


class WallsTest(unittest.TestCase):
    def split(self, plans, pts):
        p = np.array(pts, float)
        got = {}
        for at, others, w in ownsurface.Walls(plans, RANK_MIN).split(p[:, 0], p[:, 1]):
            for a, v in zip(at.tolist(), w.tolist()):
                got[a] = others, round(v, 3)
        return got

    def test_each_side_its_own(self):
        got = self.split([plan(0, 13.0), plan(5.8, 7.7, rid=2)], [(50, 0), (50, 2.7), (50, 3.1), (50, 5.8), (50, 20)])
        self.assertEqual(got, {0: ((1,), 1.0), 1: ((1,), 1.0), 2: ((0,), 1.0), 3: ((0,), 1.0)})

    def test_the_wall_by_the_widths_drawn(self):
        # (Orio: 8.1 m wide over a road planned 7.6 m and drawn 5.8 m wide, 6.1 m apart)
        plans = [plan(0, 13.3, half=5.04, road=4.04), plan(6.1, 7.9, half=4.8, road=3.8, rid=2)]
        q = np.arange(0.0, 6.2, 0.1)
        def wall(drawn):
            of = {a: o for at, o, _w in ownsurface.Walls(plans, RANK_MIN, drawn).split(np.full(len(q), 50.0), q) for a in at.tolist()}
            return next(q[a] for a in range(len(q)) if of[a] == (0,))
        self.assertGreater(wall([4.04, 2.9]), 0.8 * 4.04 + 0.2)          # (clear of the outer 4/5 of both)
        self.assertLess(wall([4.04, 2.9]), 6.1 - 0.8 * 2.9 - 0.1)
        self.assertAlmostEqual(wall([4.04, None]), wall(None), 1)
        self.assertAlmostEqual(wall(None), 3.2, 1)

    def test_as_before_elsewhere(self):
        at = [(50, 0), (50, 3)]
        self.assertEqual(self.split([plan(0, 8.0), plan(5.8, 7.7, rid=2)], at), {})             # (at one height)
        self.assertEqual(self.split([plan(0, 13.0), plan(3.0, 7.7, rid=2)], at), {})            # (a fork's mouth)
        self.assertEqual(self.split([plan(0, 13.0), plan(14.0, 7.7, rid=2)], at), {})           # (apart)
        self.assertEqual(self.split([plan(0, 13.0), plan(5.8, 7.7, rank=TRUNK - 8, rid=2)], at), {})    # (a street)

    def test_the_other_roads_pieces_together_and_eased_out(self):
        two = [plan(0, 13.0), plan(5.8, 7.7, x1=48.0, rid=2), plan(5.8, 7.7, x0=48.0, x1=60.0, rid=3)]
        got = self.split(two, [(48, 0), (73, 0), (90, 0)])
        self.assertEqual(got[0][0], (1, 2))
        self.assertTrue(0.0 < got[1][1] < 1.0)
        self.assertNotIn(2, got)

    def test_graded_apart(self):
        plans = [plan(0, 13.0), plan(5.8, 7.7, rid=2)]
        pack = grading.PlanPack(plans)
        pack.walls = ownsurface.Walls(plans, RANK_MIN)
        e, n = np.full(3, 50.0), np.array([0.0, 2.4, 5.8])
        base = np.full(3, 10.0)
        blended = grading.grade_points(e, n, base, pack)
        out = blended.copy()
        grading._Planner._apart(SimpleNamespace(_batter_window=lambda *a: None), e, n, base, plans, pack, 0.0, out)
        self.assertLess(blended[1], 12.5)
        np.testing.assert_allclose(out, [13.0, 13.0, 7.7], atol=0.02)


class TwinTunnelTest(unittest.TestCase):
    def setUp(self):
        self.s = np.arange(0.0, 401.0, 4.0)
        self.xy = np.c_[self.s, np.zeros(len(self.s))]
        self.br = np.zeros(len(self.s), bool)

    def test_the_hill_beside_the_others_tunnel_is_not_the_roads(self):
        tn = (self.s >= 160) & (self.s <= 340)
        raw = np.where((self.s > 100) & (self.s < 341), 29.0, 23.0)
        tube = np.array([[102.0, 8.4], [341.0, 8.4]])
        got = grading._cw_beside_tunnel(self.xy, self.s, self.br, tn, raw, [tube])
        self.assertEqual(self.s[got].tolist(), np.arange(104.0, 157.0, 4.0).tolist())
        flat = np.full(len(self.s), 23.0)       # (its own cutting in the elevation: its ground)
        self.assertFalse(grading._cw_beside_tunnel(self.xy, self.s, self.br, tn, flat, [tube]).any())
        self.assertFalse(grading._cw_beside_tunnel(self.xy, self.s, self.br, tn, raw, [tube + [0, 30]]).any())

    def test_down_for_its_cover(self):
        tn = (self.s >= 40) & (self.s <= 360)
        line = np.full(len(self.s), 20.0)
        d = grading._cw_tunnel_dip(self.s, tn, line, line + 3.0)
        self.assertTrue(np.isnan(d[~tn]).all())
        self.assertAlmostEqual(float(np.nanmin(d)), 23.0 - grading.CW_TUNNEL_DIP_COVER_M, 6)
        self.assertLessEqual(float(np.nanmax(np.abs(np.diff(d)))) / 4.0, grading.CW_TUNNEL_DIP_GRADE + 1e-9)
        self.assertTrue(np.isnan(grading._cw_tunnel_dip(self.s, tn, line, line + 30.0)).all())   # (a mountain's)
        short = (self.s >= 40) & (self.s <= 100)
        self.assertTrue(np.isnan(grading._cw_tunnel_dip(self.s, short, line, line + 3.0)).all())

    def test_open_beside_the_other_road(self):
        kinds = np.full(len(self.s), 1)
        road = np.array([[-50.0, 8.4], [56.0, 8.4]])
        cover = np.full(len(self.s), 6.0)
        got = roads.twin_open(self.xy, self.s, kinds, cover, [(road, 11.0)])
        self.assertEqual(self.s[got == 0].tolist(), np.arange(0.0, 57.0, 4.0).tolist())
        self.assertTrue((roads.twin_open(self.xy, self.s, kinds, cover + 10.0, [(road, 11.0)]) == 1).all())
        self.assertTrue((roads.twin_open(self.xy, self.s, kinds, cover, [(road + [0, 9.0], 11.0)]) == 1).all())


if __name__ == "__main__":
    unittest.main()
