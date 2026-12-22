"""GSI Japan's tiles for the in-game world map (server/maptiles.py, the M key), over Japan only.

Elsewhere the map's layers top out at z14 (EOX: Sentinel-2 cloudless, terrain-light, overlay_bright) and are scaled
up to z18, so a city looks blurred. Over Japan GSI serves sharper tiles of its own, in the same Web Mercator grid:

  - "sat" from PHOTO_MIN_Z: GSI's seamless photo (the imagery chain's "japan" source, its disk cache shared with the
    game's ground photos), the parent tile scaled up where the deepest zoom has none (z18 only covers the cities);
  - "map" from MAP_MIN_Z: GSI's standard map (std, z5..18, PNG), a street map with Japanese names.

Only tiles in Japan (covers: in_japan, gsidem's coverage mask, not its BBox, which holds Korea and the Russian Far
East) change; GSI having none there (404) leaves the tile to the usual sources. The "labels" overlay stays EOX's
(GSI has no transparent roads & labels layer; std already carries its own names).

    covers(z, x, y)     # is this map tile one GSI serves (any of a 5 x 5 grid of points over it in Japan)?

BNE_GSI_MAP=0 turns it off (BNE_GSI=0 too: in_japan answers False). VERSION is in the map tile folder's marker
(maptiles.sweep_japan): raise it to have the Japanese tiles already written built again.
"""
import math
import os

import gsidem

ON = os.environ.get("BNE_GSI_MAP", "1") != "0"
VERSION = 1
HOST = gsidem.HOST
STD_NAME = "gsistd"             # (the imagery disk cache's folder)
STD_URL = f"https://{HOST}/xyz/std/{{z}}/{{x}}/{{y}}.png"
STD_MAX_Z = 18
PHOTO_SOURCE = "japan"          # imagery_regional.REGIONAL's GSI seamless photo
MAP_MIN_Z = 12                  # (EOX terrain-light is native to z14: GSI's from a little before, one style per zoom)
PHOTO_MIN_Z = 13                # (z <= 12: EOX first everywhere, maptiles.EOX_FIRST_MAX_Z)
MIN_Z = min(MAP_MIN_Z, PHOTO_MIN_Z)
STD_CREDIT = "GSI Japan standard map (Geospatial Information Authority of Japan tiles)"
SAMPLES = 5                     # points per side checked by covers


def _lat(n, yy):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))


def covers(z, x, y):
    """Is map tile (z, x, y) in Japan: any of SAMPLES x SAMPLES points over it (corners and edges included) in_japan?
    (A z12 tile is ~10 km across, the coverage mask's pixels ~0.5 km grown ~2 km: an island between the points of a
    coarse tile keeps EOX's.)"""
    if z < MIN_Z:
        return False
    n = 2 ** z
    s, w, nn, e = _lat(n, y + 1), x / n * 360.0 - 180.0, _lat(n, y), (x + 1) / n * 360.0 - 180.0
    S, W, N, E = gsidem.BOUNDS
    if not (s < N and nn > S and w < E and e > W):
        return False
    k = SAMPLES - 1
    for i in range(SAMPLES):
        for j in range(SAMPLES):
            if gsidem.in_japan(s + (nn - s) * i / k, w + (e - w) * j / k):
                return True
    return False


def credit_box():
    """[w, s, e, n] the GSI map credit is shown for (gsidem.BOUNDS), as imagery.credits_by_area's boxes."""
    s, w, n, e = gsidem.BOUNDS
    return [w, s, e, n]
