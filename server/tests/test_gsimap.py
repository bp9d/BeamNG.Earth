"""GSI Japan's tiles on the world map (japan/gsimap.py, maptiles.py's hooks): which tiles are Japan's, "sat" from GSI's
seamless photo (its parent where the deepest zoom has none, the usual sources where GSI has none or fails), "map" from
GSI's standard map, nothing changed outside Japan, the map credit, and the one-time sweep of Japan's old tile files.
No network: a fake imagery object."""
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))          # server/
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "japan"))  # japan/
import gsidem  # noqa: E402
import gsimap  # noqa: E402
import imagery  # noqa: E402
import japanmods  # noqa: E402
import maptiles  # noqa: E402

S = imagery.SOURCES


def tile_of(lat, lon, z):
    import math
    n = 2 ** z
    return z, int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


FUKUOKA = (33.59, 130.40)
BUSAN = (35.10, 129.04)
PARIS = (48.86, 2.35)


class FakeImagery:
    """.chain / .tiles / .raw: the chain's EOX a flat red 140; GSI's photo ("japan") red 30 at the zooms in `gsi_z`,
    a 404 elsewhere; GSI's map ("gsistd") a paletted PNG; EOX's map a JPEG; `fail`: sources that raise."""

    def __init__(self, gsi_z=(13, 14, 15, 16, 17), fail=(), std_missing=False):
        self.chain = tuple(S[n] for n in imagery.DEFAULT_CHAIN)
        self.gsi_z, self.fail, self.std_missing = set(gsi_z), set(fail), std_missing
        self.calls = []

    def tiles(self, keys, kind="demand"):
        out = {}
        for k in keys:
            src, z, x, y = k
            self.calls.append((src.name, z, x, y))
            if src.name not in ("eox2023", "eox2016"):
                out[k] = None
                continue
            a = np.zeros((256, 256, 3), np.uint8)
            a[..., 0] = 140
            a[..., 1] = np.arange(256, dtype=np.uint8)[:, None]
            out[k] = imagery.as_tile(a)
        return out

    def raw(self, src, z, x, y, kind="demand"):
        self.calls.append((src.name, z, x, y))
        if src.name in self.fail:
            raise imagery.ImageryError("down")
        buf = io.BytesIO()
        if src.name == "japan":
            if z not in self.gsi_z:
                return None
            a = np.zeros((256, 256, 3), np.uint8)
            a[..., 0] = 30
            Image.fromarray(a).save(buf, "JPEG")
        elif src.name == "gsistd":
            if self.std_missing:
                return None
            Image.new("P", (256, 256), 5).save(buf, "PNG")
        else:
            a = np.full((256, 256, 3), 200, np.uint8)
            Image.fromarray(a).save(buf, "JPEG")
        return buf.getvalue()

    def attribution(self):
        return "Imagery: fake"


def red(data):
    return int(np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))[..., 0].mean())


