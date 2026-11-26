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
        self.assertEqual([r[0] for r in got], ["jp_signal", "jp_signal", "stop"])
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

    def test_outside_japan_none(self):
        self.assertEqual(monorail.rows(geodesy.EnuFrame(36.17, -115.15, 0.0), object(), (0, 0, 10, 10), None), [])


if __name__ == "__main__":
    unittest.main()
