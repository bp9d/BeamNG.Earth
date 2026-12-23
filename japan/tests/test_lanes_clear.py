"""Nothing standing in the lanes where ramps join (Fukuoka's Momochi ramps by the dome, 33.5958 N 130.3590 E): the pads'
railings and the parapets off the other decks' carriageways, decks side by side at one height, two roads between the
same two nodes both solved. Run: python -m unittest japan.tests.test_lanes_clear (from the repository)."""
import os
import sys
import unittest
from types import SimpleNamespace

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "server"))

import grading  # noqa: E402
import roads  # noqa: E402


def deck(fid, y, z, width=9.0, x0=0.0, x1=100.0):
    x = np.arange(x0, x1 + 1.0, 4.0)
    return fid, SimpleNamespace(width=width), np.c_[x, np.full(len(x), y)], np.full(len(x), z), 130.0


class NearSideTest(unittest.TestCase):
    def run_(self, y=-4.0):
        x = np.arange(0.0, 101.0, 1.0)
        return np.c_[x, np.full(len(x), y), np.zeros(len(x))]

    def test_a_merging_ramps_sidewalk_ends_at_the_main_road(self):
        own = np.array([[0.0, 0.0], [100.0, 0.0]])
        main = np.array([[0.0, -10.0], [100.0, 0.0]])            # (over the walk's line at x = 60)
        got = roads.near_side(self.run_(), own, [main])
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0][0, 0], got[0][-1, 0]), (0.0, 60.0))
        self.assertEqual(len(roads.near_side(self.run_(4.0), own, [main])[0]), 101)      # (the other side: all of it)

    def test_left_as_it_is(self):
        own = np.array([[0.0, 0.0], [100.0, 0.0]])
        run = self.run_()
        for ln in ([[50.0, -20.0], [50.0, 20.0]], [[0.0, -8.0], [100.0, -8.0]], [[100.0, 0.0], [200.0, -5.0]]):
            self.assertIs(roads.near_side(run, own, [np.array(ln)])[0], run, ln)     # (a crossing, beside it, going on)


class TrimUnderTest(unittest.TestCase):
    def cut(self, dz, flag=True):
        """The edges' y of a 9 m deck and a 6 m one 6 m to its right, dz lower, after roadmesh.trim_overlaps."""
        import roadmesh
        x = np.arange(0.0, 61.0, 4.0)
        rb = [((np.c_[x, np.full(len(x), y + w / 2)], np.c_[x, np.full(len(x), y - w / 2)], None, None, None,
                np.full(len(x), z)), {"fid": k, "trlo": flag}) for k, y, w, z in (("m", 0.0, 9.0, 9.3), ("r", -6.0, 6.0, 9.3 - dz))]
        return [(round(float(r[0][8, 1]), 2), round(float(r[1][8, 1]), 2)) for r, _c in roadmesh.trim_overlaps(rb)]

    def test_a_deck_is_whole_over_a_ramp_a_car_fits_under(self):
        whole, half = [(4.5, -4.5), (-3.0, -9.0)], [(4.5, -2.95), (-3.05, -9.0)]
        self.assertEqual(self.cut(3.5), whole)
        self.assertEqual(self.cut(3.5, False), half)        # (elsewhere as upstream)
        self.assertEqual(self.cut(1.5), half)


