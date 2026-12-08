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


if __name__ == "__main__":
    unittest.main()
