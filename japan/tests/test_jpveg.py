"""jpveg: the Ministry of the Environment's grass polygons put over WorldCover (jpveg.py), and their converter
(jpveg_converter.py): WKB reading, the pixel grid shared with maprasters.worldcover, holes, and the override rule."""
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))

import jpveg  # noqa: E402
import jpveg_converter as conv  # noqa: E402
import mapcells  # noqa: E402
import maprasters  # noqa: E402


def wkb_polygon(rings, order="<", dim=2, code=3):
    b = struct.pack(order + "BI", 1 if order == "<" else 0, code) + struct.pack(order + "I", len(rings))
    for r in rings:
        b += struct.pack(order + "I", len(r))
        for p in r:
            b += struct.pack(order + "d" * dim, *(list(p) + [0.0] * (dim - 2)))
    return b


def square(lon, lat, d):
    return [(lon, lat), (lon + d, lat), (lon + d, lat + d), (lon, lat + d), (lon, lat)]


class TestGrid(unittest.TestCase):
    def test_window_is_the_rasters(self):
        for k in (mapcells.CellKey(14, 14156, 6598), mapcells.CellKey(14, 14544, 6451)):
            self.assertEqual(conv.worldcover_window(k.bounds()), maprasters.worldcover_window(k.bounds()))
            self.assertEqual(conv.cell_bounds(k.x, k.y), k.bounds())

    def test_cell_of(self):
        k = mapcells.cell_of(33.01041, 131.0565)
        self.assertEqual(conv.cell_of(33.01041, 131.0565), (k.x, k.y))

    def test_meshes(self):
        self.assertEqual(conv.meshes_of((33.0104, 131.0565, 33.0104, 131.0565)), ["493140"])
        # (33.0-33.2 N is 2.4 meshes of 5 minutes: three rows; 131.0-131.3 E is 2.4 of 7.5 minutes: three columns)
        self.assertEqual(len(conv.meshes_of((33.0, 131.0, 33.2, 131.3))), 9)


class TestWkb(unittest.TestCase):
    def test_polygon_with_hole(self):
        outer, hole = square(131.0, 33.0, 0.01), square(131.003, 33.003, 0.002)
        polys = conv.parse_wkb(wkb_polygon([outer, hole]))
        self.assertEqual(len(polys), 1)
        self.assertEqual(polys[0][0].shape, (5, 2))
        self.assertEqual(len(polys[0][1]), 1)
        self.assertAlmostEqual(polys[0][0][2][0], 131.01)

    def test_big_endian_and_z(self):
        polys = conv.parse_wkb(wkb_polygon([square(131.0, 33.0, 0.01)], order=">", dim=3, code=1003))
        self.assertEqual(polys[0][0].shape, (5, 2))
        self.assertAlmostEqual(polys[0][0][1][1], 33.0)

    def test_multipolygon(self):
        a, b = wkb_polygon([square(131.0, 33.0, 0.01)]), wkb_polygon([square(131.1, 33.1, 0.01)])
        multi = struct.pack("<BII", 1, 6, 2) + a + b
        self.assertEqual(len(conv.parse_wkb(multi)), 2)

    def test_other_geometry_refused(self):
        with self.assertRaises(ValueError):
            conv.parse_wkb(struct.pack("<BIdd", 1, 1, 131.0, 33.0))


