"""japan/profile: a carriageway's tunnels in its chains (grading.CW_TUNNELS) and their floors from the chains' profile
(roads.TUNNEL_Z_HOOK): the sections of a given floor, roads.tunnel_kinds."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

import roads  # noqa: E402


class TunnelKindsTest(unittest.TestCase):
    def test_same_as_the_hull_floors_sections(self):
        # tunnel_kinds on the hull's own floor gives tunnel_sections' kinds (the earthfast kinds_of, _shallow_full_low)
        rng = np.random.default_rng(7)
        for _ in range(40):
            n = int(rng.integers(20, 200))
            s = np.cumsum(np.r_[0.0, rng.uniform(1.5, 4.0, n - 1)])
            g = 70.0 + np.cumsum(rng.normal(0.0, 1.2, n))
            g[0], g[-1] = g[0] - 10.0, g[-1] - 10.0          # (portals at the foot of the hill)
            floor, kinds = roads.tunnel_sections(s, g)
            got = roads.tunnel_kinds(s, g - floor)
            np.testing.assert_array_equal(got, np.asarray(kinds))

    def test_given_floor(self):
        s = np.arange(0.0, 200.0, 4.0)
        cover = np.where((s > 40) & (s < 160), 20.0, 1.0)       # a hill 120 m long over the floor
        cover[(s > 90) & (s < 95)] = 2.0                         # a dip in it shorter than SECTION_MIN_M: closed
        k = roads.tunnel_kinds(s, cover)
        self.assertTrue((k[(s > 40) & (s < 160)] == 2).all())
        self.assertTrue((k[(s < 40) | (s > 160)] == 0).all())

    def test_empty(self):
        self.assertEqual(len(roads.tunnel_kinds(np.zeros(0), np.zeros(0))), 0)


class HookTest(unittest.TestCase):
    def test_no_hook_no_floor(self):
        tp = roads.TunnelProfiles.__new__(roads.TunnelProfiles)
        old = roads.TUNNEL_Z_HOOK
        try:
            roads.TUNNEL_Z_HOOK = None
            self.assertIsNone(tp._hook_floor(np.zeros((3, 2)), ("f", 0)))
            roads.TUNNEL_Z_HOOK = lambda frame, lines, fids: [np.array([1.0, np.nan, 2.0])]
            tp.frame = None
            self.assertIsNone(tp._hook_floor(np.zeros((3, 2)), ("f", 0)))      # (not finite: the hull as before)
            roads.TUNNEL_Z_HOOK = lambda frame, lines, fids: [np.array([1.0, 1.5, 2.0])]
            np.testing.assert_array_equal(tp._hook_floor(np.zeros((3, 2)), ("f", 0)), [1.0, 1.5, 2.0])
        finally:
            roads.TUNNEL_Z_HOOK = old


class MouthOutsTest(unittest.TestCase):
    """grading._Planner._mouth_outs: the ground under a deck that runs on into a portal graded to the floor's line."""

    class Frame:
        def enu_to_geodetic(self, e, n, u):
            return 33.8 + np.asarray(n) * 1e-5, 130.6 + np.asarray(e) * 1e-5, u

    class Spec:
        kind, width = "none", 8.0       # (not built: no shoulder, the half width 4 m)

    def planner(self, decks, ground):
        import grading
        p = grading._Planner.__new__(grading._Planner)
        p.frame = self.Frame()
        p.elev = lambda la, lo: ground((np.asarray(lo) - 130.6) / 1e-5)
        p._cells_round = lambda la, lo, r: ["c"]
        p._decks_in = lambda keys: (decks, False)
        return p

    def secs(self):
        xy = np.stack([np.arange(0.0, 101.0, 4.0), np.zeros(26)], 1)    # a tube from its portal at x 0 east
        return [("f", self.Spec(), xy, np.full(26, 70.0), 2)]

    def run_(self, decks, ground, on=True):
        import grading
        old = grading._xs.on_at
        try:
            grading._xs.on_at = lambda la, lo: on
            return self.planner(decks, ground)._mouth_outs(self.secs())
        finally:
            grading._xs.on_at = old

    @staticmethod
    def hill(x):        # the hill 2 m over the floor 20 m out of the portal, then the valley the deck spans
        return np.where(np.asarray(x) >= -20.0, 72.0, 60.0)

    def test_graded_under_the_deck(self):
        import grading
        deck = {"d": (np.array([[-60.0, 0.0], [0.0, 0.0]]), 5.0)}
        got = self.run_(deck, self.hill)
        self.assertEqual([f for f, _p in got], ["f" + grading.TUNNEL_TAG + "o0"])
        p = got[0][1]
        xy = np.asarray(p.xy)
        z = np.asarray(p.z)
        self.assertAlmostEqual(z[-1], 70.0)                       # (the portal: the floor)
        np.testing.assert_allclose(z[:-1], 70.0 - grading.CW_MOUTH_OUT_DROP_M)     # (under the deck: in its slab)
        np.testing.assert_allclose(xy[-1], [0.0, 0.0])          # (the road's way: out, then in to the portal)
        self.assertGreaterEqual(xy[:, 0].min(), -20.0 + 4.0 - 1e-6)    # (short of the run's end by the half width)
        self.assertEqual(p.rank, grading.GRADE_RANK_NONE)

    def test_half_width_over_a_valley(self):
        # nothing over the line (the deck spans a valley from the portal): the mouth plan's reach alone, lowered
        import grading
        deck = {"d": (np.array([[-60.0, 0.0], [0.0, 0.0]]), 5.0)}
        got = self.run_(deck, lambda x: np.full(np.shape(x), 50.0))
        self.assertEqual(len(got), 1)
        xy, z = np.asarray(got[0][1].xy), np.asarray(got[0][1].z)
        self.assertAlmostEqual(xy[:, 0].min(), -4.0)                  # (the half width: 4 m)
        np.testing.assert_allclose(z[:-1], 70.0 - grading.CW_MOUTH_OUT_DROP_M)

    def test_none_without_a_deck_or_outside(self):
        deck = {"d": (np.array([[-60.0, 0.0], [0.0, 0.0]]), 5.0)}
        self.assertEqual(self.run_({}, self.hill), [])                                    # (a road on the ground)
        self.assertEqual(self.run_({"d": (np.array([[-60.0, 30.0], [0.0, 30.0]]), 5.0)}, self.hill), [])
        self.assertEqual(self.run_(deck, self.hill, on=False), [])                        # (not solved here)


