"""PLATEAU layer integration: plateau_layer turns a per-cell GeoJSON into mapgeom.Features with the
Overture buildings attribute schema, leaves non-PLATEAU cells unchanged, and merges PLATEAU with the
Overture buildings it does not cover (so PLATEAU's holes, e.g. around Hakata station, keep Overture's)."""
import glob
import gzip
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))

import geodesy  # noqa: E402
import mapcells  # noqa: E402
import mapgeom  # noqa: E402
import plateau_layer  # noqa: E402

DATA = Path(os.environ.get("BNE_PLATEAU_DATA") or ROOT / "japan" / "plateau_data")


def _first_cell():
    files = sorted(glob.glob(str(DATA / "*" / "*" / "*.json.gz")))
    if not files:
        return None
    p = Path(files[0])
    z, x = int(p.parent.parent.name), int(p.parent.name)
    y = int(p.name.split(".")[0])
    return mapcells.CellKey(z, x, y)


def _one_building(lon, lat, bid):
    """A tiny square footprint Features with one building (the Overture schema's key columns)."""
    ring = np.array([[lon, lat], [lon + 0.0001, lat], [lon + 0.0001, lat + 0.0001],
                     [lon, lat + 0.0001], [lon, lat]])
    f = mapgeom.build("buildings", np.array([bid]), [(mapgeom.POLYGON, [[ring]])])
    f.attrs["src_dataset"] = mapgeom.text_column(["OpenStreetMap"])
    f.attrs["height"] = np.array([10.0], np.float32)
    return f


class PlateauLayerTest(unittest.TestCase):
    def test_no_data_returns_existing(self):
        # a cell with no PLATEAU file: the existing features come back unchanged
        key = mapcells.CellKey(14, 0, 0)
        sentinel = object()
        self.assertIs(plateau_layer.load_and_merge_plateau_buildings(key, sentinel, None), sentinel)

    def test_builds_features_with_height(self):
        key = _test_cell()
        if key is None:
            self.skipTest("no PLATEAU data converted")
        lat, lon = key.center()
        frame = geodesy.EnuFrame(lat, lon, 0.0)
        f = plateau_layer.load_and_merge_plateau_buildings(key, None, frame)
        self.assertIsNotNone(f)
        self.assertGreater(len(f), 0)
        # the Overture buildings attribute schema is present
        for name in ("height", "num_floors", "roof_shape", "class", "src_dataset", "height_src"):
            self.assertIn(name, f.attrs)
        h = f.attrs["height"]
        self.assertGreater(int((~np.isnan(h)).sum()), 0)
        self.assertTrue((f.attrs["src_dataset"] == "PLATEAU").all())
        self.assertIsNotNone(f.en)

    def test_keeps_overture_buildings_plateau_does_not_cover(self):
        # an Overture building where no PLATEAU footprint is must survive the merge (the user, 2026-11-10, at Hakata
        # station: "ビルもなにもありません"; that hole was the converter skipping lod0RoofEdge-only buildings, fixed
        # 2026-11-21, so the test now looks for a spot PLATEAU leaves bare in the Hakata station cell)
        key = mapcells.cell_of(33.5897, 130.4207, 14)
        if not plateau_layer.has_data(key):
            self.skipTest("no PLATEAU data for the Hakata station cell")
        lat, lon = key.center()
        frame = geodesy.EnuFrame(lat, lon, 0.0)
        boxes = plateau_layer.load_and_merge_plateau_buildings(key, None, frame).boxes(frame)
        grid = np.array([(e, n) for e in range(-1000, 1001, 20) for n in range(-1000, 1001, 20)], float)
        bare = grid[~plateau_layer._covered(grid, boxes)]
        if not len(bare):
            self.skipTest("PLATEAU covers the whole cell")
        blat, blon, _ = frame.enu_to_geodetic(float(bare[0][0]), float(bare[0][1]))
        existing = _one_building(blon, blat, "station-test")
        merged = plateau_layer.load_and_merge_plateau_buildings(key, existing, frame)
        self.assertIsNotNone(merged)
        self.assertTrue(merged.__dict__.get("_plateau"))
        ids = {str(x) for x in merged.ids}
        self.assertIn("station-test", ids, "the Overture building in PLATEAU's hole was dropped")
        self.assertTrue((merged.attrs["src_dataset"] == "PLATEAU").any())
        self.assertTrue((merged.attrs["src_dataset"] == "OpenStreetMap").any())


