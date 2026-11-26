"""PLATEAU building footprints merged into mapdata's buildings layer (EJ_PLAN Phase 3).

The converter (plateau_converter.py --split) writes one GeoJSON per z14 map cell under
japan/plateau_data/<z>/<x>/<y>.json.gz. This module turns that GeoJSON into a mapgeom.Features
with the same attribute columns Overture's buildings carry (height, num_floors, roof_shape, ...),
so buildings.py.plan reads it unchanged.

Where a cell has PLATEAU data, its buildings REPLACE the Overture ones they cover (no double
counting), but Overture buildings PLATEAU does not cover are KEPT: PLATEAU's Fukuoka data has holes
(e.g. around Hakata station, where the nearest PLATEAU footprint is ~500 m away), and replacing the
whole cell left those areas bare (the user, 2026-11-10: "博多駅の駅舎の場所です。ビルもなにもありません").

    f = load_and_merge_plateau_buildings(key, existing_feats, frame)
    p = merge_plateau_parts(key, existing_parts, frame)

The stepped buildings' parts (plateau_converter's "parts": their roof faces, each from the ground to its own level) go
into the cell's building_parts layer (merge_plateau_parts), their building_id the building's id here. PLATEAU's ids
always carry _ID_PREFIX, so a part names its building whether or not the cell kept Overture buildings.

key: a mapcells.CellKey; existing_feats: the Overture buildings Features (or None); frame: the
cell's geodesy.EnuFrame. Returns existing_feats unchanged outside Japan / where no PLATEAU file
exists, else a new localized Features of PLATEAU's footprints plus the Overture ones they do not
cover.
"""
import functools
import gzip
import json
import logging
import os

import numpy as np

import mapgeom

log = logging.getLogger("earthd.plateau_layer")

# The attribute columns Overture's buildings layer carries (overture.LAYERS["buildings"]).
_TEXT = ("subtype", "class", "name", "src_dataset", "src_record", "roof_shape", "roof_orientation",
         "roof_material", "roof_color", "facade_material", "facade_color", "height_src")
_FLOAT = ("height", "min_height", "num_floors", "num_floors_underground", "min_floor", "level",
          "roof_height", "roof_direction")
_FLAG = ("is_underground", "has_parts")