def across(sin_deg, at=15.0, half=200.0):
    """A straight road crossing the x axis at x = at, sin_deg degrees from it."""
    d = np.array([np.cos(np.radians(sin_deg)), np.sin(np.radians(sin_deg))])
    return np.array([[at, 0.0] - d * half, [at, 0.0] + d * half])


class SkewPortalTest(unittest.TestCase):
    """roads.skew_portal_out / skew_cover: a portal's whole face clear of the carriageway over it at a skew."""
    line = np.stack([np.arange(-60.0, 101.0, 4.0), np.zeros(41)], 1)     # the tunnel's road; its portal at x 0, in at +x
    s = np.arange(0.0, 161.0, 4.0)

    def out(self, road, hw=4.8, half=5.85):
        return roads.skew_portal_out(self.line, self.s, 60.0, -1, [(road, hw)], half)

    def test_corner_cleared(self):
        # Joyama's link: 33 degrees, 15 m inside (the centre line clears the road, the corner stands in it)
        road = across(33.0)
        ext = self.out(road)
        self.assertTrue(5.0 <= ext <= 16.0, ext)
        d, n = road[1] - road[0], None
        n = np.array([-d[1], d[0]]) / np.hypot(*d)
        for y in (-5.85, 5.85):
            for x in (-ext, -ext + roads.SKEW_PORTAL_IN_M):
                self.assertGreaterEqual(abs(float((np.array([x, y]) - road[0]) @ n)), 4.8 + roads.SKEW_PORTAL_CLEAR_M - 1e-6)

    def test_mirrored_end(self):
        line = self.line * [-1.0, 1.0]
        got = roads.skew_portal_out(line[::-1], self.s, 100.0, 1, [(across(33.0) * [-1.0, 1.0], 4.8)], 5.85)
        self.assertEqual(got, self.out(across(33.0)))

    def test_square_clear_or_flat_crossings_stay(self):
        self.assertEqual(self.out(across(80.0)), 0.0)                 # (the kernel's rule clears a square one)
        self.assertEqual(self.out(across(33.0, at=38.0)), 0.0)        # (far in: clear)
        self.assertEqual(self.out(across(5.0)), 0.0)                  # (side by side)
        self.assertEqual(roads.skew_portal_out(self.line, self.s, 60.0, -1, [], 5.85), 0.0)

    def test_cover(self):
        s = np.arange(0.0, 101.0, 2.0)
        xy = np.stack([s - 12.0, np.zeros(len(s))], 1)                  # (the range moved 12 m out; covered from x 0)
        kinds = np.where(xy[:, 0] >= 0.0, 1, 0)
        kinds[-1] = 1
        got = roads.skew_cover(xy, s, kinds, [across(33.0)], [4.8], 5.85)
        self.assertTrue((got == 1).all())
        np.testing.assert_array_equal(roads.skew_cover(xy, s, kinds, [across(80.0)], [4.8], 5.85), kinds)


