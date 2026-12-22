#!/usr/bin/env python3
"""Convert the Ministry of the Environment's 1/25,000 vegetation map (its grass and forest polygons) into per-cell masks.

    # Aso and its surroundings (a lat/lon box: south west north east), from the nationwide GeoParquet by range reads
    .venv/Scripts/python.exe japan/jpveg_converter.py --bbox 32.7 130.7 33.2 131.3

    # a local copy of the file, or another URL
    .venv/Scripts/python.exe japan/jpveg_converter.py --bbox ... --source D:/data/jp_vegetation25000_en.parquet

    # what is installed / start over
    .venv/Scripts/python.exe japan/jpveg_converter.py --list
    .venv/Scripts/python.exe japan/jpveg_converter.py --clean

Source: Source Cooperative's merge of the 1/25,000 vegetation map by Pacific Spatial Solutions (one 6 GB GeoParquet, CC BY
4.0, https://source.coop/pacificspatial/vegetation-jp), read through DuckDB's HTTP range reads: the rows of the boxes'
2nd-mesh codes only, never the whole file (its row groups are not in map order, so the mesh column is read from all of
them, a minute or two, and the other columns from the groups with a hit).

Output (what jpveg.py reads): japan/jpveg_data/<z>/<x>/<y>.npz with `mask`, a uint8 array on the pixel grid of
maprasters.Rasters.worldcover(cell) (10 m, 12000 px per degree, the window of the cell's bounds), 1 where a grass polygon
covers the pixel centre, and `forest`, the same grid with the forest's kind (jpveg.CONIFER / DECIDUOUS / EVERGREEN /
MIXED, 0 elsewhere: the 3D trees' species groups are taken from it); and manifest.json, whose version goes up with every run (mapdata.versions() carries it, so the
server rebuilds the changed cells on its next start). Run it with the server's own Python (.venv): it needs duckdb,
numpy and Pillow.

Which legend entries are grass (GRASS_LEGEND): 二次草原 (09, 25, 45), 自然草原 (21), 高茎草原及び風衝草原 (07), 高山ハイデ及び風衝草原
(02), 雪田草原 (03) and 牧草地 (56/02). Not 湿原・河川・池沼植生 (wetland, reeds), not タケ・ササ群落 (43), not the golf
courses (56/01: Overture draws those). The forests' kinds: FOREST_LEGEND (the conifer and mixed forests, the plantations by
their tree, the deciduous and the evergreen broadleaf forests).
"""
import argparse
import datetime
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
if SERVER not in sys.path:
    sys.path.append(SERVER)

DATA_DIR = os.environ.get("BNE_JPVEG_DATA") or os.path.join(HERE, "jpveg_data")
MANIFEST = os.path.join(DATA_DIR, "manifest.json")
DEFAULT_SOURCE = "https://data.source.coop/pacificspatial/vegetation-jp/parquet/jp_vegetation25000_en.parquet"
ZOOM = 14                       # the map cells' zoom (mapcells.ZOOM)
from jpveg import PPD  # noqa: E402
# dai_c (the large legend class) -> None (all of its entries) or the chu_c values that count
GRASS_LEGEND = {2: None, 3: None, 7: None, 9: None, 21: None, 25: None, 45: None, 56: {2}}
# The forests' kinds (jpveg.CONIFER ...; what the 3D trees' groups are taken from): dai_c -> a kind, or {chu_c: kind}
# for the plantations (54: the planted tree). Not the shrub, bamboo, wetland or bare classes (the canopy map's own
# groups stay there).
from jpveg import CONIFER, DECIDUOUS, EVERGREEN, MIXED  # noqa: E402
FOREST_LEGEND = {
    4: CONIFER, 5: CONIFER, 14: CONIFER, 15: CONIFER, 23: CONIFER, 28: CONIFER, 29: CONIFER, 38: CONIFER, 42: CONIFER,
    6: DECIDUOUS, 8: DECIDUOUS, 11: DECIDUOUS, 13: DECIDUOUS, 16: DECIDUOUS, 17: DECIDUOUS, 18: DECIDUOUS,
    22: DECIDUOUS, 30: DECIDUOUS, 31: DECIDUOUS, 32: DECIDUOUS, 41: DECIDUOUS,
    27: EVERGREEN, 35: EVERGREEN, 36: EVERGREEN, 40: EVERGREEN,
    12: MIXED,
    54: {1: CONIFER, 2: CONIFER, 3: CONIFER, 4: CONIFER, 5: CONIFER, 6: CONIFER, 7: CONIFER, 8: CONIFER,
         9: CONIFER, 10: CONIFER, 11: CONIFER, 12: DECIDUOUS, 13: EVERGREEN},
}