@unittest.skipIf(gsidem._coverage() is None, "no japan/gsi_coverage.npz")
class GsiMapTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(japanmods, "gsimap", lambda: gsimap)
        p.start()
        self.addCleanup(p.stop)

    def test_covers_japan_only(self):
        self.assertTrue(gsimap.covers(*tile_of(*FUKUOKA, 15)))
        self.assertTrue(gsimap.covers(*tile_of(*FUKUOKA, 12)))
        self.assertFalse(gsimap.covers(*tile_of(*FUKUOKA, 11)))       # coarser: EOX's everywhere
        self.assertFalse(gsimap.covers(*tile_of(*BUSAN, 15)))         # in the BBox, not Japan
        self.assertFalse(gsimap.covers(*tile_of(*PARIS, 15)))

    def test_sat_from_gsi_in_japan(self):
        im = FakeImagery()
        r = maptiles.MapTiles(im).tile(*tile_of(*FUKUOKA, 15))
        self.assertEqual(r[1:], ("japan", True, None))
        self.assertLess(red(r[0]), 60)

    def test_sat_parent_where_deepest_has_none(self):
        top = min(18, S["japan"].max_zoom)      # (17 upstream, 18 with japan/imagery)
        im = FakeImagery(gsi_z=range(13, top))
        z, x, y = tile_of(*FUKUOKA, 18)
        r = maptiles.MapTiles(im).tile(z, x, y)
        self.assertEqual(r[1], "japan")
        self.assertIn(("japan", top - 1, x >> (z - top + 1), y >> (z - top + 1)), im.calls)

    def test_sat_falls_through_without_gsi(self):
        r = maptiles.MapTiles(FakeImagery(gsi_z=())).tile(*tile_of(*FUKUOKA, 15))
        self.assertTrue(r[1].startswith("eox") and r[2])              # a 404: EOX's, for good

    def test_sat_stand_in_when_gsi_fails(self):
        r = maptiles.MapTiles(FakeImagery(fail={"japan"})).tile(*tile_of(*FUKUOKA, 15))
        self.assertTrue(r[1].startswith("eox"))
        self.assertFalse(r[2])                                        # built again later

    def test_outside_japan_unchanged(self):
        for where in (BUSAN, PARIS):
            im = FakeImagery()
            mt = maptiles.MapTiles(im)
            mt.tile(*tile_of(*where, 15))
            mt.layer_tile("map", *tile_of(*where, 15))
            self.assertFalse([c for c in im.calls if c[0] in ("japan", "gsistd")], where)

    def test_map_from_gsi_std(self):
        im = FakeImagery()
        z, x, y = tile_of(*FUKUOKA, 16)
        data, final, _ = maptiles.MapTiles(im).layer_tile("map", z, x, y)
        self.assertTrue(final)
        self.assertEqual(Image.open(io.BytesIO(data)).format, "JPEG")
        self.assertIn(("gsistd", z, x, y), im.calls)
        self.assertNotIn("eoxmap", [c[0] for c in im.calls])

    def test_map_eox_where_gsi_has_none(self):
        im = FakeImagery(std_missing=True)
        maptiles.MapTiles(im).layer_tile("map", *tile_of(*FUKUOKA, 16))
        self.assertIn("eoxmap", [c[0] for c in im.calls])

    def test_map_failure_raises(self):
        with self.assertRaises(imagery.ImageryError):
            maptiles.MapTiles(FakeImagery(fail={"gsistd"})).layer_tile("map", *tile_of(*FUKUOKA, 16))

    def test_map_credits(self):
        (c,) = maptiles.map_credits()
        self.assertEqual(c[0], gsimap.STD_CREDIT)
        self.assertEqual(c[5], "map")
        with mock.patch.object(japanmods, "gsimap", lambda: None):
            self.assertEqual(maptiles.map_credits(), [])

    def test_sweep_japan_once(self):
        with tempfile.TemporaryDirectory() as root:
            def put(*parts):
                p = os.path.join(root, *map(str, parts))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "wb").close()
                return p
            z, x, y = tile_of(*FUKUOKA, 15)
            pz, px, py = tile_of(*PARIS, 15)
            jp_sat, jp_prov, jp_map = put(z, x, f"{y}.jpg"), put("prov", z, x, f"{y}.jpg"), put("map", z, x, f"{y}.jpg")
            jp_labels = put("labels", z, x, f"{y}.png")
            jp_low = put(10, x >> 5, f"{y >> 5}.jpg")
            paris = put(pz, px, f"{py}.jpg")
            n = maptiles.sweep_japan(root, time.time() + 10, gap_s=0)
            self.assertEqual(n, 3)
            for p in (jp_sat, jp_prov, jp_map):
                self.assertFalse(os.path.exists(p))
            for p in (jp_labels, jp_low, paris):
                self.assertTrue(os.path.exists(p))
            put(z, x, f"{y}.jpg")
            self.assertEqual(maptiles.sweep_japan(root, time.time() + 10, gap_s=0), 0)     # once per VERSION
            with mock.patch.object(gsimap, "VERSION", gsimap.VERSION + 1):
                self.assertEqual(maptiles.sweep_japan(root, time.time() + 10, gap_s=0), 1)

    def test_sweep_keeps_new_files_and_needs_the_module(self):
        with tempfile.TemporaryDirectory() as root:
            z, x, y = tile_of(*FUKUOKA, 15)
            p = os.path.join(root, str(z), str(x), f"{y}.jpg")
            os.makedirs(os.path.dirname(p))
            open(p, "wb").close()
            with mock.patch.object(japanmods, "gsimap", lambda: None):
                self.assertEqual(maptiles.sweep_japan(root, time.time() + 10, gap_s=0), 0)
            self.assertFalse(os.path.exists(os.path.join(root, maptiles.JAPAN_FILE)))
            self.assertEqual(maptiles.sweep_japan(root, time.time() - 3600, gap_s=0), 0)   # written this session
            self.assertTrue(os.path.exists(p))


if __name__ == "__main__":
    unittest.main()
