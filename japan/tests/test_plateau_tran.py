"""PLATEAU road areas -> lane counts (japan/plateau_tran.py): the cross-section measure and the lane rule."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "japan"))

import plateau_tran as pt  # noqa: E402


def rect(x0, y0, x1, y1, sect=1):
    xy = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.float64)
    return (sect, xy, xy.min(0), xy.max(0))


class MeasureTest(unittest.TestCase):
    def test_width_and_offset(self):
        polys = [rect(-20.5, -100, 20.5, 100)]                     # a 41 m road area along y
        line = np.array([[-8.0, -60.0], [-8.0, 60.0]])              # a one-way carriageway 8 m west of its middle
        w, off, n = pt.measure(line, polys)
        self.assertAlmostEqual(w, 41.0, places=3)
        self.assertAlmostEqual(abs(off), 8.0, places=3)
        self.assertGreaterEqual(n, pt.MIN_SAMPLES)

    def test_junctions_and_outside_are_not_measured(self):
        line = np.array([[0.0, -60.0], [0.0, 60.0]])
        self.assertIsNone(pt.measure(line, [rect(-10, -100, 10, 100, sect=4)]))
        self.assertIsNone(pt.measure(line, [rect(30, -100, 50, 100)]))
        self.assertIsNone(pt.measure(np.array([[0.0, 0.0], [0.0, 20.0]]), [rect(-10, -100, 10, 100)]))   # too short


class LanesTest(unittest.TestCase):
    def test_kokura(self):
        # 小倉停車場線: 41.4 m, its one-way halves 7-9 m off the middle: 3 lanes each way (OpenStreetMap's lanes=3)
        for off in (7.0, 8.0, 8.5):
            self.assertEqual(pt.lanes_for(41.4, off, True, "primary"), 3)

    def test_two_way_streets(self):
        self.assertEqual(pt.lanes_for(6.0, 0.0, False, "residential"), 2)      # no sidewalks under NO_WALK_W
        self.assertEqual(pt.lanes_for(4.0, 0.0, False, "residential"), 1)
        self.assertEqual(pt.lanes_for(15.0, 0.0, False, "tertiary"), 2)      # (10.5 m: two each way would be 2.6 m)
        self.assertEqual(pt.lanes_for(17.9, 0.5, False, "tertiary"), 4)      # Munakata's four-lane street (12.5 m)
        self.assertEqual(pt.lanes_for(30.0, 0.0, False, "primary"), 4)       # (an even count under MAX_LANES)
        self.assertEqual(pt.lanes_for(5.0, 0.0, False, "unclassified"), 1)
        self.assertEqual(pt.lanes_for(40.0, 0.5, False, "residential"), 2)     # capped by class

    def test_short_piece_takes_its_neighbours_lanes(self):
        class F:            # three pieces end to end along one street: 4 lanes, unmeasured, 4 lanes; a side road
            lonlat = np.array([[0, 0], [0, 1e-3], [0, 1e-3], [0, 1.2e-3], [0, 1.2e-3], [0, 3e-3], [0, 1e-3], [1e-3, 1e-3]],
                              np.float64)
            part_off = np.array([0, 1, 2, 3, 4])
            ring_off = np.array([0, 1, 2, 3, 4])
            coord_off = np.array([0, 2, 4, 6, 8])

            def __len__(self):
                return 4
        sub = np.array(["road"] * 4)
        cls = np.array(["tertiary", "tertiary", "tertiary", "residential"])
        lanes = np.array([4.0, np.nan, 4.0, 2.0])
        osm, src = lanes.copy(), np.array(["plateau", "", "osm-way", "plateau"], dtype="<U16")
        n = pt._carry(F(), [(1, F.lonlat[2], F.lonlat[3])], lanes, osm, src, sub, cls, None)
        self.assertEqual((n, lanes[1], src[1]), (1, 4.0, "plateau"))
        lanes[2] = 2.0                                              # (the two ends disagree: left as it is)
        lanes[1] = np.nan
        self.assertEqual(pt._carry(F(), [(1, F.lonlat[2], F.lonlat[3])], lanes, osm, src, sub, cls, None), 0)

    def test_widen(self):
        self.assertIsNone(pt.widen_to(3.5, 1, 3.0))                 # (within WIDEN_MIN of the drawn: as drawn)
        self.assertEqual(pt.widen_to(5.2, 1, 3.0), 5.2)             # (a back street between its kerbs)
        self.assertEqual(pt.widen_to(30.0, 2, 6.0), 2 * pt.LANE_W + pt.WIDEN_MAX)    # (a plaza: no wider)
        self.assertAlmostEqual(pt.carriage_for(5.0, 0.0, False), 5.0)                # (no sidewalks under 8 m)

    def test_cell(self):
        sys.path.insert(0, str(ROOT / "server"))
        import mapcells
        for lat, lon in ((33.88239, 130.88096), (35.68, 139.76), (43.06, 141.35)):
            k = mapcells.cell_of(lat, lon)
            self.assertEqual(pt.cell_of(lat, lon), (k.x, k.y))


if __name__ == "__main__":
    unittest.main()