class SharedArchTest(unittest.TestCase):
    """Two low bores 8 m apart along x in one tube (x 0..60); the second is mapped 5 m past it at its start, 3 m short of its end."""
    SQ, N = 1.0, 128

    def ground(self, shared):
        sp = roads.Spec(8.0, "paved", False, "trunk")
        line = lambda x0, x1, y: np.c_[np.linspace(x0, x1, 14), np.full(14, y)]             # noqa: E731
        parts = [("a", sp, line(0.0, 60.0, 0.0), np.full(14, 10.0), 0.0), ("b", sp, line(57.0, -5.0, 8.0), np.full(14, 10.0), 0.0)]
        ax = 30.0 - self.N / 2 + np.arange(self.N)
        x, y = np.meshgrid(ax, ax - 30.0)
        z = np.where((x > 1) & (x < 59), 16.0, 10.0)
        h = {"a": 5.0, "b": 5.0}
        z = roads.arch_raise(parts, h, x.ravel(), y.ravel(), z.ravel(), shared=shared).reshape(z.shape)
        return x, y, z, roads.tunnel_hole_mask(parts, z, 30.0, 0.0, self.SQ, h, shared=shared)

    def blocked(self, shared):
        """Lane squares outside or in the first metres of the tube with ground 0.3-4 m over the floor and no hole."""
        x, y, z, hole = self.ground(shared)
        c = [z[:-1, :-1], z[1:, :-1], z[:-1, 1:], z[1:, 1:]]
        wall = (np.max(c, 0) > 10.3) & (np.min(c, 0) < 14.0) & ~hole[:-1, :-1]
        lanes = ((y >= -4) & (y < 4)) | ((y >= 4) & (y < 12))
        return int((wall & lanes[:-1, :-1]).sum()), z, x, y

    def test_the_lanes_before_a_shared_tube_are_open(self):
        n, z, x, y = self.blocked(True)
        self.assertEqual(n, 0)
        self.assertTrue((z[(np.abs(y - 4) < 8) & (x < 0)] <= 10.0).all(), "no soil before the portal")
        self.assertTrue((z[(np.abs(y - 4) < 8) & (x > 5) & (x < 55)] >= 15.0).all(), "soil over the tube")
        self.assertGreater(self.blocked(False)[0], 0)       # (each bore's own ends: soil in the lanes)

    def test_one_arch_as_before(self):
        sp = roads.Spec(8.0, "paved", False, "trunk")
        part = ("a", sp, np.array([[0.0, 0.0], [60.0, 0.0]]), np.array([10.0, 10.0]), 0.0)
        x, y = [v.ravel() for v in np.meshgrid(np.arange(-10.0, 70.0), np.arange(-10.0, 10.0))]
        z = np.full(len(x), 12.0)
        self.assertTrue(np.array_equal(roads.arch_raise([part], {"a": 5.0}, x, y, z, shared=True),
                                       roads.arch_raise([part], {"a": 5.0}, x, y, z)))


class MouthWalksTest(unittest.TestCase):
    """A tunnel along x: open 0..20, then its tube to 100 under ground rising over the vault 9 m in; a farm road over it."""
    def cuts(self, ground=lambda xy: np.where(xy[:, 0] > 29, 6.0, 0.0)):
        sp = roads.Spec(8.0, "paved", False, "trunk")
        part = lambda n, a, b: ("t.0#%d" % n, sp, np.array([[a, 0.0], [b, 0.0]]), np.zeros(2), 0.0)     # noqa: E731
        return roads.mouth_cuts([part(1, 20.0, 100.0)], [part(0, 0.0, 20.0)], {"t.0#1": 5.0}, {"t.0#1": (True, False)}, ground)

    def test_a_road_over_the_mouth_has_no_walk_there(self):
        cuts = self.cuts()
        self.assertEqual([c[0] for c in cuts], ["t", "t"])
        self.assertAlmostEqual(cuts[1][1][-1, 0], 29.0, delta=0.6)       # as far in as the ground is not over the vault
        self.assertAlmostEqual(self.cuts(lambda xy: np.full(len(xy), 9.0))[1][1][-1, 0], 26.0, delta=0.6)       # 6 m at least
        self.assertAlmostEqual(self.cuts(lambda xy: np.zeros(len(xy)))[1][1][-1, 0], 60.0, delta=0.6)           # 40 m at most
        walk = lambda x: np.array([[x, y, 0.0] for y in np.arange(-30.0, 31.0, 2.0)])           # noqa: E731
        for x, whole in ((10.0, False), (24.0, False), (50.0, True)):
            got = roads.cut_outside(walk(x), roads._cuts_for(cuts, "farm", walk(x)), 0.5)
            self.assertEqual(len(got) == 1, whole, x)
            self.assertTrue(whole or all((np.abs(r[:, 1]) > 4).all() for r in got), x)

    def test_its_own_road_and_its_approach_keep_theirs(self):
        cuts = self.cuts()
        self.assertEqual(roads._cuts_for(cuts, "t", np.array([[10.0, -30.0], [10.0, 30.0]])), [])
        self.assertEqual(roads._cuts_for(cuts, "approach", np.array([[-80.0, 0.0], [0.5, 0.0]])), [])


