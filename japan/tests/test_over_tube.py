"""A carriageway over an underpass and at its decks' ends stays smooth (the Kyushu Expressway north of Miyawaka IC): its own
surface over a tube, the tube under its lanes, the deck's end at its road. Run: python -m unittest
japan.tests.test_over_tube (from the repository)."""
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "server"))

import crossings  # noqa: E402
import grading  # noqa: E402
import roads  # noqa: E402

FRAME = SimpleNamespace(enu_to_geodetic=lambda e, n, u: (np.asarray(n) * 1e-5 + 33.7, np.asarray(e) * 1e-5 + 130.6, u))
on = mock.patch.object(crossings, "on_at", lambda la, lo: True)
off = mock.patch.object(crossings, "on_at", lambda la, lo: False)


def spec(cls="motorway", width=9.0, link=False):
    return SimpleNamespace(cls=cls, width=width, link=link)


class OverTubeTest(unittest.TestCase):
    def over(self, segs, pts, ranks=None):
        a, b = np.array([s[0] for s in segs], float), np.array([s[1] for s in segs], float)
        h = np.full(len(segs), 4.5)
        got = (a, b, None, None, h, None, None, np.array(ranks or [grading.GRADE_RANK_BUILT + 18] * len(segs)))
        me = SimpleNamespace(lock=threading.Lock(), covers={"c": [(np.array([[0., -30.], [0., 30.]]), 9.0)]})
        pack = SimpleNamespace(h=h, near=lambda *box: got)
        p = np.array(pts, float)
        return grading._Planner._roads_over_tubes(me, p[:, 0], p[:, 1], np.ones(len(p), bool), ["c"], pack,
                                                  np.full(len(p), 33.7), np.full(len(p), 130.6))

    def test_the_road_crossing_over_it(self):
        with on:
            r = self.over([((-50, 0), (50, 0))], [(0, 0), (3, 4), (0, 16), (0, 25)])
        self.assertEqual(r.tolist(), [True, True, True, False])

    def test_not_its_own_road_nor_a_track(self):
        with on:
            self.assertIsNone(self.over([((0, 30), (0, 80))], [(0, 29)]))           # (going on from its portal)
            self.assertIsNone(self.over([((-50, 0), (50, 0))], [(0, 0)], ranks=[3]))    # (unpaved)
            self.assertIsNone(self.over([((-50, 40), (50, 40))], [(0, 29)]))        # (past its end)
        with off:
            self.assertIsNone(self.over([((-50, 0), (50, 0))], [(0, 0)]))


class UnderRoadTest(unittest.TestCase):
    def tunnel(self, z_road, cls="primary", half=60.0):
        t = roads.TunnelProfiles.__new__(roads.TunnelProfiles)
        t.frame, t._hw = FRAME, {("m", "g"): 5.0}
        t._ground = lambda p: np.full(len(p), float(z_road))
        s = np.arange(0.0, 2 * half + 1, 4.0)
        xy = np.c_[np.zeros(len(s)), s - half]
        road = {("m", "g"): [np.array([[-50., 0.], [50., 0.]])]}
        return t._under_roads(spec(cls), xy, s, np.zeros(len(s)), 0, len(s) - 1, 5.0, road, (False, False))

    def test_the_floor_goes_down_for_it(self):
        with on:
            floor, th = self.tunnel(5.2)            # (0.5 m lacks)
        self.assertAlmostEqual(th, 5.0, places=3)
        self.assertAlmostEqual(floor.min(), -0.5, places=3)
        self.assertEqual((floor[0], floor[-1]), (0.0, 0.0))

    def test_then_the_tube_is_lower(self):
        with on:
            floor, th = self.tunnel(4.2, half=12.0)
            self.assertLessEqual(floor.max() + th + roads.BORE_FIT_M, 4.2 + 1.0)
            self.assertLessEqual(th - 0.0 + roads.BORE_FIT_M + floor[len(floor) // 2], 4.2 + 1e-6)
            self.assertGreaterEqual(th, roads.UNDER_ROAD_MIN_H)
            # (a carriageway's tunnel keeps its solved floor)
            floor, th = self.tunnel(4.2, cls="trunk")
        self.assertEqual(np.abs(floor).max(), 0.0)
        self.assertAlmostEqual(th, 3.5, places=3)

    def test_room_enough_or_elsewhere_nothing(self):
        with on:
            floor, th = self.tunnel(9.0)
        self.assertEqual((np.abs(floor).max(), th), (0.0, 5.0))
        with off:
            floor, th = self.tunnel(4.2)
        self.assertEqual((np.abs(floor).max(), th), (0.0, 5.0))


class EndsMetTest(unittest.TestCase):
    def met(self, step, cls="motorway", fid="a"):
        b = roads.BridgeProfiles.__new__(roads.BridgeProfiles)
        b.frame = FRAME
        b._ground = lambda p: np.full(len(p), 10.0 + step)
        x = np.arange(0.0, 61.0, 4.0)
        pool = {("a.1", 0): (spec(cls), np.c_[x, np.zeros(len(x))], None)}
        return b._ends_met([("a.1", 0)], pool, [np.full(len(x), 10.0)],
                           {(fid, "g"): [np.array([[60.0, 0.0], [90.0, 0.0]])]})[0]

    def test_the_end_at_its_road(self):
        with on:
            z = self.met(0.8)
        self.assertAlmostEqual(z[-1], 10.8, places=6)
        self.assertAlmostEqual(z[0], 10.0, places=6)            # (no road going on there)
        self.assertLess(np.abs(np.diff(z)).max() / 4.0, 0.03)

    def test_left_as_it_is(self):
        with on:
            for kw in (dict(step=0.8, cls="residential"), dict(step=0.8, fid="b"), dict(step=4.0), dict(step=0.0)):
                self.assertEqual(np.abs(self.met(**kw) - 10.0).max(), 0.0, kw)
        with off:
            self.assertEqual(np.abs(self.met(0.8) - 10.0).max(), 0.0)


class LinkWholeTest(unittest.TestCase):
    def ends(self, whole):
        main = grading.Plan(np.c_[np.arange(0., 201., 5.), np.zeros(41)], np.zeros(41), 6.0)
        x = np.arange(0., 101., 5.)
        link = grading.Plan(np.c_[x, np.linspace(20., 0., len(x))], np.zeros(len(x)), 4.0)     # (running into it)
        main.rank = grading.GRADE_RANK_BUILT + 2 * grading.JUNCTION_RANK["motorway"]
        link.rank = main.rank - 1
        main.rid, link.rid = 1, 2
        plans = [main, link]
        pack = grading.merge_plan_set(plans, whole)
        return np.asarray(plans[1].xy)[-1], sorted(set(np.asarray(pack.rk).tolist()))

    def test_a_link_is_not_cut_at_its_roads_edge(self):
        cut, ranks = self.ends(False)
        self.assertGreater(cut[1], 1.0)
        end, same = self.ends(True)
        self.assertAlmostEqual(end[1], 0.0, places=6)
        self.assertEqual(ranks, same)                   # (its rank in the blend stays under its road's)


if __name__ == "__main__":
    unittest.main()
