"""GSI Japan elevation tiles (japan/gsidem.py): the signed 24-bit decode, the Japan BBox, the dem5a_png -> dem_png
fallback, the coverage mask (in_japan, cell_tags) and the interchange solver's region. No network: the decode and BBox
tests are synthetic, the fallback tests use a fake fetcher."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))          # server/
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "japan"))  # japan/
import gsidem  # noqa: E402
import netfetch  # noqa: E402

BASE = "https://cyberjapandata.gsi.go.jp/xyz"


def _png(rgb):
    """A 256x256 RGB PNG from a [256, 256, 3] uint8 array."""
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, "PNG")
    return buf.getvalue()


def _tile(r, g, b):
    """A 256x256 PNG whose every pixel is (r, g, b)."""
    rgb = np.zeros((256, 256, 3), np.uint8)
    rgb[..., 0], rgb[..., 1], rgb[..., 2] = r, g, b
    return _png(rgb)


class FakeFetcher:
    """A netfetch.Fetcher stand-in: url -> bytes, or None for a 404 (netfetch.NotFound)."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def register_chain(self, *a, **k):
        pass

    def miss_alive(self, path, url):
        return False

    def get(self, url, *, kind="demand", headers=None, lane=None):
        self.calls.append(url)
        if url in self.responses and self.responses[url] is not None:
            return SimpleNamespace(body=self.responses[url])
        raise netfetch.NotFound(url)


class DecodeTest(unittest.TestCase):
    def test_positive_height(self):
        # x = 2^16 R + 2^8 G + B; x < 2^23 -> h = x * 0.01.  100.0 m -> x = 10000 -> (0, 39, 16)
        h, ok = gsidem._decode(_tile(0, 39, 16))
        self.assertTrue(ok.all())
        self.assertAlmostEqual(float(h[0, 0]), 100.0, places=1)

    def test_nodata(self):
        # (128, 0, 0) -> x = 2^23 -> NA
        h, ok = gsidem._decode(_tile(128, 0, 0))
        self.assertFalse(ok.any())

    def test_negative_height(self):
        # x > 2^23 -> h = (x - 2^24) * 0.01.  -50.0 m -> x = 2^24 - 5000 = 16772216 -> (255, 236, 120)
        h, ok = gsidem._decode(_tile(255, 236, 120))
        self.assertTrue(ok.all())
        self.assertAlmostEqual(float(h[0, 0]), -50.0, places=1)


class CoversTest(unittest.TestCase):
    def test_japan_inside(self):
        self.assertTrue(gsidem.covers(14, 14126, 6567))     # Fukuoka
        self.assertTrue(gsidem.covers(14, 14547, 6463))     # Tokyo

    def test_outside(self):
        self.assertFalse(gsidem.covers(5, 10, 10))          # the Atlantic


class FallbackTest(unittest.TestCase):
    def test_dem5a_then_dem_png(self):
        # dem5a_png 404, dem_png valid: the tile comes from dem_png
        fetcher = FakeFetcher({
            f"{BASE}/dem5a_png/14/14126/6567.png": None,
            f"{BASE}/dem_png/14/14126/6567.png": _tile(0, 39, 16),
        })
        with tempfile.TemporaryDirectory() as d:
            g = gsidem.GsiDem(d, fetcher)
            got = g.tile(14, 14126, 6567)
        self.assertIsNotNone(got)
        h, ok = got
        self.assertTrue(ok.all())
        self.assertAlmostEqual(float(h[0, 0]), 100.0, places=1)
        self.assertIn(f"{BASE}/dem5a_png/14/14126/6567.png", fetcher.calls)
        self.assertIn(f"{BASE}/dem_png/14/14126/6567.png", fetcher.calls)

    def test_dem5a_serves(self):
        # dem5a_png valid: dem_png is not asked
        fetcher = FakeFetcher({f"{BASE}/dem5a_png/14/14126/6567.png": _tile(0, 39, 16)})
        with tempfile.TemporaryDirectory() as d:
            g = gsidem.GsiDem(d, fetcher)
            got = g.tile(14, 14126, 6567)
        self.assertIsNotNone(got)
        self.assertNotIn(f"{BASE}/dem_png/14/14126/6567.png", fetcher.calls)

    def test_none_where_no_data(self):
        # both services 404: tile is None (the caller keeps Mapterhorn)
        fetcher = FakeFetcher({
            f"{BASE}/dem5a_png/14/14126/6567.png": None,
            f"{BASE}/dem_png/14/14126/6567.png": None,
        })
        with tempfile.TemporaryDirectory() as d:
            g = gsidem.GsiDem(d, fetcher)
            got = g.tile(14, 14126, 6567)
        self.assertIsNone(got)

    def test_failure_raises_not_fallback(self):
        """A failed dem5a_png read raises (dem._japan: Mapterhorn for this run, not mirrored): dem_png is not asked in
        its stead, which would be kept as if it were the best there is."""
        class Failing(FakeFetcher):
            def get(self, url, **k):
                self.calls.append(url)
                raise netfetch.FetchError(url)
        fetcher = Failing({})
        with tempfile.TemporaryDirectory() as d:
            g = gsidem.GsiDem(d, fetcher)
            with self.assertRaises(netfetch.FetchError):
                g.tile(14, 14126, 6567)
        self.assertNotIn(f"{BASE}/dem_png/14/14126/6567.png", fetcher.calls)


# (lat, lon): Japan's main islands and outlying ones; GSI's box holds Korea and the Russian Far East too
JAPAN = {"Tokyo": (35.68, 139.76), "Fukuoka": (33.59, 130.40), "Okagaki": (33.82544, 130.60710),
         "Sapporo": (43.06, 141.35), "Naha": (26.21, 127.68), "Tsushima": (34.20, 129.29), "Ishigaki": (24.34, 124.16),
         "Chichijima": (27.09, 142.19)}
NOT_JAPAN = {"Busan": (35.10, 129.04), "Seoul": (37.57, 126.98), "Pyongyang": (39.03, 125.75),
             "Vladivostok": (43.12, 131.89), "Jeju": (33.50, 126.53), "London": (51.5, -0.12)}


class InJapanTest(unittest.TestCase):
    def test_japan(self):
        for name, (la, lo) in JAPAN.items():
            self.assertTrue(gsidem.in_japan(la, lo), name)

    def test_not_japan_inside_the_box(self):
        for name, (la, lo) in NOT_JAPAN.items():
            self.assertFalse(gsidem.in_japan(la, lo), name)

    def test_cell_tags(self):
        """A Japanese cell's plans carry the tag, a Korean one inside GSI's box none (upstream's keys)."""
        import mapcells
        tags = gsidem.cell_tags(mapcells.cell_of(*JAPAN["Fukuoka"]))
        self.assertEqual(len(tags), 1)
        self.assertTrue(tags[0].startswith(f"gsi{gsidem.VERSION}x"))
        self.assertEqual(gsidem.cell_tags(mapcells.cell_of(*NOT_JAPAN["Busan"])), ())


class CrossingsRegionTest(unittest.TestCase):
    def test_solver_on_in_japan_only(self):
        """With BNE_INTERCHANGE unset the interchange solver is on where GSI's DTM is used, nowhere else."""
        import crossings
        if crossings.ON or crossings.OFF:
            self.skipTest("BNE_INTERCHANGE set")
        for name, (la, lo) in JAPAN.items():
            self.assertTrue(crossings.on_at(la, lo), name)
        for name, (la, lo) in NOT_JAPAN.items():
            self.assertFalse(crossings.on_at(la, lo), name)


if __name__ == "__main__":
    unittest.main()