class TubeSkirtTest(unittest.TestCase):
    def test_a_house_over_a_tube(self):
        import buildings
        ln, half = [np.array([[-50.0, 0.0], [50.0, 0.0]])], [5.0]
        box = lambda y0, y1: np.array([[-4.0, y0], [4.0, y0], [4.0, y1], [-4.0, y1]])           # noqa: E731
        for y0, y1, over in ((-20.0, 20.0, True), (3.0, 12.0, True), (6.0, 12.0, False)):
            self.assertEqual(buildings.over_tube(box(y0, y1), ln, half), over, y0)
        self.assertEqual(buildings.skirt_m(SimpleNamespace(tube=True), True), buildings.TUBE_SKIRT_M)
        self.assertEqual(buildings.skirt_m(SimpleNamespace(tube=False), False), buildings.SKIRT_M)


class WallsClearTest(unittest.TestCase):
    def test_points_in_lanes(self):
        d = [deck("a", 0.0, 10.0)]
        xy = np.array([[50.0, 0.0], [50.0, 3.9], [50.0, 4.4], [50.0, 0.0], [-3.0, 0.0]])
        z = np.array([10.2, 10.0, 10.0, 15.0, 10.0])
        # (the middle; near the edge; on the edge, its own place; another level; past the deck's end)
        self.assertEqual(roads.in_lanes(xy, z, d).tolist(), [True, True, False, False, False])
        self.assertFalse(roads.in_lanes(xy, z, d, own="a").any())

    def test_a_pads_railing_leaves_the_road_beside_it(self):
        x = np.arange(30.0, 61.0)
        y = np.linspace(-8.0, 2.0, len(x))              # (from outside the carriageway into its middle)
        wall = np.c_[x, y, np.full(len(x), 10.1)], np.tile([0.0, 1.0], (len(x), 1))
        pad = (np.zeros((3, 3)), np.zeros(3), [wall], np.zeros((1, 3)))
        got = roads.pads_clear([pad], [deck("main", 0.0, 10.0)])[0]
        self.assertEqual(len(got), 4)
        self.assertEqual(len(got[2]), 1)
        pts, nrm = got[2][0]
        self.assertEqual(len(pts), len(nrm))
        self.assertLess(pts[:, 1].max(), -3.9)
        # (a road under it takes nothing)
        self.assertEqual(len(roads.pads_clear([pad], [deck("low", 0.0, 4.0)])[0][2][0][0]), len(x))

    def run_(self, y, nose=False, fid="ramp"):
        x = np.arange(0.0, 101.0, 4.0)
        ln = np.c_[x, y]
        return {"mid": ln, "ends": [], "deck": 0, "fid": fid, "line": ln, "edge": ln, "inner": ln,
                "z": np.full(len(x), 10.0), "v": x / 10, "out": np.tile([0.0, 1.0], (len(x), 1)), "nose": nose}

    def test_a_parapet_stops_at_the_other_road(self):
        x = np.arange(0.0, 101.0, 4.0)
        y = np.where(x < 40, -7.0, -7.0 + (x - 40) * 0.1)
        got = roads.parapets_clear([self.run_(y)], [deck("main", 0.0, 10.0), deck("ramp", -11.0, 10.0)])
        self.assertEqual(len(got), 1)
        self.assertLess(got[0]["line"][:, 1].max(), -3.9)
        n = len(got[0]["line"])
        for k in ("mid", "edge", "inner", "z", "v", "out"):
            self.assertEqual(len(got[0][k]), n, k)
        self.assertEqual(len(got[0]["ends"]), 1)        # (it tapers down where it stops)

    def test_what_is_clear_is_kept_as_it_is(self):
        run = self.run_(np.full(26, -7.0))
        self.assertIs(roads.parapets_clear([run], [deck("main", 0.0, 10.0)])[0], run)

    def test_a_median_barrier_in_two_decks_overlap_stays(self):
        run = self.run_(np.full(26, -3.5), nose=True)   # (1 m inside the other's edge: the overlap's middle)
        self.assertEqual(len(roads.parapets_clear([run], [deck("other", 0.0, 10.0)])[0]["line"]), 26)

    def test_japan_only(self):
        import crossings
        if crossings.region() is None:
            self.skipTest("no Japan provider")
        self.assertTrue(roads.walls_clear_at(33.5958, 130.3590))
        self.assertFalse(roads.walls_clear_at(39.29, -76.61))