def classify(dai_c, chu_c):
    """("grass", 1), ("forest", kind) or None for a legend entry (the codes as the file holds them: '01', '1', None)."""
    try:
        dai = int(dai_c)
    except (TypeError, ValueError):
        return None
    try:
        chu = int(chu_c)
    except (TypeError, ValueError):
        chu = None
    if dai in GRASS_LEGEND:
        chus = GRASS_LEGEND[dai]
        if chus is None or chu in chus:
            return ("grass", 1)
        return None
    f = FOREST_LEGEND.get(dai)
    if isinstance(f, dict):
        f = f.get(chu)
    return ("forest", f) if f else None
BATCH_MESHES = 24               # 2nd meshes per query batch (the masks of a batch are written, then freed)


# ---------------------------------------------------------------------------------------------------- geometry
from jpveg import worldcover_window, cell_bounds, cell_of  # noqa: E402  (the runtime's: one grid, one copy)


def parse_wkb(b):
    """[(outer ring, [hole rings])] of a WKB Polygon / MultiPolygon (little or big endian, 2-D or with Z/M: x, y kept);
    each ring an (n, 2) float64 array of lon, lat."""
    b = bytes(b)
    out = []

    def geom(off):
        order = "<" if b[off] == 1 else ">"
        t = struct.unpack_from(order + "I", b, off + 1)[0]
        off += 5
        dim = 2 + (1 if (t // 1000) in (1, 3) or t & 0x80000000 else 0) + (1 if (t // 1000) in (2, 3) or t & 0x40000000 else 0)
        base = (t & 0xFFFF) % 1000
        if base == 3:
            n_rings = struct.unpack_from(order + "I", b, off)[0]
            off += 4
            rings = []
            for _ in range(n_rings):
                n = struct.unpack_from(order + "I", b, off)[0]
                off += 4
                a = np.frombuffer(b, dtype=order + "f8", count=n * dim, offset=off).reshape(n, dim)[:, :2]
                rings.append(np.array(a, np.float64))
                off += n * dim * 8
            if rings:
                out.append((rings[0], rings[1:]))
            return off
        if base == 6:
            n = struct.unpack_from(order + "I", b, off)[0]
            off += 4
            for _ in range(n):
                off = geom(off)
            return off
        raise ValueError(f"WKB geometry type {t} is not a Polygon / MultiPolygon")
    geom(0)
    return out


def paint(canvases, polys, code=1):
    """Put `code` into the cell masks under the polygons: canvases {(x, y): uint8 array of the cell's window}, created
    as needed. Each polygon is drawn alone (outer ring set, holes cleared) and then copied in, so a hole of one polygon
    never clears another's pixels."""
    from PIL import Image, ImageDraw
    for outer, holes in polys:
        lon0, lat0 = outer.min(axis=0)
        lon1, lat1 = outer.max(axis=0)
        cx0, cy1 = cell_of(lat0, lon0)          # (the south-west corner's cell: its y is the largest)
        cx1, cy0 = cell_of(lat1, lon1)
        for cy in range(cy0, cy1 + 1):
            for cx in range(cx0, cx1 + 1):
                c0, r0, c1, r1 = worldcover_window(cell_bounds(cx, cy))
                # the polygon in this cell's pixel grid (a pixel's centre at +0.5, PIL's at integers)
                def px(ring):
                    return [((lon + 180.0) * PPD - c0 - 0.5, (90.0 - lat) * PPD - r0 - 0.5) for lon, lat in ring]
                pc0 = max(c0, int(math.floor((lon0 + 180.0) * PPD)) - 1)
                pr0 = max(r0, int(math.floor((90.0 - lat1) * PPD)) - 1)
                pc1 = min(c1, int(math.ceil((lon1 + 180.0) * PPD)) + 1)
                pr1 = min(r1, int(math.ceil((90.0 - lat0) * PPD)) + 1)
                if pc1 <= pc0 or pr1 <= pr0:
                    continue
                w, h = pc1 - pc0, pr1 - pr0
                img = Image.new("L", (w, h), 0)
                d = ImageDraw.Draw(img)
                ox, oy = pc0 - c0, pr0 - r0
                d.polygon([(x - ox, y - oy) for x, y in px(outer)], fill=1)
                for hole in holes:
                    d.polygon([(x - ox, y - oy) for x, y in px(hole)], fill=0)
                m = np.asarray(img, np.uint8)
                if not m.any():
                    continue
                cv = canvases.get((cx, cy))
                if cv is None:
                    cv = canvases[(cx, cy)] = np.zeros((r1 - r0, c1 - c0), np.uint8)
                win = cv[pr0 - r0:pr1 - r0, pc0 - c0:pc1 - c0]
                win[m != 0] = code


# ---------------------------------------------------------------------------------------------------- source
def meshes_of(bbox):
    """The 2nd-mesh codes (6 digits: lat * 1.5 -> 2 digits, lon - 100 -> 2 digits, then 0-7 each) a lat/lon box touches."""
    s, w, n, e = bbox
    out = []
    lat0, lat1 = int(math.floor(s * 12.0)), int(math.floor(n * 12.0))       # (1/12 degree = 5')
    lon0, lon1 = int(math.floor((w - 100.0) * 8.0)), int(math.floor((e - 100.0) * 8.0))
    for la in range(lat0, lat1 + 1):
        for lo in range(lon0, lon1 + 1):
            p, q = divmod(la, 8)
            u, v = divmod(lo, 8)
            out.append(f"{p:02d}{u:02d}{q}{v}")
    return out


def _legend_filter():
    """SQL for the rows worth reading: the grass and forest dai_c classes (classify() decides the rest per row)."""
    dai = sorted(set(GRASS_LEGEND) | set(FOREST_LEGEND))
    return f"try_cast(dai_c as integer) in ({', '.join(map(str, dai))})"


def read_polygons(con, source, meshes):
    """The WKB of the grass polygons of the 2nd meshes: [(mesh2_c, dai_c, chu_c, surv_year, WKB)]."""
    lst = ", ".join(f"'{m}'" for m in meshes)
    q = (f"select mesh2_c, dai_c, chu_c, surv_year, GEOM from read_parquet('{source}') "
         f"where mesh2_c in ({lst}) and ({_legend_filter()})")
    return con.execute(q).fetchall()


# ---------------------------------------------------------------------------------------------------- output
def write_cell(x, y, mask, forest=None):
    """Write one cell's grass `mask` and `forest` kinds (uint8 arrays of the cell's window; None: none), merged into an
    existing file (grass OR-ed, a forest kind put over where the new one has one); True when the file holds any."""
    path = os.path.join(DATA_DIR, str(ZOOM), str(x), f"{y}.npz")
    shape = (mask if mask is not None else forest).shape
    mask = np.zeros(shape, np.uint8) if mask is None else mask
    forest = np.zeros(shape, np.uint8) if forest is None else forest
    if os.path.isfile(path):
        with np.load(path, allow_pickle=False) as z:
            old = z["mask"]
            old_f = z["forest"] if "forest" in z.files else None
        if old.shape == shape:
            mask = mask | old
            if old_f is not None and old_f.shape == shape:
                forest = np.where(forest != 0, forest, old_f)
    if not mask.any() and not forest.any():
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    np.savez_compressed(path, mask=mask, forest=forest)
    return True


def load_manifest():
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"version": 0, "areas": []}


def save_manifest(m):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)


