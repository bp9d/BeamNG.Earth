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

What PLATEAU knows of a building goes into the columns buildings.plan reads (PLATEAU_ATTRS_DESIGN.md): its usage as
class / subtype (USAGE_CLASS), its structure and size as a roof_shape where no roof is measured (_roofs: plan() would
predict ~40 % of Japan's houses flat, measured ~12 % of the wooden ones are), and from the Overture building it
replaces (the one whose centre is inside its outline, _match) the name, the finer class and the mapped roof and
materials, where PLATEAU has none. _usage, _structure and _year are kept as columns. Each rule has a switch (BNE_PLATEAU_USAGE, BNE_PLATEAU_INHERIT, BNE_PLATEAU_ROOFS = 0);
rules_key() puts them in the cache key. The construction year goes to plan()'s era rules as _era_year, from
ERA_FROM_YEAR on and only for buildings of ERA_MIN_FLOORS and up (BNE_PLATEAU_YEARS = 0: not at all).
"""
import copy
import functools
import gzip
import hashlib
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

USAGE_ON = os.environ.get("BNE_PLATEAU_USAGE", "1") != "0"      # usage -> class / subtype (_usage_class)
INHERIT_ON = os.environ.get("BNE_PLATEAU_INHERIT", "1") != "0"  # what the replaced Overture building says (_inherit)
ROOFS_ON = os.environ.get("BNE_PLATEAU_ROOFS", "1") != "0"      # structure -> roof_shape (_roofs)
SURVEYED_ON = os.environ.get("BNE_PLATEAU_SURVEYED", "1") != "0"    # not judged as machine-learned outlines (_surveyed)
STORES_ON = os.environ.get("BNE_PLATEAU_STORES", "1") != "0"    # large stores: annexes, parking storeys (_stores)
YEARS_ON = os.environ.get("BNE_PLATEAU_YEARS", "1") != "0"    # year -> plan()'s era rules (_era_year)
# Years under this are not passed on: buildings.era()'s "old" (before 1930) is for masonry countries (more brick),
# and Japan's pre-war buildings are wooden.
ERA_FROM_YEAR = 1930
# ... and only for blocks of flats and offices: a 1970s house would get the estates' square panel windows.
ERA_MIN_FLOORS = 4
RULES = 4       # bump when a table, a share or the matching changes: cached tiles rebuild


def rules_key():
    """The entry in mapdata.versions(): the rules' version, and the switches that are off."""
    return f"{RULES}" + "".join(c for c, on in (("u", USAGE_ON), ("i", INHERIT_ON), ("r", ROOFS_ON),
                                                 ("s", SURVEYED_ON), ("t", STORES_ON), ("y", YEARS_ON))
                              if not on)


# PLATEAU's bldg:usage -> (class, subtype) in Overture's words. 453 (defence), 454 (other) and unknown: none.
USAGE_CLASS = {
    401: ("office", "commercial"),
    402: ("retail", "commercial"),
    403: ("hotel", "commercial"),
    404: ("commercial", "commercial"),
    411: ("house", "residential"),
    412: ("apartments", "residential"),
    413: ("retail", "commercial"),              # (a house with a shop: a shopfront under _roofs' pitched roof)
    414: ("apartments", "residential"),
    415: ("house", "residential"),
    421: ("government", "civic"),
    422: ("", "civic"),                         # (schools, hospitals, temples alike: no class)
    431: ("warehouse", "industrial"),
    441: ("industrial", "industrial"),
    451: ("farm_auxiliary", "agricultural"),
    452: ("industrial", "industrial"),
}
_LIGHT = (601, 605)         # uro:buildingStructureType: wood, light steel
# ... of these: apartments of them are drawn as homes however large
USAGE_CLASS_LIGHT = {412: ("residential", "residential")}
# Overture classes that say no more than PLATEAU's usage does: any other replaces it
GENERIC_CLASSES = {"yes", "residential", "house", "detached", "apartments", "commercial", "retail", "office",
                   "industrial", "public", "civic"}
_AREA_RATIO = (0.4, 2.5)    # Overture's area over PLATEAU's: the same building
_SHED_RATIO = (0.6, 1.6)    # ... and nearer for a shed's or a greenhouse's class (a house would be drawn as one)

_REPLACED_SHARE = 0.3       # an Overture building with its centre in no PLATEAU outline goes only this much covered by them
_SAMPLES = 10               # ... read at this many points across its box each way

# The share of flat roofs by uro:buildingStructureType: (under ROOF_LARGE_M2, from it). Measured on Kanazawa's LOD2
# roofs, rounded (PLATEAU_ATTRS_DESIGN.md §2.4); the pitched rest ROOF_HIPPED hipped, else gabled.
ROOF_FLAT = {
    601: (0.12, 0.45),                                              # wood
    605: (0.22, 0.45),                                              # light steel
    604: (0.52, 0.80),                                              # steel
    602: (0.57, 0.80), 603: (0.57, 0.80), 606: (0.57, 0.80),        # steel-reinforced / reinforced concrete, masonry
    610: (0.40, 0.80),                                              # "not wood" (light steel houses and RC)
}
# ... at least these where the building is taller: (floors, share, wood and light steel too). Measured on Fukuoka's and
# Kitakyushu's LOD2 roofs (2,000 not of wood): 88 % flat at 3 floors, 94-96 % from 4 (Kanazawa's snow country: 60 %)
ROOF_FLAT_TALL = ((4, 0.95, True), (3, 0.88, False))
_FLOOR_M = 3.3              # m a floor, where only the height is known
ROOF_HIPPED = 0.25
ROOF_LARGE_M2 = 260.0
_ROOF_M2 = (40.0, 600.0)    # smaller: plan()'s sheds; larger: left flat, so ground_pieces still splits a long one ...
_ROOF_LONG_M = 100.0        # ... on a slope; nor one whose box is this long


def _usage_class(usage, structure):
    """(class, subtype) of a PLATEAU usage and structure code (None / NaN: unknown); ("", "") when they say none."""
    if usage is None or not np.isfinite(usage):
        return "", ""
    if structure is not None and structure in _LIGHT and usage in USAGE_CLASS_LIGHT:
        return USAGE_CLASS_LIGHT[usage]
    return USAGE_CLASS.get(int(usage), ("", ""))


# A large store of three storeys or more in Japan's suburbs: two of shops, its car park over them (Munakata's You Me Town:
# five storeys, three of them parking, and its roof). buildings._store_parking draws it; the towns' department
# stores are told apart there, by how built up the place is.
STORE_USAGE = (402, 404)
STORE_MIN_M2 = 3000.0
STORE_FLOORS = (3, 8)
STORE_SHOP_FLOORS = 2
STORE_HEIGHT_M = (11.0, 45.0)
# An outline PLATEAU gives no usage, against a large store's wall, is part of it (Munakata's arcade: 110 x 36 m)
ANNEX_M2 = (100.0, 1.0)         # at least this large, and no larger than the store times this
STORE_ANNEX = 0.5               # its _store: a store's walls, no parking over it
ANNEX_GAP_M = 1.0
ANNEX_SHARE = 0.2               # of its outline this near the store's
ANNEX_FLOOR_M = 5.0


def _near_ring(xy, ring):
    """The distance of each point xy (n, 2) to the closed ring (k, 2)."""
    a, d = ring, np.roll(ring, -1, 0) - ring
    v = xy[:, None] - a[None]
    t = np.clip((v * d).sum(2) / np.maximum((d * d).sum(1), 1e-9), 0.0, 1.0)
    return np.sqrt(((v - t[:, :, None] * d) ** 2).sum(2)).min(1)


def _stores(feats, frame):
    """The parking storeys of the large stores (the column _store: how many, STORE_ANNEX for an annex, nan elsewhere), and a store's usage for
    the outlines without one against its wall."""
    n = len(feats)
    col = np.full(n, np.nan, np.float32)
    usage, h = np.asarray(feats.attrs["_usage"], float), np.asarray(feats.attrs["height"], float)
    big = np.isin(usage, STORE_USAGE)
    if big.any():
        xy, bb = feats.xy_in(frame).tolist(), feats.boxes(frame)
        big &= (bb[:, 2] - bb[:, 0]) * (bb[:, 3] - bb[:, 1]) >= STORE_MIN_M2
        cls = feats.attrs["class"].tolist()
        sub = feats.attrs["subtype"].tolist()
        for j in np.flatnonzero(big).tolist():
            rings = _outer_rings(feats, xy, j)
            area = _area(rings)
            if area < STORE_MIN_M2:
                continue
            nf = feats.attrs["num_floors"][j]
            if STORE_FLOORS[0] <= nf <= STORE_FLOORS[1] and STORE_HEIGHT_M[0] <= h[j] <= STORE_HEIGHT_M[1]:
                col[j] = nf - STORE_SHOP_FLOORS
            near = (bb[:, 0] <= bb[j, 2] + 1) & (bb[:, 2] >= bb[j, 0] - 1) & (bb[:, 1] <= bb[j, 3] + 1) \
                & (bb[:, 3] >= bb[j, 1] - 1) & ~np.isfinite(usage)
            for k in np.flatnonzero(near).tolist():
                theirs = _outer_rings(feats, xy, k)
                if cls[k] or not ANNEX_M2[0] <= _area(theirs) <= ANNEX_M2[1] * area:
                    continue
                r = np.asarray(theirs[0], float)[:, :2]
                a, b = r, np.roll(r, -1, 0)
                pts = np.concatenate([a + (b - a) * s for s in np.linspace(0, 1, 9)[:-1]])
                w = np.tile(np.hypot(*(b - a).T), 8)        # (by length: a side of many corners counts once)
                close = np.min([_near_ring(pts, np.asarray(q, float)[:, :2]) for q in rings], 0) <= ANNEX_GAP_M
                if w[close].sum() < ANNEX_SHARE * w.sum():
                    continue
                cls[k], sub[k] = _usage_class(usage[j], np.nan)
                feats.attrs["_usage"][k] = usage[j]
                col[k] = STORE_ANNEX
                if not feats.attrs["num_floors"][k] > 0 and h[k] > 0:
                    feats.attrs["num_floors"][k] = max(1, round(h[k] / ANNEX_FLOOR_M))
        feats.attrs["class"], feats.attrs["subtype"] = mapgeom.text_column(cls), mapgeom.text_column(sub)
    feats.attrs["_store"] = col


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
    cls, sub = [str(p.get("class") or "") for p in props], ["building"] * n
    if USAGE_ON:
        used = [_usage_class(p.get("usage"), p.get("structure")) for p in props]
        cls = [c or u[0] for c, u in zip(cls, used)]
        sub = [u[1] for u in used]
    out.attrs["subtype"] = mapgeom.text_column(sub)
    out.attrs["class"] = mapgeom.text_column(cls)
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
    if USAGE_ON or INHERIT_ON or ROOFS_ON:  # (all off: the columns as before)
        for name in ("usage", "structure", "year"):
            out.attrs["_" + name] = _floats(name)
    if YEARS_ON:    # (the column tile_buildings hands to plan() as "_year")
        year, floors = _floats("year"), _floats("num_floors")
        floors = np.where(np.isfinite(floors), floors, _floats("height") / 3.3)
        out.attrs["_era_year"] = np.where((year >= ERA_FROM_YEAR) & (floors >= ERA_MIN_FLOORS),
                                          year, np.nan).astype(np.float32)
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


def _outer_rings(f, xy, i):
    """Feature i's outer rings (one per part) as lists of [e, n], from xy (f.xy_in(frame).tolist())."""
    out = []
    for p in range(f.part_off[i], f.part_off[i + 1]):
        r = f.ring_off[p]
        if f.ring_off[p + 1] > r and f.coord_off[r + 1] - f.coord_off[r] >= 4:
            out.append(xy[f.coord_off[r]:f.coord_off[r + 1]])
    return out


def _area(rings):
    """m2 inside closed rings."""
    return sum(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:]))) / 2.0 for r in rings)