class TestPaint(unittest.TestCase):
    def setUp(self):
        self.k = mapcells.cell_of(33.01041, 131.0565)
        b = self.k.bounds()
        self.c0, self.r0, self.c1, self.r1 = maprasters.worldcover_window(b)
        self.b = b

    def test_fills_inside_only(self):
        lon0, lat0, lon1, lat1 = self.b
        cx, cy = (lon0 + lon1) / 2, (lat0 + lat1) / 2
        d = 0.004
        canv = {}
        conv.paint(canv, [(np.array(square(cx, cy, d)), [])])
        mask = canv[(self.k.x, self.k.y)]
        self.assertEqual(mask.shape, (self.r1 - self.r0, self.c1 - self.c0))
        n = round(d * conv.PPD)                                     # 48 px a side
        self.assertTrue(abs(int(mask.sum()) - n * n) <= 4 * n)      # (edge pixels: within a pixel ring)
        # a pixel well inside is set, one well outside is not
        col = int((cx + d / 2 + 180.0) * conv.PPD) - self.c0
        row = int((90.0 - (cy + d / 2)) * conv.PPD) - self.r0
        self.assertEqual(mask[row, col], 1)
        self.assertEqual(mask[row, col + n], 0)

    def test_hole_clears_only_its_own_polygon(self):
        lon0, lat0, lon1, lat1 = self.b
        cx, cy = (lon0 + lon1) / 2, (lat0 + lat1) / 2
        big = np.array(square(cx, cy, 0.006))
        hole = np.array(square(cx + 0.002, cy + 0.002, 0.002))
        inner = np.array(square(cx + 0.0025, cy + 0.0025, 0.001))      # another grass polygon, in the hole
        canv = {}
        conv.paint(canv, [(big, [hole]), (inner, [])])
        mask = canv[(self.k.x, self.k.y)]
        col = int((cx + 0.003 + 180.0) * conv.PPD) - self.c0
        row = int((90.0 - (cy + 0.003)) * conv.PPD) - self.r0
        self.assertEqual(mask[row, col], 1)                             # inner polygon survives the hole
        col2 = int((cx + 0.0021 + 180.0) * conv.PPD) - self.c0
        row2 = int((90.0 - (cy + 0.0021)) * conv.PPD) - self.r0
        self.assertEqual(mask[row2, col2], 0)                           # the hole is empty where nothing else is

    def test_spans_cells(self):
        lon0, lat0, lon1, lat1 = self.b
        canv = {}
        conv.paint(canv, [(np.array(square(lon1 - 0.001, lat0 + 0.002, 0.003)), [])])
        self.assertEqual(set(canv), {(self.k.x, self.k.y), (self.k.x + 1, self.k.y)})


class TestOverlay(unittest.TestCase):
    def test_combine_rule(self):
        wc = np.array([[0, 10, 20, 30, 40, 50, 60, 80, 90]], np.uint8)
        mask = np.ones_like(wc)
        got = jpveg.combine(wc, mask)
        self.assertEqual(got.tolist(), [[30, 10, 30, 30, 30, 50, 30, 80, 90]])
        self.assertEqual(wc[0, 4], 40)                                  # (the input is not changed)

    def test_combine_nothing(self):
        wc = np.array([[10, 40]], np.uint8)
        self.assertIs(jpveg.combine(wc, np.zeros_like(wc)), wc)

    def test_apply(self):
        k = mapcells.CellKey(14, 1, 1)
        wc = np.full((4, 5), 40, np.uint8)
        r = maprasters.Raster(wc, "EPSG:4326", 0.0, 0.0, 1e-4, 1e-4, 0, [])
        mask = np.zeros((4, 5), np.uint8)
        mask[1:3, 1:4] = 1
        old = jpveg.VERSION, jpveg.load_mask
        try:
            jpveg.VERSION = 1
            jpveg.load_mask = lambda key: mask
            out = jpveg.apply(k, r)
            self.assertEqual(int((out.data == 30).sum()), 6)
            self.assertEqual(int((r.data == 30).sum()), 0)              # the cached raster is left alone
            self.assertEqual((out.crs, out.x0, out.y0, out.dx, out.dy), (r.crs, r.x0, r.y0, r.dx, r.dy))
            jpveg.load_mask = lambda key: np.ones((2, 2), np.uint8)     # another grid: left out
            self.assertIs(jpveg.apply(k, r), r)
            jpveg.load_mask = lambda key: None
            self.assertIs(jpveg.apply(k, r), r)
        finally:
            jpveg.VERSION, jpveg.load_mask = old

    def test_legend(self):
        f = conv._legend_filter()
        self.assertIn("dai_c as integer) = 25", f)
        self.assertIn("in (2)", f)          # 56: only 牧草地


if __name__ == "__main__":
    unittest.main()