# (BNE_PLATEAU_DATA: another folder of that layout, e.g. one shared by several checkouts)
_DATA_DIR = os.environ.get("BNE_PLATEAU_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                 "plateau_data")


def _data_version():
    """The installed cities' version (plateau_data/manifest.json, written by install_city.py): mapdata.versions()
    carries it, so cached road tiles (revisit) rebuild and pick up the new buildings after a city is installed.
    Without a manifest (no city installed yet) it is 1."""
    try:
        with open(os.path.join(_DATA_DIR, "manifest.json"), encoding="utf-8") as f:
            return int(json.load(f).get("version", 1))
    except (OSError, ValueError, TypeError):
        return 1


# Bump (install_city.py does) when the PLATEAU data or its conversion changes: mapdata.versions() carries it, so
# cached road tiles (revisit) rebuild and pick up the new buildings.
VERSION = _data_version()
# The provenance mapdata records for a cell whose buildings are PLATEAU's (the credits overlay).
PROVENANCE = {
    "id": "plateau",
    "name": "PLATEAU (Project PLATEAU, MLIT Japan)",
    "release": str(VERSION),
    "attribution": "Project PLATEAU (MLIT Japan)",
    "licence": "PLATEAU open data",
    "url": "https://www.mlit.go.jp/plateau/",
}
# PLATEAU ids are prefixed with this so they sort after Overture's (hex UUIDs start 0-9a-f): mapgeom.concat
# needs every id of its second argument to sort after the first's.
_ID_PREFIX = "~"
_COVER_CELL_M = 50.0        # m: the grid cell of the Overture-centre-in-PLATEAU-footprint test


def _path(key):
    return os.path.join(_DATA_DIR, str(key.z), str(key.x), f"{key.y}.json.gz")


def has_data(key):
    """Whether the cell has a PLATEAU file (cheap: an os.path.exists, for the credits' provenance)."""
    return os.path.exists(_path(key))


@functools.lru_cache(maxsize=8)
def _read(path, mtime):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _geojson(path):
    """The cell file's GeoJSON (read once for both layers: the buildings and their parts)."""
    return _read(path, os.path.getmtime(path))


def _parts_from_geojson(geojson, layer):
    """mapgeom.Features of the stepped buildings' parts (building_parts columns), ids sorted; None without any."""
    rows = []
    for f in geojson.get("features", ()):
        p = f.get("properties", {})
        for k, part in enumerate(p.get("parts") or ()):
            ring = part.get("c")
            if not ring or len(ring) < 4 or part.get("h") is None:
                continue
            rows.append(("%s%s#p%02d" % (_ID_PREFIX, p.get("id", ""), k), p, ring, float(part["h"])))
    if not rows:
        return None
    rows.sort(key=lambda r: r[0])
    out = mapgeom.build(layer, np.array([r[0] for r in rows]),
                        [(mapgeom.POLYGON, [[np.asarray(r[2], np.float64)]]) for r in rows])
    n = len(rows)
    text = {"building_id": [_ID_PREFIX + str(r[1].get("id") or "") for r in rows],
            "src_dataset": ["PLATEAU"] * n, "src_record": [str(r[1].get("id") or "") for r in rows],
            "roof_shape": ["flat"] * n, "facade_color": [str(r[1].get("facade_color") or "") for r in rows],
            "roof_color": [str(r[1].get("roof_color") or "") for r in rows], "facade_material": [""] * n,
            "roof_material": [""] * n, "roof_orientation": [""] * n}
    for k, v in text.items():
        out.attrs[k] = mapgeom.text_column(v)
    out.attrs["height"] = np.array([r[3] for r in rows], np.float32)
    for k in ("min_height", "num_floors", "min_floor", "roof_height", "roof_direction"):
        out.attrs[k] = np.full(n, np.nan, np.float32)
    return out


def merge_plateau_parts(key, existing_parts, frame):
    """The cell's building parts with its PLATEAU stepped buildings' (existing_parts: Overture's, or None); unchanged
    where the cell has no PLATEAU file or none of its buildings has parts."""
    path = _path(key)
    if not os.path.exists(path):
        return existing_parts
    try:
        parts = _parts_from_geojson(_geojson(path), "building_parts")
        if parts is None:
            return existing_parts
        parts = parts.localize(frame)
        if existing_parts is not None and len(existing_parts):
            parts = mapgeom.concat(existing_parts, parts)
        return parts
    except Exception as e:
        log.warning("plateau_layer: parts %s: %s: %s", key, type(e).__name__, e)
        return existing_parts


def _features_from_geojson(geojson, layer):
    """mapgeom.Features of a PLATEAU GeoJSON (Polygon / MultiPolygon footprints), ids sorted."""
    feats = [f for f in geojson.get("features", ()) if f.get("geometry")]
    feats.sort(key=lambda f: str(f.get("properties", {}).get("id", "")))
    ids, geoms, props = [], [], []
    for f in feats:
        g = f["geometry"]
        if g["type"] == "Polygon":
            rings = [np.asarray(r, np.float64) for r in g["coordinates"]]
            geoms.append((mapgeom.POLYGON, [rings]))
        elif g["type"] == "MultiPolygon":
            parts = [[np.asarray(r, np.float64) for r in poly] for poly in g["coordinates"]]
            geoms.append((mapgeom.POLYGON, parts))
        else:
            continue
        ids.append(str(f.get("properties", {}).get("id", "")))
        props.append(f.get("properties", {}))
    if not ids:
        return None
    out = mapgeom.build(layer, np.array([_ID_PREFIX + i for i in ids]), geoms)
    n = len(ids)
    out.attrs["subtype"] = mapgeom.text_column(["building"] * n)
    out.attrs["class"] = mapgeom.text_column([str(p.get("class") or "") for p in props])
    out.attrs["name"] = mapgeom.text_column([""] * n)
    out.attrs["src_dataset"] = mapgeom.text_column(["PLATEAU"] * n)
    out.attrs["src_record"] = mapgeom.text_column([str(p.get("id") or "") for p in props])
    # (roof_shape / roof_height: from the LOD2 roof faces; the colours: from the city's textures, where it has them;
    # roof_type: the key of files converted before 2026-11-21)
    out.attrs["roof_shape"] = mapgeom.text_column([str(p.get("roof_shape") or p.get("roof_type") or "")
                                                   for p in props])
    out.attrs["roof_orientation"] = mapgeom.text_column([""] * n)
    out.attrs["roof_material"] = mapgeom.text_column([""] * n)
    out.attrs["roof_color"] = mapgeom.text_column([str(p.get("roof_color") or "") for p in props])
    out.attrs["facade_material"] = mapgeom.text_column([""] * n)
    out.attrs["facade_color"] = mapgeom.text_column([str(p.get("facade_color") or "") for p in props])
    out.attrs["height_src"] = mapgeom.text_column(["PLATEAU"] * n)

    def _floats(name):
        return np.array([np.nan if p.get(name) is None else float(p[name]) for p in props], np.float32)

    for name in _FLOAT:
        out.attrs[name] = _floats(name)
    for name in _FLAG:
        out.attrs[name] = np.zeros(n, bool)
    return out


def _select(f, keep):
    """Features f with only the rows where keep is True (order kept), or None when none are left."""
    idx = np.flatnonzero(keep)
    if len(idx) == len(f):
        return f
    if len(idx) == 0:
        return None
    geoms = [(f.kind[i], f.parts(i)) for i in idx]
    out = mapgeom.build(f.layer, f.ids[idx], geoms)
    for k, v in f.attrs.items():
        out.attrs[k] = v[idx]
    return out


def _covered(centres, boxes, cell=_COVER_CELL_M):
    """bool per centre (n, 2): inside any box (m, 4) [min e, min n, max e, max n] (a grid, so a cell's
    thousands of Overture centres are not tested against every PLATEAU footprint)."""
    n = len(centres)
    covered = np.zeros(n, bool)
    if n == 0 or len(boxes) == 0:
        return covered
    grid = {}
    for j, (x0, y0, x1, y1) in enumerate(boxes):
        if not (np.isfinite(x0) and np.isfinite(y0) and np.isfinite(x1) and np.isfinite(y1)):
            continue
        for ix in range(int(np.floor(x0 / cell)), int(np.floor(x1 / cell)) + 1):
            for iy in range(int(np.floor(y0 / cell)), int(np.floor(y1 / cell)) + 1):
                grid.setdefault((ix, iy), []).append(j)
    for i, (cx, cy) in enumerate(centres):
        if not (np.isfinite(cx) and np.isfinite(cy)):
            continue
        for j in grid.get((int(np.floor(cx / cell)), int(np.floor(cy / cell))), ()):
            x0, y0, x1, y1 = boxes[j]
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                covered[i] = True
                break
    return covered


_logged = False


def load_and_merge_plateau_buildings(key, existing_feats, frame):
    """The cell's buildings: PLATEAU's where the cell has PLATEAU data, plus the Overture buildings
    PLATEAU does not cover (replacing the ones it does, so nothing is counted twice). frame: the
    cell's EnuFrame (the new features are localized to it)."""
    global _logged
    path = _path(key)
    if not os.path.exists(path):
        return existing_feats
    try:
        feats = _features_from_geojson(_geojson(path), "buildings")
        if feats is None or len(feats) == 0:
            return existing_feats
        feats = feats.localize(frame)
        if existing_feats is not None and len(existing_feats):
            # keep the Overture buildings whose centre is not inside a PLATEAU footprint
            p_boxes = feats.boxes(frame)
            o_cx, o_cy = existing_feats.outer_centres(frame)
            covered = _covered(np.stack([o_cx, o_cy], 1), p_boxes)
            kept = _select(existing_feats, ~covered)
            if kept is not None and len(kept):
                feats = mapgeom.concat(kept, feats)
        feats.__dict__["_plateau"] = True
        if not _logged:
            log.info("plateau_layer: PLATEAU buildings active (e.g. %d for %s)", len(feats), key)
            _logged = True
        return feats
    except Exception as e:
        log.warning("plateau_layer: %s: %s: %s", key, type(e).__name__, e)
        return existing_feats