class ShortBoxTest(unittest.TestCase):
    def test_short_box_before_a_tube_is_open(self):
        s = np.arange(0.0, 100.0, 3.0)
        bare = np.full(len(s), 2)
        bare[:4] = bare[-4:] = 0
        box = np.where(bare == 0, 1, 2)
        np.testing.assert_array_equal(roads.no_short_box(bare, box, s), bare)
        bare[:8] = 0                                                # (21 m: a box of its own)
        box = np.where(bare == 0, 1, 2)
        got = roads.no_short_box(bare, box, s)
        self.assertTrue((got[:8] == 1).all() and (got[-4:] == 0).all())


class MouthLidTest(unittest.TestCase):
    """grading._Planner._mouth_lids: the ground over the tube level with the carriageway over it."""

    def run_(self, rank, road=None, on=True, z=77.0):
        import grading

        class Spec(MouthOutsTest.Spec):
            cls, link = "trunk", True
        p = grading._Planner.__new__(grading._Planner)
        p.frame = MouthOutsTest.Frame()
        xy = np.stack([np.arange(0.0, 81.0, 4.0), np.zeros(21)], 1)
        road = across(33.0, at=28.0) if road is None else road
        pl = grading.Plan(road, np.full(2, z), 5.8)
        pl.rank = rank
        old = grading._xs.on_at
        try:
            grading._xs.on_at = lambda la, lo: on
            return p._mouth_lids([("t", Spec(), xy, np.full(21, 70.0), 1)], [("r", pl)])
        finally:
            grading._xs.on_at = old

    def test_level_with_the_road(self):
        import grading
        got = self.run_(116)
        self.assertEqual([f for f, _p in got], ["t" + grading.TUNNEL_TAG + "l0"])
        xy = np.asarray(got[0][1].xy)
        np.testing.assert_allclose(got[0][1].z, 77.0)
        self.assertAlmostEqual(xy[0, 0], grading.CW_MOUTH_LID_IN_M)
        self.assertAlmostEqual(xy[-1, 0], 28.0)

    def test_none(self):
        self.assertEqual(self.run_(112), [])                            # (a street over it)
        self.assertEqual(self.run_(116, across(85.0, at=28.0)), [])      # (square: the bank as it is)
        self.assertEqual(self.run_(116, on=False), [])
        self.assertEqual(self.run_(116, z=74.0), [])                    # (no room over the tube)


class OwnSurfaceTest(unittest.TestCase):
    """ownsurface.py: a lower road eases onto a higher one where they meet, not where it passes beside it."""

    @staticmethod
    def plan(xy, z, rank, rid):
        import grading
        p = grading.Plan(np.array(xy, float), np.array(z, float), 5.0, road_half=3.5)
        p.rank, p.rid = rank, rid
        return p

    def test_passing_beside_keeps_its_own(self):
        import ownsurface
        f = ownsurface.Field([self.plan([(-100, 0), (100, 0)], [0, 0], 112, 0),
                              self.plan([(-100, 8), (100, 8)], [3, 3], 108, 1)])
        np.testing.assert_array_equal(f.weight(np.array([-50.0, 0.0, 50.0]), np.array([8.0, 6.0, 4.0])), 0.0)

    def test_the_mouth_eases_and_the_rest_does_not(self):
        import ownsurface
        f = ownsurface.Field([self.plan([(-100, 0), (100, 0)], [0, 0], 112, 0),
                              self.plan([(0, 0), (0, 100)], [0, 8], 108, 1)])
        w = f.weight(np.array([0.0, 0.0, np.nan]), np.array([7.0, 80.0, 0.0]))
        self.assertGreater(w[0], 0.95)
        self.assertEqual(w[1], 0.0)
        self.assertEqual(w[2], 0.0)

    def test_a_point_does_not_depend_on_the_others(self):
        import ownsurface
        f = ownsurface.Field([self.plan([(-100, 0), (100, 0)], [0, 0], 112, 0),
                              self.plan([(0, 0), (0, 100)], [0, 8], 108, 1)])
        x, y = np.linspace(-30, 30, 50), np.linspace(0, 60, 50)
        one = np.concatenate([f.weight(x[i:i + 1], y[i:i + 1]) for i in range(50)])
        np.testing.assert_array_equal(f.weight(x, y), one)


