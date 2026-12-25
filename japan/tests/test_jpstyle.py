"""Japan's building style (buildings.STYLES["japan"]): only with BNE_JP_STYLE=1, only in Japan."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))

import buildings  # noqa: E402
import japanmods  # noqa: E402

_GSI = types.SimpleNamespace(in_japan=lambda lat, lon: lon > 129.5)


class StyleTest(unittest.TestCase):
    def style(self, on, lat, lon):
        with mock.patch.object(japanmods, "STYLE_ON", on), mock.patch.object(japanmods, "gsidem", lambda: _GSI):
            return buildings.region_style(lat, lon).name

    def test_only_when_on_and_in_japan(self):
        self.assertEqual(self.style(False, 33.6, 130.4), "east_asia")
        self.assertEqual(self.style(True, 33.6, 130.4), "japan")
        self.assertEqual(self.style(True, 35.2, 129.0), "east_asia")       # Busan

    def test_houses_take_its_paints(self):
        ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 8.0], [0.0, 8.0]])
        walls, roofs = set(), set()
        with mock.patch.object(japanmods, "STYLE_ON", True), mock.patch.object(japanmods, "gsidem", lambda: _GSI):
            for i in range(200):
                spec = buildings.plan(ring, {"class": "house", "height": 7.0, "roof_shape": "gabled",
                                             "seed_id": str(i)}, lat=33.6, lon=130.4)
                walls.add(str(spec.wall))
                roofs.add(str(spec.roof_mat))
        self.assertGreater(sum("|p_" in w for w in walls), 4)
        self.assertTrue(all("|p_" in r for r in roofs), roofs)


if __name__ == "__main__":
    unittest.main()