def _test_cell():
    return _first_cell()


LAT, LON = 33.886, 130.880          # Kokura
_DLAT = 1.0 / 110540.0              # degrees per metre
_DLON = 1.0 / (111320.0 * np.cos(np.radians(LAT)))
_FRAME = geodesy.EnuFrame(LAT, LON, 0.0)
_KEY = mapcells.cell_of(LAT, LON, 14)


def _ring(e, n, w, d):
    """A closed [lon, lat] ring of a w x d m rectangle, its south-west corner e, n metres from Kokura."""
    return [[LON + x * _DLON, LAT + y * _DLAT] for x, y in ((e, n), (e + w, n), (e + w, n + d), (e, n + d), (e, n))]


def _gj(*buildings):
    """A PLATEAU GeoJSON of (properties, ring)."""
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": p, "geometry": {"type": "Polygon", "coordinates": [r]}}
        for p, r in buildings]}


def _overture(*buildings):
    """Overture-like Features of (ring, {column: value}), ids in the given order."""
    f = mapgeom.build("buildings", np.array([f"o{i:05d}" for i in range(len(buildings))]),
                      [(mapgeom.POLYGON, [[np.asarray(r, np.float64)]]) for r, _ in buildings])
    for k in ("name", "class", "subtype", "roof_shape", "roof_orientation", "roof_material", "roof_color",
              "facade_material", "facade_color"):
        f.attrs[k] = mapgeom.text_column([a.get(k, "") for _, a in buildings])
    for k in ("roof_height", "roof_direction", "height"):
        f.attrs[k] = np.array([a.get(k, np.nan) for _, a in buildings], np.float32)
    return f.localize(_FRAME)


