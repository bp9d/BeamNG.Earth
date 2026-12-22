"""Japan's signal (poleprofiles.japan_signals, japan/build_jp_props.py) and monorail viaduct (japan/monorail.py)."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))
sys.path.insert(0, str(ROOT / "tools"))

import geodesy  # noqa: E402
import monorail  # noqa: E402
import poleprofiles as pp  # noqa: E402


class SignalTest(unittest.TestCase):
    ROWS = [["signal_left", 0, 0, 0, 90, 1, 9.4, 0], ["signal", 0, 0, 0, 90, 1, 9.4, 0], ["stop", 0, 0, 0, 0, 1, 3, 0]]

    def test_in_japan(self):
        got = pp.japan_signals([list(r) for r in self.ROWS], geodesy.EnuFrame(33.88, 130.88, 0.0))
        self.assertEqual([r[0] for r in got], ["jp_signal", "jp_signal", "jp_stop"])
        self.assertEqual(got[0][1:], self.ROWS[0][1:])

    def test_elsewhere_and_without_a_frame(self):
        got = pp.japan_signals([list(r) for r in self.ROWS], geodesy.EnuFrame(37.56, 126.98, 0.0))
        self.assertEqual([r[0] for r in got], ["signal_left", "signal", "stop"])
        self.assertIs(pp.japan_signals(self.ROWS, None), self.ROWS)

    def test_model_faces_the_drivers(self):
        import build_jp_props as b
        m = b.signal(0)
        for mat in (b.GREEN, b.AMBER, b.RED):
            n = m.n[m.tri[mat][0][0]]
            self.assertLess(n[1], -0.99)                            # (-Y: toward the drivers, as the stock lenses)
        xs = {mat: np.mean([m.p[i][0] for t in m.tri[mat] for i in t]) for mat in (b.GREEN, b.AMBER, b.RED)}
        self.assertLess(xs[b.GREEN], xs[b.AMBER])                   # green at the kerb's end, red over the road
        self.assertLess(xs[b.AMBER], xs[b.RED])
        self.assertGreater(min(m.p[i][0] for t in m.tri[b.GREEN] for i in t), 1.0)     # out over the road (+X)


class StopSignTest(unittest.TestCase):
    def test_model(self):
        import build_jp_stop as b
        text = b.SVG.read_text(encoding="utf-8")
        im, tri, rim = b.texture(text, 64)
        self.assertEqual(len(tri), 3)
        self.assertGreater(rim, 10.0)
        (W, H), _, _ = b.parse(text)
        ol = b.outline(tri, rim)
        m = b.panel(ol, (W, H))
        face = m.tri[b.FACE]
        self.assertTrue(face)
        for t in face:
            self.assertLess(m.n[t[0]][1], -0.99)                   # (toward the drivers, as the stock sign)
            for i in t:
                self.assertTrue(0.0 <= m.uv[i][0] <= 1.0 and 0.0 <= m.uv[i][1] <= 1.0)
        xs = [m.p[i][0] for t in face for i in t]
        zs = [m.p[i][2] for t in face for i in t]
        self.assertAlmostEqual(max(xs) - min(xs), b.PLATE_W, places=3)
        self.assertAlmostEqual(max(zs), b.TOP, places=3)
        self.assertLess(max(zs), b.HEIGHT)
        # the inverted triangle: its point at the bottom, the left of the face on the left seen from -Y (not mirrored)
        lo = min(range(len(zs)), key=lambda k: zs[k])
        self.assertAlmostEqual(xs[lo], 0.0, delta=0.05)
        left = min(range(len(xs)), key=lambda k: xs[k])
        uv_left = [m.uv[i] for t in face for i in t][left]
        self.assertLess(uv_left[0], 0.1)

    def test_face_red_with_white_letters(self):
        import build_jp_stop as b
        im, _, _ = b.texture(b.SVG.read_text(encoding="utf-8"), 128)
        a = np.asarray(im).astype(int)
        self.assertGreater(a[64, 10, 0], 150)                        # (red at the left edge's middle)
        white = (a[..., 0] > 200) & (a[..., 1] > 200) & (a[..., 2] > 200)
        self.assertTrue(0.05 < white[30:80, 30:100].mean() < 0.6)   # (the letters)


class SpeedSignTest(unittest.TestCase):
    def test_numbers_blue_in_japan(self):
        import json
        import signstream
        import speedsigns
        import build_jp_stop as b
        mesh = (np.zeros((3, 3)), np.zeros((1, 3), int), np.zeros((3, 2)), list(speedsigns.MATERIALS), np.zeros(1, int))
        got = signstream._japan_letters(mesh)
        self.assertIn(b.LETTERS_BLUE, got[3])
        self.assertNotIn("bne_guide_letters_black", got[3])
        self.assertEqual(len(got[3]), len(speedsigns.MATERIALS))     # (the indices stay)
        mats = json.loads((b.OUT / "main.materials.json").read_text(encoding="utf-8"))
        self.assertEqual(mats[b.LETTERS_BLUE]["Stages"][0]["opacityMap"], b.LETTERS_OPACITY)
        stock = json.loads((ROOT / "mod/beamng_earth/levels/beamng_earth/art/shapes/beamngEarth/roadside/"
                                   "exit.materials.json").read_text(encoding="utf-8"))
        self.assertEqual(stock["bne_guide_letters_black"]["Stages"][0]["opacityMap"], b.LETTERS_OPACITY)  # (packaged)


class WhiteRailTest(unittest.TestCase):
    def test_japan_names(self):
        import guardrails as g
        rows = [[0, 0, 0, 0, 0, 1, 0.9, 0], [3, 0, 0, 0, 0, 1, 0.9, 0]]
        self.assertEqual(g.groups_for(rows), g.STOCK_GROUPS)
        self.assertIs(g.japan_rows(rows, "KR"), rows)
        jp = g.japan_rows(rows, "JP")
        names = g.groups_for(jp)
        self.assertEqual(len(names), len(g.STOCK_GROUPS))                    # (the rows' indices unchanged)
        self.assertEqual(names[:6], ("guardrail_jp", "guardrail_jp_start", "guardrail_jp_end", "guardrail_jp_back",
                                     "guardrail_jp_back_start", "guardrail_jp_back_end"))
        self.assertEqual(names[6:], g.STOCK_GROUPS[6:])
        self.assertEqual(list(jp), rows)
        import pickle
        self.assertTrue(pickle.loads(pickle.dumps(jp)).japan)                # (from the block workers)


class LitSignalTest(unittest.TestCase):
    def test_lenses_on_the_switchable_bands(self):
        import build_jp_props as b
        m = b.signal_lit(0)
        tris = m.tri[b.LIT]
        self.assertEqual(len(m.rgb), len(m.p))
        step = (b.HEAD_X[1] - b.HEAD_X[0]) / 3
        centres = [b.HEAD_X[0] + step * (k + 0.5) for k in range(3)]
        heads = [[], [], []]
        for t in tris:
            x = np.mean([m.p[i][0] for i in t])
            heads[int(np.argmin([abs(x - c) for c in centres]))].extend(m.uv[i][1] for i in t)
        self.assertTrue(all(heads))
        green, amber, red = heads                                   # (from the kerb out, as the static head)
        self.assertTrue(max(green) < 0.332 and 0.332 < min(amber) and max(amber) < 0.66 and min(red) > 0.66)
        for t in tris:                                              # (toward the drivers, as the static lenses)
            self.assertLess(m.n[t[0]][1], -0.99)


class AbandonedRailTest(unittest.TestCase):
    class Feats:
        def __init__(self, lon, lat, osm):
            self.attrs = {"subtype": np.array(["rail"]), "class": np.array(["unknown"]), "osm_railway": [osm],
                          "cx": np.array([lon]), "cy": np.array([lat])}
            self.rules = {}

        def __len__(self):          # (railways._drawn_cols reads the layer whole)
            return 1

    def test_lifted_in_japan_only(self):
        import railways
        self.assertIsNone(railways.drawn(self.Feats(130.4188, 33.5903, "abandoned"), 0))      # (Hakata: Fukuoka's trams)
        self.assertEqual(railways.drawn(self.Feats(130.4188, 33.5903, "disused"), 0), ("standard_gauge", 1))
        self.assertEqual(railways.drawn(self.Feats(-0.12, 51.5, "abandoned"), 0), ("standard_gauge", 2))


class MonorailTest(unittest.TestCase):
    def _flat(self, xy):
        return np.zeros(len(xy))

    def test_straight_line(self):
        xy = np.array([[0.0, 0.0], [100.0, 0.0]])
        rows = monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3))
        beams = [r for r in rows if r[0] == monorail.G_BEAM]
        piers = [r for r in rows if r[0] == monorail.G_PIER]
        self.assertEqual(len(beams), 10)
        self.assertEqual([r[1] for r in beams], [10.0 * k for k in range(10)])
        self.assertTrue(all(abs(r[3] - monorail.PIER_H) < 1e-6 and r[4] == 0.0 for r in beams))
        self.assertEqual([r[1] for r in piers], [15.0, 45.0, 75.0])
        self.assertTrue(all(r[3] == 0.0 and r[6] == monorail.PIER_H for r in piers))

    def test_tiles_share_the_pieces(self):
        xy = np.array([[0.0, 0.0], [60.0, 40.0], [140.0, 40.0]])
        whole = monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3))
        halves = (monorail.line_rows(xy, self._flat, (-1e3, -1e3, 70.0, 1e3))
                  + monorail.line_rows(xy, self._flat, (70.0, -1e3, 1e3, 1e3)))
        self.assertEqual(sorted(map(tuple, whole)), sorted(map(tuple, halves)))

    def test_level_follows_the_smoothed_ground(self):
        xy = np.array([[0.0, 0.0], [200.0, 0.0]])
        rows = monorail.line_rows(xy, lambda p: p[:, 0] * 0.05, (-1e3, -1e3, 1e3, 1e3))     # a 5 % rise
        z = [r[3] for r in rows if r[0] == monorail.G_BEAM]
        self.assertTrue(all(b >= a for a, b in zip(z, z[1:])))
        self.assertTrue(all(b - a < 1.0 for a, b in zip(z, z[1:])))       # no steps

    def _road(self, a, b, half):
        return monorail.clear_of((np.array([a], float), np.array([b], float), np.array([half], float)))

    def test_pier_slides_off_a_crossing_street(self):
        xy = np.array([[0.0, 0.0], [40.0, 0.0]])
        clear = self._road((15.0, -50.0), (15.0, 50.0), 4.0)        # a street across the line at the pier's spot
        piers = [r for r in monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3), clear) if r[0] != monorail.G_BEAM]
        self.assertEqual([(r[0], r[1]) for r in piers], [(monorail.G_PIER, 21.0)])

    def test_pier_beside_a_street_under_the_beam(self):
        xy = np.array([[0.0, 0.0], [40.0, 0.0]])
        clear = self._road((-50.0, 1.0), (90.0, 1.0), 3.5)          # the carriageway under the beam, 1 m off its axis
        piers = [r for r in monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3), clear) if r[0] != monorail.G_BEAM]
        self.assertEqual(len(piers), 1)
        g, x, y, _z, yaw = piers[0][:5]
        self.assertEqual(g, monorail.G_PIER_ARM[6.0])               # (3.5 m out: the 6 m arm reaches)
        self.assertAlmostEqual(x, 15.0)
        self.assertAlmostEqual(y, -3.5)
        self.assertAlmostEqual(yaw, 90.0)                           # (the arm toward the beam)
        self.assertTrue(clear(np.array([x, y])))

    def test_no_pier_where_none_stands_clear(self):
        xy = np.array([[0.0, 0.0], [40.0, 0.0]])
        clear = self._road((-50.0, 0.0), (90.0, 0.0), 16.0)
        rows = monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3), clear)
        self.assertEqual({r[0] for r in rows}, {monorail.G_BEAM})

    def test_gate_over_a_wide_street(self):
        xy = np.array([[0.0, 0.0], [40.0, 0.0]])
        clear = self._road((-50.0, 0.0), (90.0, 0.0), 10.0)         # 10 m either side: an arm from each kerb
        piers = [r for r in monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3), clear) if r[0] != monorail.G_BEAM]
        self.assertEqual(sorted(r[0] for r in piers), [monorail.G_PIER_ARM[12.0]] * 2)
        self.assertEqual(sorted(round(r[2], 2) for r in piers), [-11.0, 11.0])
        self.assertEqual(sorted(r[4] for r in piers), [90.0, 270.0])
        self.assertTrue(all(r[1] == 15.0 and clear(np.array(r[1:3])) for r in piers))

    def test_long_arm_alone_where_one_kerb_is_clear(self):
        xy = np.array([[0.0, 0.0], [40.0, 0.0]])
        clear = self._road((-50.0, -4.0), (90.0, -4.0), 14.0)       # clear 11 m out on +Y only
        piers = [r for r in monorail.line_rows(xy, self._flat, (-1e3, -1e3, 1e3, 1e3), clear) if r[0] != monorail.G_BEAM]
        self.assertEqual([r[0] for r in piers], [monorail.G_PIER_ARM[12.0]])
        self.assertAlmostEqual(piers[0][2], 11.0)

    def _pair(self, gap=5.0):
        A = np.array([[0.0, 0.0], [100.0, 0.0]])
        B = np.array([[0.0, gap], [100.0, gap]])
        return A, B, [monorail._Line("a", A), monorail._Line("b", B)]

    def test_double_track_on_t_piers(self):
        A, B, lines = self._pair()
        box = (-1e3, -1e3, 1e3, 1e3)
        ra = monorail.line_rows(A, self._flat, box, None, "a", lines)
        rb = monorail.line_rows(B, self._flat, box, None, "b", lines)
        piers = [r for r in ra + rb if r[0] not in (monorail.G_BEAM,)]
        self.assertEqual({r[0] for r in piers}, {monorail.G_PIER_TWIN[5.0]})
        self.assertEqual([(r[1], r[2]) for r in piers], [(15.0, 2.5), (45.0, 2.5), (75.0, 2.5)])
        self.assertTrue(all(r[4] == 90.0 for r in piers))                 # (the cap across both lines)
        self.assertEqual(len([r for r in rb if r[0] == monorail.G_BEAM]), 10)  # (the other line's beams kept)

    def test_double_track_t_pier_off_the_street(self):
        A, B, lines = self._pair()
        clear = self._road((15.0, -50.0), (15.0, 50.0), 4.0)              # a street across both lines
        piers = [r for r in monorail.line_rows(A, self._flat, (-1e3, -1e3, 1e3, 1e3), clear, "a", lines)
                 if r[0] != monorail.G_BEAM]
        self.assertEqual([(r[0], r[1], r[2]) for r in piers if r[1] < 30], [(monorail.G_PIER_TWIN[5.0], 21.0, 2.5)])

    def test_double_track_without_t_pier_each_own(self):
        A, B, lines = self._pair()
        clear = self._road((-50.0, 2.5), (150.0, 2.5), 1.5)               # a carriageway between the lines
        piers = [r for r in monorail.line_rows(A, self._flat, (-1e3, -1e3, 1e3, 1e3), clear, "a", lines)
                 if r[0] != monorail.G_BEAM]
        self.assertEqual([(r[0], r[2]) for r in piers if r[1] < 30], [(monorail.G_PIER, 0.0), (monorail.G_PIER, 5.0)])
        rb = monorail.line_rows(B, self._flat, (-1e3, -1e3, 1e3, 1e3), clear, "b", lines)
        self.assertEqual({r[0] for r in rb}, {monorail.G_BEAM})

    def test_lines_far_apart_not_a_double_track(self):
        A, B, lines = self._pair(gap=20.0)
        rb = monorail.line_rows(B, self._flat, (-1e3, -1e3, 1e3, 1e3), None, "b", lines)
        self.assertEqual(len([r for r in rb if r[0] == monorail.G_PIER]), 3)

    def test_twin_pier_models(self):
        import build_jp_props as b
        for a in b.TWIN_SPANS:
            m = b.twin_pier(float(a))(0)
            self.assertGreaterEqual(max(p[0] for p in m.p), a / 2 + 0.425)   # (under each beam, its half width past)
            self.assertLessEqual(min(p[0] for p in m.p), -a / 2 - 0.425)
            self.assertIn(float(a), monorail.G_PIER_TWIN)

    def test_station_lifted_over_the_street(self):
        mh, at = monorail.station({"height": float("nan"), "roof_shape": "gabled"}, 800.0)
        self.assertEqual(mh, monorail.STATION_FLOOR_M)
        self.assertGreater(at["height"], monorail.PIER_H + monorail.BEAM_H)
        self.assertEqual(at["roof_shape"], "flat")
        self.assertIsNone(monorail.station({"height": float("nan")}, 20000.0))     # (a station building: Kokura)
        self.assertIsNone(monorail.station({"height": 40.0}, 800.0))

    def test_arm_pier_models(self):
        import build_jp_props as b
        for a in b.PIER_ARMS:
            self.assertIn(float(a), monorail.G_PIER_ARM)
            m = b.arm_pier(float(a))(0)
            xs = [p[0] for p in m.p]
            self.assertGreaterEqual(max(xs), a)                      # (the arm reaches the beam's axis at +X)
            self.assertAlmostEqual(max(p[2] for p in m.p), monorail.PIER_H)

    def test_outside_japan_none(self):
        self.assertEqual(monorail.rows(geodesy.EnuFrame(36.17, -115.15, 0.0), object(), (0, 0, 10, 10), None), [])


if __name__ == "__main__":
    unittest.main()
