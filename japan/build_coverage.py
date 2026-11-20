#!/usr/bin/env python3
"""Build japan/gsi_coverage.npz: where GSI Japan's elevation has data, as a mask of web-mercator z8 pixels (~0.5 km).

Why: gsidem.BOUNDS (24.0 N 122.9 E - 45.6 N 146.0 E) holds Korea, North Korea and the Russian Far East too. The
choices made for Japan's bare-earth DTM (the interchange solver, crossings.region; the road plans' cache tags,
gsidem.cell_tags) must stay off there, so they ask this mask (gsidem.in_japan), not the box. GSI's own DEM10B tiles
(dem_png, z8) say where it has data; the mask is grown by DILATE_PX pixels so a coast, a harbour bridge or a small
island's edge is inside.

    python japan/build_coverage.py            # fetches ~300 z8 tiles once (sequential, RATE_S apart), writes the file

An offline tool: it reads GSI directly (urllib), not through the server's netfetch. The output is small and
committed; the server only reads it.
"""
import io
import math
import os
import sys
import time
import urllib.error
import urllib.request

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "gsi_coverage.npz")
URL = "https://cyberjapandata.gsi.go.jp/xyz/dem_png/{z}/{x}/{y}.png"
Z = 8
BOUNDS = (24.0, 122.9, 45.6, 146.0)     # gsidem.BOUNDS
NODATA = (128, 0, 0)
DILATE_PX = 4                           # ~2 km at z8
RATE_S = 0.25


def _tile_x(lon, z):
    return int((lon + 180.0) / 360.0 * 2 ** z)


def _tile_y(lat, z):
    return int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * 2 ** z)


def _fetch(z, x, y):
    req = urllib.request.Request(URL.format(z=z, x=x, y=y), headers={"User-Agent": "beamng-earth-coverage/1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _dilate(m, r):
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy > r * r:
                continue
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def main():
    s, w, n, e = BOUNDS
    x0, x1 = _tile_x(w, Z), _tile_x(e, Z)
    y0, y1 = _tile_y(n, Z), _tile_y(s, Z)
    nx, ny = x1 - x0 + 1, y1 - y0 + 1
    mask = np.zeros((ny * 256, nx * 256), bool)
    got = 0
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            data = _fetch(Z, tx, ty)
            time.sleep(RATE_S)
            if data is None:
                continue
            a = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
            ok = ~((a[..., 0] == NODATA[0]) & (a[..., 1] == NODATA[1]) & (a[..., 2] == NODATA[2]))
            r, c = (ty - y0) * 256, (tx - x0) * 256
            mask[r:r + 256, c:c + 256] = ok
            got += 1
        print(f"row {ty - y0 + 1}/{ny}: {got} tiles with data", flush=True)
    # (the edges of the whole grid: np.roll wraps, so pad first)
    pad = DILATE_PX
    grown = _dilate(np.pad(mask, pad), pad)[pad:-pad, pad:-pad]
    np.savez_compressed(OUT, z=np.int32(Z), x0=np.int32(x0 * 256), y0=np.int32(y0 * 256),
                        bits=np.packbits(grown, axis=1), width=np.int32(grown.shape[1]))
    print(f"{OUT}: {grown.shape[1]} x {grown.shape[0]} px, {grown.mean() * 100:.1f} % Japan, "
          f"{os.path.getsize(OUT) / 1e3:.0f} kB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