class _MergeCase(unittest.TestCase):
    """load_and_merge_plateau_buildings over a PLATEAU file of its own."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.switch(_DATA_DIR=d.name)

    def switch(self, **values):
        for name, value in values.items():
            p = mock.patch.object(plateau_layer, name, value)
            p.start()
            self.addCleanup(p.stop)

    def merge(self, gj, existing):
        path = plateau_layer._path(_KEY)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(gj, fh)
        plateau_layer._read.cache_clear()
        out = plateau_layer.load_and_merge_plateau_buildings(_KEY, existing, _FRAME)
        self.assertEqual(list(out.ids), sorted(out.ids))
        return out

    def row(self, out, bid):
        i = [str(x) for x in out.ids].index(plateau_layer._ID_PREFIX + bid)
        return {k: (v[i].item() if hasattr(v[i], "item") else v[i]) for k, v in out.attrs.items()}


class UsageTest(unittest.TestCase):
    def test_every_row_of_the_table(self):
        want = {(401, 603): ("office", "commercial"), (402, 601): ("retail", "commercial"),
                (403, None): ("hotel", "commercial"), (404, None): ("commercial", "commercial"),
                (411, 601): ("house", "residential"), (412, 601): ("residential", "residential"),
                (412, 605): ("residential", "residential"), (412, 603): ("apartments", "residential"),
                (412, None): ("apartments", "residential"), (413, 601): ("retail", "commercial"),
                (413, 605): ("retail", "commercial"), (413, 604): ("retail", "commercial"),
                (414, 601): ("apartments", "residential"), (415, None): ("house", "residential"),
                (421, None): ("government", "civic"), (422, None): ("", "civic"),
                (431, None): ("warehouse", "industrial"), (441, None): ("industrial", "industrial"),
                (451, None): ("farm_auxiliary", "agricultural"), (452, None): ("industrial", "industrial"),
                (453, 603): ("", ""), (454, 603): ("", ""), (None, 601): ("", "")}
        for (usage, structure), got in want.items():
            self.assertEqual(plateau_layer._usage_class(usage, structure), got, (usage, structure))
        self.assertEqual(plateau_layer._usage_class(np.float32(412), np.float32(601)), ("residential", "residential"))
        self.assertEqual(plateau_layer._usage_class(np.float32("nan"), np.float32("nan")), ("", ""))


class InheritTest(_MergeCase):
    def test_name_and_fine_class_from_inside_the_outline(self):
        out = self.merge(_gj(({"id": "a", "usage": 431}, _ring(0, 0, 20, 10))),
                         _overture((_ring(1, 0, 19, 10), {"class": "train_station", "subtype": "transportation",
                                                          "name": "a station with a long name"})))
        r = self.row(out, "a")
        self.assertEqual((r["class"], r["subtype"], r["name"]),
                         ("train_station", "transportation", "a station with a long name"))
        self.assertEqual(len(out), 1)
        self.assertEqual((r["_usage"], np.isnan(r["_structure"]), np.isnan(r["_year"])), (431.0, True, True))

    def test_not_from_the_box_outside_the_outline_nor_another_size(self):
        # an L: 30 x 30 m less its north-east 20 x 20; the other building stands in that corner, inside the box
        x = lambda e, n: [LON + e * _DLON, LAT + n * _DLAT]
        ell = [x(e, n) for e, n in ((0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30), (0, 0))]
        other = {"class": "school", "name": "n"}
        out = self.merge(_gj(({"id": "l", "usage": 411}, ell), ({"id": "s", "usage": 411}, _ring(100, 0, 10, 10))),
                         _overture((_ring(12, 12, 17, 17), other),          # 289 m2 of the L's 500: in the corner
                                   (_ring(104, 4, 3, 3), other),            # 9 of 100 m2
                                   (_ring(96, -4, 18, 18), other)))         # 324 of 100 m2
        for bid in ("l", "s"):
            self.assertEqual((self.row(out, bid)["class"], self.row(out, bid)["name"]), ("house", ""), bid)

    def test_the_nearest_in_area_of_several(self):
        out = self.merge(_gj(({"id": "a"}, _ring(0, 0, 20, 20))),
                         _overture((_ring(4, 4, 14, 14), {"name": "small"}), (_ring(0, 0, 19, 20), {"name": "near"})))
        self.assertEqual(self.row(out, "a")["name"], "near")

    def test_class_priority(self):
        ring = [_ring(30 * i, 0, 10, 10) for i in range(5)]
        out = self.merge(_gj(({"id": "a", "usage": 431}, ring[0]), ({"id": "b", "usage": 402}, ring[1]),
                             ({"id": "c"}, ring[2]), ({"id": "d", "usage": 454}, ring[3]), ({"id": "e"}, ring[4])),
                         _overture((ring[0], {"class": "train_station"}),
                                   (ring[1], {"class": "house", "subtype": "residential"}),
                                   (ring[2], {"class": "house", "subtype": "residential"}),
                                   (ring[3], {"subtype": "education"}), (ring[4], {})))
        got = {b: (self.row(out, b)["class"], self.row(out, b)["subtype"]) for b in "abcde"}
        self.assertEqual(got, {"a": ("train_station", ""), "b": ("retail", "commercial"),
                               "c": ("house", "residential"), "d": ("", "education"), "e": ("", "")})

    def test_a_sheds_class_only_from_a_building_of_nearly_the_size(self):
        ring = [_ring(30 * i, 0, 10, 10) for i in range(3)]
        out = self.merge(_gj(*[({"id": b, "usage": 411}, r) for b, r in zip("abc", ring)]),
                         _overture((_ring(0, 0, 10, 8), {"class": "garage"}),        # 0.8
                                   (_ring(30, 0, 10, 5), {"class": "garage", "name": "n"}),     # 0.5
                                   (_ring(60, 0, 14, 14), {"class": "greenhouse"})))  # 1.96
        self.assertEqual([self.row(out, b)["class"] for b in "abc"], ["garage", "house", "house"])
        self.assertEqual(self.row(out, "b")["name"], "n")

    def test_roof_and_materials_only_where_plateau_has_none(self):
        ring = [_ring(30 * i, 0, 10, 10) for i in range(2)]
        theirs = {"roof_shape": "hipped", "roof_height": 3.0, "roof_direction": 90.0, "roof_orientation": "across",
                  "roof_material": "roof_tiles", "roof_color": "#aa0000", "facade_material": "brick",
                  "facade_color": "#bb0000"}
        out = self.merge(_gj(({"id": "a"}, ring[0]),
                             ({"id": "b", "roof_shape": "gabled", "roof_height": 2.0, "roof_color": "#112233",
                               "facade_color": "#445566"}, ring[1])),
                         _overture((ring[0], theirs), (ring[1], theirs)))
        a, b = self.row(out, "a"), self.row(out, "b")
        self.assertEqual({k: a[k] for k in theirs}, theirs)
        self.assertEqual((b["roof_shape"], b["roof_height"], b["roof_orientation"], b["roof_color"],
                          b["facade_color"], b["facade_material"], b["roof_material"]),
                         ("gabled", 2.0, "", "#112233", "#445566", "brick", "roof_tiles"))
        self.assertTrue(np.isnan(b["roof_direction"]))


# every column a PLATEAU building had before the attribute rules, for a building with no roof, colour or floors
_OLD_TEXT = {"subtype": "building", "class": "", "name": "", "src_dataset": "PLATEAU", "src_record": "a",
             "roof_shape": "", "roof_orientation": "", "roof_material": "", "roof_color": "", "facade_material": "",
             "facade_color": "", "height_src": "PLATEAU"}


class SwitchTest(_MergeCase):
    def _merged(self):
        ring = _ring(0, 0, 10, 10)
        return self.merge(_gj(({"id": "a", "height": 7.0, "usage": 411, "structure": 601, "year": 1990}, ring)),
                          _overture((ring, {"class": "school", "name": "n", "roof_shape": "flat"})))

    def test_all_off_as_before(self):
        self.switch(USAGE_ON=False, INHERIT_ON=False, ROOFS_ON=False, SURVEYED_ON=False, STORES_ON=False,
                    YEARS_ON=False)
        out = self._merged()
        self.assertEqual(set(out.attrs), set(plateau_layer._TEXT) | set(plateau_layer._FLOAT)
                         | set(plateau_layer._FLAG))
        r = self.row(out, "a")
        self.assertEqual({k: r[k] for k in _OLD_TEXT}, _OLD_TEXT)
        self.assertEqual(r["height"], 7.0)
        self.assertTrue(all(np.isnan(r[k]) for k in plateau_layer._FLOAT if k != "height"))
        self.assertFalse(any(r[k] for k in plateau_layer._FLAG))

    def test_one_at_a_time(self):
        self.switch(USAGE_ON=False, INHERIT_ON=True, ROOFS_ON=False)
        r = self.row(self._merged(), "a")
        self.assertEqual((r["class"], r["name"]), ("school", "n"))
        self.switch(USAGE_ON=True, INHERIT_ON=False)
        r = self.row(self._merged(), "a")
        self.assertEqual((r["class"], r["subtype"], r["name"], r["roof_shape"]), ("house", "residential", "", ""))
        self.switch(USAGE_ON=False, INHERIT_ON=False, ROOFS_ON=True)
        r = self.row(self._merged(), "a")
        self.assertEqual((r["class"], r["subtype"], r["name"]), ("", "building", ""))
        self.assertIn(r["roof_shape"], ("flat", "gabled", "hipped"))

    def test_rules_key_follows_the_switches(self):
        keys = set()
        for u in (True, False):
            for i in (True, False):
                for r in (True, False):
                    self.switch(USAGE_ON=u, INHERIT_ON=i, ROOFS_ON=r)
                    keys.add(plateau_layer.rules_key())
        self.assertEqual(len(keys), 8)


class YearTest(_MergeCase):
    def _merged(self):
        return self.merge(_gj(({"id": "a", "year": 1975, "num_floors": 5}, _ring(0, 0, 20, 10)),
                              ({"id": "b", "year": 1925, "num_floors": 5}, _ring(40, 0, 20, 10)),
                              ({"id": "c", "num_floors": 5}, _ring(80, 0, 20, 10)),
                              ({"id": "house", "year": 1975, "height": 7.0}, _ring(120, 0, 10, 10)),
                              ({"id": "tall", "year": 1975, "height": 30.0}, _ring(160, 0, 20, 10))), None)

    def test_years_of_blocks_from_1930_go_to_the_era_rules(self):
        out = self._merged()
        self.assertEqual(self.row(out, "a")["_era_year"], 1975.0)
        self.assertTrue(np.isnan(self.row(out, "b")["_era_year"]))
        self.assertEqual(self.row(out, "b")["_year"], 1925.0)
        self.assertTrue(np.isnan(self.row(out, "c")["_era_year"]))
        self.assertTrue(np.isnan(self.row(out, "house")["_era_year"]))
        self.assertEqual(self.row(out, "tall")["_era_year"], 1975.0)

    def test_switched_off(self):
        was, key = plateau_layer.YEARS_ON, plateau_layer.rules_key()
        self.addCleanup(setattr, plateau_layer, "YEARS_ON", was)
        plateau_layer.YEARS_ON = False
        self.assertNotIn("_era_year", self._merged().attrs)
        self.assertNotEqual(plateau_layer.rules_key(), key)


class DetailedTest(_MergeCase):
    """Overture buildings that stay: those PLATEAU has nothing for, and those mapped in parts."""

    def _with_parts(self, *buildings):
        f = _overture(*buildings)
        f.attrs["has_parts"] = np.array([bool(a.get("has_parts")) for _, a in buildings])
        return f

    def test_beside_an_l_shaped_block(self):
        block = [[LON + x * _DLON, LAT + y * _DLAT] for x, y in
                 ((0, 0), (60, 0), (60, 10), (10, 10), (10, 60), (0, 60), (0, 0))]
        there = _overture((_ring(25, 25, 20, 20), {"name": "in the corner"}), (_ring(2, 2, 6, 40), {"name": "on it"}))
        out = self.merge(_gj(({"id": "a", "usage": 402}, block)), there)
        self.assertEqual([str(i) for i in out.ids], ["o00000", "~a"])
        self.switch(INHERIT_ON=False)
        self.assertEqual([str(i) for i in self.merge(_gj(({"id": "a"}, block)), there).ids], ["~a"])

    def test_parts_stay_where_plateau_has_one_outline(self):
        there = self._with_parts((_ring(0, 0, 20, 20), {"has_parts": True, "name": "n"}))
        out = self.merge(_gj(({"id": "a", "height": 28.0, "usage": 412, "structure": 603}, _ring(0, 0, 20, 19)),
                             ({"id": "b"}, _ring(50, 0, 9, 9))), there)
        self.assertEqual([str(i) for i in out.ids], ["o00000", "~b"])
        self.assertEqual((str(out.attrs["class"][0]), float(out.attrs["height"][0])), ("apartments", 28.0))
        self.assertTrue(np.isnan(there.attrs["height"][0]))         # (the Overture layer itself untouched)
        only = self.merge(_gj(({"id": "a", "height": 28.0}, _ring(0, 0, 20, 19))), there)
        self.assertEqual([str(i) for i in only.ids], ["o00000"])

    def test_plateau_stays_where_it_has_the_parts(self):
        there = self._with_parts((_ring(0, 0, 20, 20), {"has_parts": True}))
        two = self.merge(_gj(({"id": "a"}, _ring(0, 0, 14, 20)), ({"id": "b"}, _ring(14, 0, 6, 20))), there)
        self.assertEqual([str(i) for i in two.ids], ["~a", "~b"])
        own = self.merge(_gj(({"id": "a", "parts": [{"c": _ring(0, 0, 9, 20), "h": 9.0}]}, _ring(0, 0, 20, 20))), there)
        self.assertEqual([str(i) for i in own.ids], ["~a"])

    def test_a_dome_on_its_own_outline(self):
        there = self._with_parts((_ring(0, 0, 200, 200), {"has_parts": True, "roof_shape": "dome", "roof_height": 41.0,
                                                          "class": "stadium"}))
        out = self.merge(_gj(({"id": "a", "height": 84.8}, _ring(-20, -20, 260, 240))), there)
        self.assertEqual([str(i) for i in out.ids], ["~a"])
        r = self.row(out, "a")
        self.assertEqual((r["class"], r["roof_shape"], r["roof_height"]), ("stadium", "dome", 41.0))
        x0, y0, x1, y1 = out.localize(_FRAME).boxes(_FRAME)[0]
        self.assertAlmostEqual(float(x1 - x0), 200.0, delta=1.0)
        import buildings
        t = np.linspace(0, 2 * np.pi, 41)[:-1]
        ring = np.stack([108 * np.cos(t), 108 * np.sin(t)], 1)
        at = {"class": "stadium", "height": 84.0, "roof_shape": "dome", "roof_height": 41.0}
        self.assertEqual(buildings.plan(ring, dict(at, height_src="PLATEAU"), lat=33.6, lon=130.4).roof, "dome")
        self.assertEqual(buildings.plan(ring, dict(at, height_src="OpenStreetMap"), lat=33.6, lon=130.4).roof, "flat")


class RoofShapeTest(_MergeCase):
    def test_shares_of_the_wooden_house_and_the_same_every_time(self):
        gj = _gj(*[({"id": f"bldg_{i:04d}", "structure": 601, "usage": 411},
                    _ring(20 * (i % 50), 20 * (i // 50), 10, 10)) for i in range(2000)])
        shapes = [str(s) for s in self.merge(gj, None).attrs["roof_shape"]]
        flat = shapes.count("flat")
        self.assertAlmostEqual(flat / 2000, 0.12, delta=0.03)
        self.assertAlmostEqual(shapes.count("hipped") / (2000 - flat), 0.25, delta=0.04)
        self.assertEqual(shapes.count("flat") + shapes.count("hipped") + shapes.count("gabled"), 2000)
        self.assertEqual([str(s) for s in self.merge(gj, None).attrs["roof_shape"]], shapes)

    def test_a_wooden_shop_has_a_pitched_roof_too(self):
        gj = _gj(*[({"id": f"bldg_{i:04d}", "structure": 601, "usage": 402},
                    _ring(20 * (i % 50), 20 * (i // 50), 10, 10)) for i in range(1000)])
        out = self.merge(gj, None)
        self.assertEqual({str(c) for c in out.attrs["class"]}, {"retail"})
        self.assertAlmostEqual([str(s) for s in out.attrs["roof_shape"]].count("flat") / 1000, 0.12, delta=0.04)

    def test_taller_buildings_are_mostly_flat(self):
        for props, want in (({"structure": 603, "num_floors": 8}, 0.95), ({"structure": 603, "height": 26.0}, 0.95),
                            ({"structure": 603, "num_floors": 3}, 0.88), ({"structure": 603, "num_floors": 2}, 0.57),
                            ({"structure": 601, "num_floors": 3}, 0.12)):
            gj = _gj(*[({"id": f"bldg_{i:04d}", **props}, _ring(20 * (i % 50), 20 * (i // 50), 10, 10))
                       for i in range(1000)])
            shapes = [str(s) for s in self.merge(gj, None).attrs["roof_shape"]]
            self.assertAlmostEqual(shapes.count("flat") / 1000, want, delta=0.05, msg=str(props))

    def test_left_alone(self):
        wood = {"structure": 601, "usage": 411}
        cases = {"lod2": ({**wood, "roof_shape": "skillion"}, (10, 10)), "rise": ({**wood, "roof_height": 2.0}, (10, 10)),
                 "parts": ({**wood, "parts": [{"c": _ring(0, 0, 5, 5), "h": 3.0}]}, (10, 10)),
                 "works": ({"structure": 604, "usage": 441}, (10, 10)), "small": (wood, (6, 6)),
                 "large": (wood, (25, 25)), "long": (wood, (110, 5)), "unknown": ({"usage": 411}, (10, 10))}
        out = self.merge(_gj(*[({"id": k, **p}, _ring(150 * i, 0, *size))
                               for i, (k, (p, size)) in enumerate(cases.items())]), None)
        for k in cases:
            self.assertEqual(self.row(out, k)["roof_shape"], "skillion" if k == "lod2" else "", k)

    def test_a_roof_from_overture_stays(self):
        ring = _ring(0, 0, 10, 10)
        out = self.merge(_gj(({"id": "a", "structure": 601}, ring)), _overture((ring, {"roof_shape": "pyramidal"})))
        self.assertEqual(self.row(out, "a")["roof_shape"], "pyramidal")


if __name__ == "__main__":
    unittest.main()
