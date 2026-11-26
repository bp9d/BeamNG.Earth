"""Japan's road lighting posts: citylamps' JP group where gsidem.in_japan (every pole mode), the European choice and the
off mode elsewhere unchanged, and japan/build_jp_lamps.py's post under the lens point the lamp rows share."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))
sys.path.insert(0, str(ROOT / "tools"))

import citylamps  # noqa: E402
import geodesy  # noqa: E402
import poleprofiles as pp  # noqa: E402

ROW = ["streetlight", 0.0, 0.0, 0.0, 90.0, 1.0, 9.0, 0.0]


def lamp_at(lat, lon, profile=None):
    return citylamps.localize([list(ROW)], pp.lamp_country_selector(profile, geodesy.EnuFrame(lat, lon, 0.0)))[0][0]


class SelectorTest(unittest.TestCase):
    def test_japan_in_the_off_mode(self):
        for lat, lon in ((33.886, 130.882), (35.68, 139.76), (43.06, 141.35), (26.21, 127.68)):
            self.assertEqual(lamp_at(lat, lon), citylamps.G_JP, (lat, lon))

    def test_not_outside_japan(self):
        for lat, lon in ((37.56, 126.98), (33.0, 145.0), (40.71, -74.0)):
            self.assertEqual(lamp_at(lat, lon), "streetlight", (lat, lon))

    def test_no_frame_is_off(self):
        self.assertIsNone(pp.lamp_country_selector(None, None)(0.0, 0.0, 0.0))

    def test_japan_in_the_poles_mode(self):
        # (Europe's own choice in this mode is test_citylamps'; Japan is no European country, and gets its own)
        prof = pp.geographic_profile("poles")
        self.assertEqual(lamp_at(35.68, 139.76, prof), citylamps.G_JP)
        self.assertEqual(lamp_at(37.56, 126.98, prof), "streetlight")
        self.assertEqual(citylamps.group_for("JP", 0.0, 0.0), citylamps.G_JP)
        self.assertIn(citylamps.group_for("DE", 0.0, 0.0), citylamps.GROUPS)

    def test_tables(self):
        import furniture
        self.assertIn(citylamps.G_JP, citylamps.ALL_GROUPS)
        self.assertNotIn(citylamps.G_JP, citylamps.GROUPS)
        self.assertEqual(furniture.LAMP_HEADS[citylamps.G_JP], citylamps.HEAD)
        self.assertIn(citylamps.G_JP, furniture.COLLISION_BOXES)


class ModelTest(unittest.TestCase):
    def test_the_post_meets_the_lens_point(self):
        import build_jp_lamps as b
        m = b.lamp(0)
        heads = [m.p[i] for t in m.tri[b.HEAD] for i in t if m.p[i][2] > 5.0]     # (not the hand hole's cover)
        z_under = min(p[2] for p in heads)
        x_mid = (min(p[0] for p in heads) + max(p[0] for p in heads)) / 2
        self.assertAlmostEqual(z_under, citylamps.HEAD[2], places=2)
        self.assertAlmostEqual(x_mid, citylamps.HEAD[0], places=2)
        pts, _ = b.path(0)
        self.assertGreater(pts[-1][0], x_mid - b.HEAD_HALF[0] - 0.01)        # the arm reaches the luminaire
        top = max(p[2] for t in m.tri[b.POLE] for i in t for p in [m.p[i]])
        self.assertLess(top, b.H)                                           # under the catalog height


if __name__ == "__main__":
    unittest.main()