def _inside(x, y, ring):
    """Whether (x, y) is inside a closed ring (even-odd crossings)."""
    inside = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _match(existing, feats, frame, cell=_COVER_CELL_M):
    """Per PLATEAU row of feats the row of the Overture building it is, -1 for none: that one's centre is inside its
    outline (not its box: the shed in an L-shaped house's corner is not the house), the areas are alike (_AREA_RATIO),
    and of several the one nearest in area."""
    out = np.full(len(feats), -1, np.int64)
    cx, cy = existing.outer_centres(frame)
    ok = np.flatnonzero(np.isfinite(cx) & np.isfinite(cy))
    cx, cy = cx.tolist(), cy.tolist()
    grid = {}
    for i in ok.tolist():
        grid.setdefault((int(cx[i] // cell), int(cy[i] // cell)), []).append(i)
    xy, o_xy = feats.xy_in(frame).tolist(), existing.xy_in(frame).tolist()
    o_area = {}
    for j, (x0, y0, x1, y1) in enumerate(feats.boxes(frame).tolist()):
        if not np.isfinite([x0, y0, x1, y1]).all():
            continue
        near = [i for ix in range(int(x0 // cell), int(x1 // cell) + 1)
                for iy in range(int(y0 // cell), int(y1 // cell) + 1)
                for i in grid.get((ix, iy), ()) if x0 <= cx[i] <= x1 and y0 <= cy[i] <= y1]
        if not near:
            continue
        rings = _outer_rings(feats, xy, j)
        area = _area(rings)
        best = None
        for i in near:
            if i not in o_area:
                o_area[i] = _area(_outer_rings(existing, o_xy, i))
            if not _AREA_RATIO[0] * area <= o_area[i] <= _AREA_RATIO[1] * area or area <= 0:
                continue
            off = abs(o_area[i] - area)
            if (best is None or off < best) and any(_inside(cx[i], cy[i], r) for r in rings):
                best, out[j] = off, i
    return out


def _inherit(feats, existing, match, frame):
    """Give feats' PLATEAU rows what their Overture buildings (match: _match) say and PLATEAU does not."""
    import buildings            # (lazy: the class sets of plan(); the server has it loaded, the converter's users not)
    sheds = buildings.SHED_CLASSES | buildings.GREENHOUSE_CLASSES
    rows = np.flatnonzero(match >= 0).tolist()
    if not rows:
        return
    xy, o_xy = feats.xy_in(frame).tolist(), existing.xy_in(frame).tolist()
    names = ("name", "class", "subtype", "roof_shape", "roof_orientation", "roof_material", "roof_color",
             "facade_material", "facade_color")
    new = {k: feats.attrs[k].tolist() for k in names}       # (rebuilt after: the columns are fixed-width)

    def theirs(k, i):
        return str(existing.attrs[k][i]) if k in existing.attrs else ""

    def number(k, i):
        return existing.attrs[k][i] if k in existing.attrs else np.nan

    usage, structure = feats.attrs["_usage"], feats.attrs["_structure"]
    for j in rows:
        i = int(match[j])
        if theirs("name", i):
            new["name"][j] = theirs("name", i)
        cls, sub = theirs("class", i), theirs("subtype", i)
        if cls in sheds:
            ratio = _area(_outer_rings(existing, o_xy, i)) / _area(_outer_rings(feats, xy, j))
            if not _SHED_RATIO[0] <= ratio <= _SHED_RATIO[1]:
                cls = sub = ""
        fine = bool(cls) and cls not in GENERIC_CLASSES
        # (else PLATEAU's usage, when it says a class or a subtype; else Overture's)
        known = USAGE_ON and _usage_class(usage[j], structure[j]) != ("", "")
        if fine or (not known and not new["class"][j] and (cls or sub)):
            new["class"][j], new["subtype"][j] = cls, sub
        if not new["roof_shape"][j] and theirs("roof_shape", i):
            new["roof_shape"][j] = theirs("roof_shape", i)
            new["roof_orientation"][j] = theirs("roof_orientation", i)
            feats.attrs["roof_height"][j] = number("roof_height", i)
            feats.attrs["roof_direction"][j] = number("roof_direction", i)
        for k in ("roof_material", "roof_color", "facade_material", "facade_color"):
            new[k][j] = new[k][j] or theirs(k, i)
    for k, v in new.items():
        feats.attrs[k] = mapgeom.text_column(v)


def _uncovered(existing, feats, covered, frame, cell=_COVER_CELL_M):
    """covered (_covered: by a PLATEAU building's box) without the Overture buildings PLATEAU has nothing for: the
    centre in no outline and under _REPLACED_SHARE of the area on any (beside an L-shaped or a slanting block: 38-117 a
    cell in Fukuoka's, Kitakyushu's and Kanazawa's centres were dropped so, up to 1,300 m2, and left a gap)."""
    out = covered.copy()
    cx, cy = existing.outer_centres(frame)
    grid, p_boxes = {}, feats.boxes(frame).tolist()
    for j, (x0, y0, x1, y1) in enumerate(p_boxes):
        if np.isfinite([x0, y0, x1, y1]).all():
            for ix in range(int(x0 // cell), int(x1 // cell) + 1):
                for iy in range(int(y0 // cell), int(y1 // cell) + 1):
                    grid.setdefault((ix, iy), []).append(j)
    xy, o_xy = feats.xy_in(frame).tolist(), existing.xy_in(frame).tolist()
    rings = {}

    def on_plateau(x, y):
        for j in grid.get((int(x // cell), int(y // cell)), ()):
            x0, y0, x1, y1 = p_boxes[j]
            if x0 <= x <= x1 and y0 <= y <= y1:
                if j not in rings:
                    rings[j] = _outer_rings(feats, xy, j)
                if any(_inside(x, y, r) for r in rings[j]):
                    return True
        return False

    boxes = existing.boxes(frame).tolist()
    for i in np.flatnonzero(covered).tolist():
        if on_plateau(float(cx[i]), float(cy[i])):
            continue
        own = _outer_rings(existing, o_xy, i)
        x0, y0, x1, y1 = boxes[i]
        at = [((k + 0.5) / _SAMPLES) for k in range(_SAMPLES)]
        pts = [(x0 + u * (x1 - x0), y0 + v * (y1 - y0)) for u in at for v in at]
        pts = [p for p in pts if any(_inside(p[0], p[1], r) for r in own)]
        if pts and sum(on_plateau(*p) for p in pts) < _REPLACED_SHARE * len(pts):
            out[i] = False
    return out


def _detailed(existing, feats, geojson, match, frame):
    """(rows, domes): {Overture row: PLATEAU row} of the buildings Overture maps in parts (has_parts) and PLATEAU as one
    outline with no parts of its own. rows: Overture's stays, with its parts (its id is what they name), in place of
    PLATEAU's. (Where PLATEAU has an outline for each part, most of them, PLATEAU's stay.) domes: a mapped dome, whose
    parts would be drawn flat: PLATEAU's stays on Overture's outline (Fukuoka's dome was a 65,000 m2 block 85 m high,
    its terrace included)."""
    import buildings            # (lazy, as in _inherit)
    rows, domes = {}, {}
    has = existing.attrs.get("has_parts")
    if has is None or not np.any(has):
        return rows, domes
    with_parts = {str(f.get("properties", {}).get("id", "")) for f in geojson.get("features", ())
                  if f.get("properties", {}).get("parts")}
    px, py = feats.outer_centres(frame)
    boxes, o_xy = existing.boxes(frame).tolist(), existing.xy_in(frame).tolist()
    for i in np.flatnonzero(has).tolist():
        js = np.flatnonzero(match == i).tolist()
        if len(js) != 1 or str(feats.attrs["src_record"][js[0]]) in with_parts:
            continue
        if str(existing.attrs["roof_shape"][i] if "roof_shape" in existing.attrs else "").lower() in buildings.DOME_ROOFS:
            domes[i] = js[0]
            continue
        x0, y0, x1, y1 = boxes[i]
        own = _outer_rings(existing, o_xy, i)
        near = np.flatnonzero((px >= x0) & (px <= x1) & (py >= y0) & (py <= y1)).tolist()
        if [j for j in near if any(_inside(float(px[j]), float(py[j]), r) for r in own)] in ([], js):
            rows[i] = js[0]
    return rows, domes


def _reshaped(feats, existing, domes):
    """feats with the PLATEAU rows of domes ({Overture row: PLATEAU row}) on the Overture outlines."""
    take = {j: i for i, j in domes.items()}
    out = mapgeom.build(feats.layer, feats.ids, [
        (existing.kind[take[j]], existing.parts(take[j])) if j in take else (feats.kind[j], feats.parts(j))
        for j in range(len(feats))])
    out.attrs.update(feats.attrs)
    return out


def _fill_from(kept, pairs, feats):
    """A copy of the kept Overture buildings with what PLATEAU knows of some (pairs: [(row of kept, PLATEAU row)]) and
    they do not say. Not num_floors: with a height over them the parts without one would be raised to it (tile_buildings' outline_h)."""
    kept = copy.copy(kept)      # (_select gives the layer itself where every row stays)
    kept.attrs = dict(kept.attrs)
    text = ("class", "subtype", "name", "roof_shape", "roof_color", "facade_color")
    for k in [k for k in text if k in kept.attrs]:
        col = kept.attrs[k].tolist()
        for i, j in pairs:
            col[i] = col[i] or str(feats.attrs[k][j])
        kept.attrs[k] = mapgeom.text_column(col)
    if "height" in kept.attrs:
        h = kept.attrs["height"].copy()
        for i, j in pairs:
            if not np.isfinite(h[i]) and feats.attrs["height"][j] > 0:
                h[i] = feats.attrs["height"][j]
        kept.attrs["height"] = h
    return kept


def _roll(key):
    """A number in [0, 1) of a string, the same in every process."""
    return int.from_bytes(hashlib.blake2b(key.encode(), digest_size=8).digest(), "big") / 2.0 ** 64


def _roofs(feats, geojson, frame):
    """A roof_shape for feats' PLATEAU rows that have none (no LOD2 shape, no rise, no parts, nothing from Overture):
    flat / hipped / gabled in ROOF_FLAT's shares for their structure and size, chosen by the building's id. Shops and
    offices too: plan() predicts them all flat, but keeps a shopfront under a roof it is given (13 % of the wooden ones
    are flat). Not for sheds, halls and churches (plan()'s own rules), nor where the structure is unknown."""
    import buildings            # (lazy, as in _inherit)
    own_rules = (buildings.SHED_CLASSES | buildings.INDUSTRIAL_CLASSES | buildings.BARN_CLASSES
                 | set(buildings.CHURCH_CLASSES) | buildings.GREENHOUSE_CLASSES | {"parking"})
    with_parts = {str(f.get("properties", {}).get("id", "")) for f in geojson.get("features", ())
                  if f.get("properties", {}).get("parts")}
    shapes = feats.attrs["roof_shape"].tolist()
    cls, ids = feats.attrs["class"].tolist(), feats.attrs["src_record"].tolist()
    structure, rise = feats.attrs["_structure"].tolist(), feats.attrs["roof_height"].tolist()
    floors = feats.attrs["num_floors"]
    floors = np.where(np.isfinite(floors), floors, np.round(feats.attrs["height"] / _FLOOR_M)).tolist()     # (or NaN)
    boxes = feats.boxes(frame).tolist()
    xy = feats.xy_in(frame).tolist()
    for j, shape in enumerate(shapes):
        flat = ROOF_FLAT.get(structure[j])          # (NaN: unknown)
        if shape or flat is None or np.isfinite(rise[j]) or ids[j] in with_parts or cls[j].lower() in own_rules:
            continue
        x0, y0, x1, y1 = boxes[j]
        if not max(x1 - x0, y1 - y0) < _ROOF_LONG_M:
            continue
        area = _area(_outer_rings(feats, xy, j))
        if not _ROOF_M2[0] <= area <= _ROOF_M2[1]:
            continue
        share = flat[area >= ROOF_LARGE_M2]
        for least, tall, light in ROOF_FLAT_TALL:
            if floors[j] >= least and (light or structure[j] not in _LIGHT):
                share = max(share, tall)
        if _roll(f"{ids[j]}|roof") < share:
            shapes[j] = "flat"
        else:
            shapes[j] = "hipped" if _roll(f"{ids[j]}|hip") < ROOF_HIPPED else "gabled"
    feats.attrs["roof_shape"] = mapgeom.text_column(shapes)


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
        geojson = _geojson(path)
        feats = _features_from_geojson(geojson, "buildings")
        if feats is None or len(feats) == 0:
            return existing_feats
        feats = feats.localize(frame)
        kept, detailed, domes, stay = None, {}, {}, None
        if existing_feats is not None and len(existing_feats):
            # keep the Overture buildings whose centre is not inside a PLATEAU footprint
            p_boxes = feats.boxes(frame)
            o_cx, o_cy = existing_feats.outer_centres(frame)
            covered = _covered(np.stack([o_cx, o_cy], 1), p_boxes)
            if INHERIT_ON:
                match = _match(existing_feats, feats, frame)
                _inherit(feats, existing_feats, match, frame)
                detailed, domes = _detailed(existing_feats, feats, geojson, match, frame)
                covered = _uncovered(existing_feats, feats, covered, frame)
                covered[list(detailed)] = False
            stay = np.flatnonzero(~covered)
            kept = _select(existing_feats, ~covered)
        if STORES_ON and USAGE_ON:
            _stores(feats, frame)
        if SURVEYED_ON:
            feats.attrs["_surveyed"] = np.ones(len(feats), np.float32)
        if ROOFS_ON:                        # (after _inherit: an Overture roof goes first)
            _roofs(feats, geojson, frame)
        if detailed:
            kept = _fill_from(kept, [(int(np.searchsorted(stay, i)), j) for i, j in detailed.items()], feats)
        if domes:
            feats = _reshaped(feats, existing_feats, domes)
        if detailed:
            drop = np.zeros(len(feats), bool)
            drop[list(detailed.values())] = True
            feats = _select(feats, ~drop)
            if feats is None:
                feats, kept = kept, None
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
