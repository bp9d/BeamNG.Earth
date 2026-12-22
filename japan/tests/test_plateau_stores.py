"""Large stores: plateau_layer._stores (which, how many parking storeys, their annexes) and buildings' drawing of them
(_plan_store, _store_parking), and surveyed outlines under a ramp (_ramp_only)."""
import math
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(ROOT, "japan"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)
import buildings  # noqa: E402
import geodesy  # noqa: E402
import plateau_layer as pl  # noqa: E402

LAT, LON = 33.8, 130.5
FRAME = geodesy.EnuFrame(LAT, LON, 0.0)


def rect(x0, y0, x1, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)


def features(rows):
    """[(ring in metres, properties)] as the layer's Features."""
    out = []
    for k, (r, props) in enumerate(rows):
        q = np.vstack([r, r[:1]])
        la, lo, _ = FRAME.enu_to_geodetic(q[:, 0], q[:, 1], np.zeros(len(q)))
        out.append({"properties": {"id": f"b{k}", **props},
                    "geometry": {"type": "Polygon", "coordinates": [np.c_[lo, la].tolist()]}})
    return pl._features_from_geojson({"features": out}, "buildings").localize(FRAME)


STORE = {"usage": 402, "num_floors": 5, "height": 24.0}


class Layer(unittest.TestCase):
    def test_parking_storeys_and_annex(self):
        f = features([(rect(0, 0, 120, 80), STORE),
                      (rect(20, -15, 90, -0.4), {"height": 10.0}),           # against its wall
                      (rect(20, -60, 90, -40), {"height": 10.0}),            # across the lot
                      (rect(120.3, 0, 140, 60), {"height": 9.0, "usage": 411}),    # says what it is
                      (rect(0, 100, 120, 180), dict(STORE, num_floors=2)),   # low: no parking storeys
                      (rect(200, 0, 220, 30), STORE)])                       # small
        pl._stores(f, FRAME)
        np.testing.assert_array_equal(f.attrs["_store"], np.array([3, pl.STORE_ANNEX] + [np.nan] * 4, np.float32))
        self.assertEqual(str(f.attrs["class"][1]), "retail")
        self.assertEqual(f.attrs["num_floors"][1], 2)
        self.assertEqual(str(f.attrs["class"][2]), "")
        self.assertEqual(str(f.attrs["class"][3]), "house")

    def test_switches_are_in_the_key(self):
        was = pl.rules_key()
        try:
            pl.STORES_ON = False
            self.assertNotEqual(pl.rules_key(), was)
        finally:
            pl.STORES_ON = True


class Drawing(unittest.TestCase):
    RING = rect(0, 0, 120, 80)

    def plan(self, cover=0.2, **kw):
        at = {"class": "retail", "height": 24.0, "num_floors": 5, "roof_shape": "", "seed_id": "x", "_store": 3.0}
        at.update(kw)
        return buildings.plan(self.RING, at, lat=LAT, lon=LON, cover=cover)

    def test_plan(self):
        s = self.plan()
        self.assertEqual(s.store[0], 3)
        self.assertAlmostEqual(s.height, 24.0 - 4.8)
        self.assertAlmostEqual(s.floors * s.floor_h + s.store[0] * s.store[1], s.height)
        self.assertIsNone(self.plan(_store=None).store)
        self.assertIsNone(self.plan(cover=0.7).store, "a town's department store")
        self.assertEqual(self.plan(_store=0.5, height=10.0, num_floors=2).store[0], 0)

    def test_mesh_stays_on_its_outline(self):
        for lite in (False, True):
            s = self.plan()
            s.front = 0
            P, UV, T, M, mats, C = buildings.build([(s, 10.0, 10.5)], lite=lite)
            P = np.asarray(P, float).reshape(-1, 3)
            self.assertTrue(np.isfinite(P).all() and np.isfinite(np.asarray(UV, float)).all())
            self.assertGreater(P[:, :2].min(), -0.6)
            self.assertTrue((P[:, :2].max(0) < [120.6, 80.6]).all())
            self.assertLess(P[:, 2].max(), 10.5 + s.height + 12.0)
            dark = [k for k, v in enumerate(np.asarray(C).reshape(-1, 4)[:, :3].max(1)) if v < 40]
            self.assertGreater(len(dark), 0, "the parking storeys' openings")
            z = P[dark][:, 2]
            self.assertGreater(z.min(), 10.5 + s.floors * s.floor_h - 0.01, "none in the shops' walls")
            self.assertLess(len(np.asarray(T).reshape(-1, 3)), 6000)
        self.assertIsNotNone(buildings.collision_mesh([(self.plan(), 10.0, 10.5)]))

    def test_ramp(self):
        ramp = [np.array([[100.0, -30.0], [100.0, 40.0]])]
        along = [np.array([[-10.0, y], [130.0, y]]) for y in (20.0, 40.0, 60.0)]
        yes = {"_surveyed": 1.0}
        self.assertTrue(buildings._ramp_only(self.RING, yes, ramp))
        self.assertFalse(buildings._ramp_only(self.RING, {}, ramp), "a machine-learned outline")
        self.assertFalse(buildings._ramp_only(self.RING, yes, along), "under decks from end to end")
        self.assertFalse(buildings._ramp_only(rect(95, 0, 105, 40), yes, ramp), "the deck itself")


if __name__ == "__main__":
    unittest.main()