class MouthCurveTest(unittest.TestCase):
    """mouthprofile.py: a side road leaves the through road's surface as one smooth curve."""

    def town(self, side_xy=((0, 0), (0, 100)), rank=106):
        plan = OwnSurfaceTest.plan
        return [("a", plan([(-100, 0), (0, 0), (100, 0)], [-5, 0, 5], 106, 0)),       # through, climbing 5 % east
                ("b", plan(side_xy, [0, 10], rank, 1))]                               # ending on it, climbing 10 %

    def test_solve_keeps_a_straight_line(self):
        import mouthprofile
        z = np.linspace(0, 3, 33)[None]
        np.testing.assert_allclose(mouthprofile.solve(np.ones((1, 33)), z, np.array([1.5]), 600.0), z, atol=1e-9)

    def test_the_mouth_lies_on_the_through_road(self):
        import grading
        import mouthprofile
        plans = self.town()
        self.assertEqual(mouthprofile.apply(plans, grading._replan), 1)
        p = plans[1][1]
        at = np.arange(0.0, 100.0, 2.0)
        z = np.interp(at, p.xy[:, 1], p.z)
        self.assertLess(np.abs(z[at <= 5.0]).max(), 0.02)                     # flat across its core
        self.assertLess(np.abs(np.diff(z, 2)).max(), 0.10)                    # (the kink it was: 0.2 and more)
        np.testing.assert_allclose(z[at >= 50.0], 0.1 * at[at >= 50.0], atol=1e-6)      # its own past the window
        self.assertAlmostEqual(float(p.bank[0]), -0.05, places=3)             # (its left is west: 5 % down)
        self.assertAlmostEqual(float(p.bank[-1]), 0.0)
        np.testing.assert_array_equal(plans[0][1].z, [-5, 0, 5])              # the through road stays

    def test_left_alone(self):
        import grading
        import mouthprofile
        self.assertEqual(mouthprofile.apply(self.town(rank=112), grading._replan), 0)   # higher than the through road
        self.assertEqual(mouthprofile.apply(self.town(side_xy=((0, 0), (100, 15))), grading._replan), 0)    # a merge
        plans = self.town()
        plans[1][1].abut = (True, False)                                                # a bridge's end
        self.assertEqual(mouthprofile.apply(plans, grading._replan), 0)


class GroundWeightTest(unittest.TestCase):
    """CW_GROUND_REGION_W: a carriageway follows a long hill of the ground, and not its bumps."""

    def solve(self, w, bump=0.0):
        import carriageways as cw
        x = np.arange(0.0, 1601.0, cw.STEP_M)
        u = np.clip((x - 400.0) / 800.0, 0.0, 1.0)
        t = 20.0 * u * u * (3.0 - 2.0 * u)              # 20 m up over 800 m: 3.75 % at the steepest
        if bump:
            t = t + np.where(np.abs(x - 200.0) < 10.0, bump, 0.0)
        ws = np.full(len(x), float(w))
        ws[[0, -1]] = cw.ANCHOR_W
        g, k = cw.limits("trunk")
        return t, cw.solve([dict(t=t, w=ws, grade=g, K=k)])[0]

    def test_follows_the_hill(self):
        import grading
        t, z = self.solve(grading.CW_GROUND_REGION_W)
        self.assertLess(np.abs(z - t).max(), 0.3)
        t, z = self.solve(0.2)                          # (as it was: metres off)
        self.assertGreater(np.abs(z - t).max(), 1.0)

    def test_not_a_bump(self):
        import grading
        t, z = self.solve(grading.CW_GROUND_REGION_W, bump=1.0)
        self.assertLess(z[:100].max(), 0.5)
        self.assertLess(np.abs(np.diff(z, 2)).max(), 0.01 * 16.0 / 25.0 * 1.06)     # the class's curve limit


class DipCeilingTest(unittest.TestCase):
    def test_a_hill_comes_back_to_its_ground(self):
        import grading
        dq = np.arange(0.0, grading.XS_FLOOR_M + 1.0)
        past = np.maximum(dq - 28.0, 0.0)
        for grade in (0.08, 0.14):
            ground = 1.4 + grade * dq                       # 1.4 m over the dip's floor at the crossing, climbing
            road = np.minimum(ground, grading.dip_ceiling(0.0, past, dq, True))
            self.assertAlmostEqual(float(road[-1]), float(ground[-1]))          # (no step where the ceiling ends)
            self.assertEqual(float(road[0]), 0.0)
        self.assertLess(float(grading.dip_ceiling(0.0, past, dq, False)[-1]), 8.0)      # (elsewhere as it was)


class RegionOnlyTest(unittest.TestCase):
    def test_headroom_by_the_place_whatever_is_on(self):
        from unittest import mock
        import crossings
        import geodesy
        import grading
        japan = lambda la, lo: 30.0 < la < 46.0 and 128.0 < lo < 146.0
        with mock.patch.object(crossings, "ON", True), mock.patch.object(crossings, "region", lambda: japan):
            at = lambda la, lo: grading._cw_headroom(geodesy.EnuFrame(la, lo), (0.0, 0.0))
            self.assertEqual(at(33.8, 130.6), grading.CW_HEADROOM_REGION_M)
            self.assertEqual(at(-31.9, 115.9), grading.CW_HEADROOM_M)


if __name__ == "__main__":
    unittest.main()