class BesideTest(unittest.TestCase):
    x = np.arange(0.0, 201.0, 4.0)

    def at(self, y, z, half=4.5, link=False):
        n = len(self.x)
        return np.c_[self.x, np.broadcast_to(y, n)], np.array(np.broadcast_to(z, n), float), half, link

    def test_a_ramp_comes_to_its_road_and_keeps_its_ends(self):
        road, ramp = self.at(0.0, 10.0), self.at(7.0, 10.4, 3.25, True)
        z = grading._cw_beside(*ramp, [road])
        self.assertAlmostEqual(z[len(z) // 2], 10.0, delta=0.01)
        self.assertEqual((z[0], z[-1]), (10.4, 10.4))
        self.assertLess(np.abs(np.diff(z)).max(), 0.05 * 4.0)
        np.testing.assert_array_equal(grading._cw_beside(*road, [ramp]), road[1])      # (the road stays)

    def test_two_alike_meet_half_way(self):
        a, b = self.at(0.0, 10.0), self.at(8.0, 10.4)
        self.assertAlmostEqual(grading._cw_beside(*a, [b])[25], 10.2, delta=0.01)
        self.assertAlmostEqual(grading._cw_beside(*b, [a])[25], 10.2, delta=0.01)

    def test_a_ramp_goes_down_where_it_parts_from_its_road(self):
        y = 7.0 + np.maximum(self.x - 100.0, 0.0) * 0.1         # (their slabs part 117 m along)
        road, ramp = self.at(0.0, 10.0), self.at(y, 10.0 - np.maximum(self.x - 60.0, 0.0) * 0.04, 3.25, True)
        z = grading._cw_beside(*ramp, [road])
        self.assertLess(np.abs(z[self.x <= 108] - 10.0).max(), 0.06)
        self.assertGreater(np.diff(z).min(), -0.085 * 4.0)
        self.assertAlmostEqual(z[-1], ramp[1][-1])

    def test_a_ramp_with_no_room_for_that_goes_down_sooner(self):
        road, ramp = self.at(0.0, 10.0), self.at(7.0, 10.0 - np.maximum(self.x - 60.0, 0.0) * 0.06, 3.25, True)
        z = grading._cw_beside(*ramp, [road])
        self.assertAlmostEqual(z[-1], ramp[1][-1])
        self.assertGreater(np.diff(z).min(), -0.125 * 4.0)
        self.assertTrue((z >= ramp[1] - 1e-9).all())

    def test_what_is_no_one_surface(self):
        a = self.at(0.0, 10.0, 3.25, True)
        for b in (self.at(12.0, 10.4), self.at(7.0, 13.0), self.at((self.x - 100.0) * 0.6, 10.4)):
            np.testing.assert_array_equal(grading._cw_beside(*a, [b]), a[1])    # apart; another level; across it


class TwinsTest(unittest.TestCase):
    def test_two_roads_between_the_same_nodes_are_two_parts(self):
        import mapcells
        up = np.array([[0.0, 0.0], [50.0, 6.0], [100.0, 0.0]])
        down = np.array([[0.0, 0.0], [50.0, -6.0], [100.0, 0.0]])

        def parts(lat, lon):
            cell = {"ground": [], "ground_ids": [], "bridges": [up, down, up], "bridge_cls": ["motorway_link"] * 3,
                    "bridge_ids": ["a", "b", "a"], "bridge_levels": [1.0] * 3, "bridge_half": [3.0] * 3}
            p = grading._Planner.__new__(grading._Planner)
            import threading
            p.lock = threading.RLock()
            p._cell_enu = lambda k: cell
            p._marks_seen = p._marks_at = lambda *a: None
            p._cw_cell_tunnels = lambda k: []
            return [q[4] for q in p._cw_cell_parts(mapcells.cell_of(lat, lon))]
        if grading._xs.region() is None:
            self.skipTest("no Japan provider")
        self.assertEqual(parts(33.5958, 130.3590), ["a", "b"])
        self.assertEqual(parts(39.29, -76.61), ["a"])       # (elsewhere as upstream)


if __name__ == "__main__":
    unittest.main()
