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


if __name__ == "__main__":
    unittest.main()