def convert(bbox, source=DEFAULT_SOURCE, log=print):
    """Convert one lat/lon box (south, west, north, east); (cells written, polygons painted)."""
    import duckdb
    con = duckdb.connect()
    if source.startswith("http"):
        con.execute("INSTALL httpfs; LOAD httpfs;")
    meshes = meshes_of(bbox)
    log(f"{len(meshes)} 2nd meshes in the box")
    written = polys_n = 0
    for i in range(0, len(meshes), BATCH_MESHES):
        batch = meshes[i:i + BATCH_MESHES]
        rows = read_polygons(con, source, batch)
        grass, forest = {}, {}
        n_grass = n_forest = 0
        for _mesh, dai, chu, _year, wkb in rows:
            kind = classify(dai, chu)
            if wkb is None or kind is None:
                continue
            try:
                if kind[0] == "grass":
                    paint(grass, parse_wkb(wkb))
                    n_grass += 1
                else:
                    paint(forest, parse_wkb(wkb), kind[1])
                    n_forest += 1
            except (ValueError, struct.error) as e:
                log(f"  a polygon skipped ({e})")
        polys_n += n_grass + n_forest
        for cx, cy in sorted(set(grass) | set(forest)):
            written += bool(write_cell(cx, cy, grass.get((cx, cy)), forest.get((cx, cy))))
        log(f"  meshes {batch[0]}..{batch[-1]}: {n_grass} grass and {n_forest} forest polygons, "
            f"{len(set(grass) | set(forest))} cells")
    return written, polys_n


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convert the MoE vegetation map's grass and forest polygons to per-cell masks")
    ap.add_argument("--bbox", nargs=4, type=float, metavar=("S", "W", "N", "E"), help="south west north east, degrees")
    ap.add_argument("--source", default=DEFAULT_SOURCE, help="the GeoParquet: a URL or a local file")
    ap.add_argument("--list", action="store_true", help="what is installed")
    ap.add_argument("--clean", action="store_true", help="delete all converted masks")
    a = ap.parse_args(argv)
    m = load_manifest()
    if a.list:
        print(f"version {m.get('version', 0)}: {len(m.get('areas', []))} areas")
        for r in m.get("areas", []):
            print(" ", r)
        return 0
    if a.clean:
        import shutil
        shutil.rmtree(DATA_DIR, ignore_errors=True)
        print("removed", DATA_DIR)
        return 0
    if not a.bbox:
        ap.error("--bbox S W N E is required")
    cells, polys = convert(tuple(a.bbox), a.source)
    m["version"] = int(m.get("version", 0)) + 1
    m.setdefault("areas", []).append({
        "bbox": list(a.bbox), "cells": cells, "polygons": polys, "source": a.source,
        "date": datetime.date.today().isoformat()})
    save_manifest(m)
    print(f"{cells} cells written ({polys} polygons); manifest version {m['version']}: restart the server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
