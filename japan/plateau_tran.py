#!/usr/bin/env python3
"""Lane counts of Japan's streets from PLATEAU's road areas (the user, 2026-11-27 at Kokura: "道こんなに狭くて細くはない";
Overture / OpenStreetMap give most streets no lane count, so a 41 m avenue under the monorail drew as two narrow
tertiary one-way roads).

PLATEAU's tran:Road (LOD1) is the road's whole area, kerb line to kerb line with the sidewalks and the median, one
polygon per piece between junctions (sectionType 4 "交差部" the junctions themselves). Its heights are 0 and it has no
lanes (PLATEAU_DATA.md §0.1), but its width is the street's.

    # convert a city's tran polygons into per-cell files (japan/plateau_tran_data/14/<x>/<y>.npz, git-ignored)
    .venv/Scripts/python.exe japan/plateau_tran.py japan/plateau/40100_kitakyushu-shi_city_2020_citygml_7_op.zip

At run time (mapdata's roads decode, after the OpenStreetMap lane tags): every car road of a converted cell without a
lane count gets one, measured: every STEP m along it (END_SKIP m from its ends), the road-area polygon (not a junction)
that holds the point, and the distances along the road's normal to its edges either side: their sum is the area's
width W, their half difference the way's offset from the area's middle. Medians over the samples, then
- a one-way way off the middle (|offset| > DUAL_OFFSET x W: one carriageway of a dual road): its carriageway is twice
  the smaller of (W/2 - sidewalk - |offset|) and (|offset| - MEDIAN_MIN / 2);
- else the carriageway is W less two sidewalks (none on a street under NO_WALK_W);
sidewalk = WALK_SHARE x W within WALK_MIN..WALK_MAX, lanes = carriageway / LANE_W rounded, 1..MAX_LANES (a two-way
way's to an even count, one under 1.5 lanes). Kokura's
小倉停車場線 (OpenStreetMap: lanes=3 each way) measures W 41.4 m, offset 7-9 m: 3 lanes.

A two-way street the lanes draw narrower than its measured carriageway by more than WIDEN_MIN m also gets a width rule
(feats.rules["width"], as Overture's: roads.carriageway takes it over the lanes' width) of that carriageway, at most
lanes x LANE_W + WIDEN_MAX (a plaza's or a forecourt's area is no street): Kokura's back streets are 4-6 m between
their kerbs, one lane drew 3.0 m (half of the measured two-way streets there drew over 1 m narrower).
"""
import argparse
import json
import math
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("BNE_PLATEAU_TRAN_DATA") or os.path.join(HERE, "plateau_tran_data")
ZOOM = 14
_GML = "{http://www.opengis.net/gml}"
_TRAN = "{http://www.opengis.net/citygml/transportation/2.0}"
PAD_DEG = 0.0006                # a polygon is written to every cell its box comes this near (~60 m)

STEP = 6.0
END_SKIP = 10.0
MIN_SAMPLES = 3
REACH = 45.0                    # m searched either side
DUAL_OFFSET = 0.12
WALK_SHARE, WALK_MIN, WALK_MAX = 0.15, 2.0, 6.5
NO_WALK_W = 8.0
MEDIAN_MIN = 2.0
LANE_W = 3.75                   # (a lane with its share of the edge lines and gutters)
MAX_LANES = 5
CLASS_MAX = {"tertiary": 4, "unclassified": 2, "residential": 2, "living_street": 1}  # (a plaza or a wide verge: no more)
CAR = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"}
WIDEN_MIN = 1.0                 # m a two-way street's measured carriageway is over the lanes' width before it is kept
WIDEN_MAX = 2.5                 # m it may be over lanes x LANE_W at most
VERSION_KEY = 8                 # bump when the rule changes (with the data's manifest version: cache keys); 8: the
                                # level ranges road_specs made in _widths no longer kept (the cells' facts made again)


# ------------------------------------------------------------------------------------------------ cells
def cell_of(lat, lon, z=ZOOM):
    n = 1 << z
    x = int(math.floor((lon / 360.0 + 0.5) * n))
    y = int(math.floor((0.5 - math.asinh(math.tan(math.radians(lat))) / (2 * math.pi)) * n))
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


# ------------------------------------------------------------------------------------------------ convert
def read_zip(zip_path):
    """[(sectionType int, ring (k, 2) lon / lat)] of a PLATEAU zip's tran:Road polygons."""
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if "/tran/" not in name or not name.endswith(".gml"):
                continue
            root = ET.fromstring(z.read(name))
            for road in root.iter(f"{_TRAN}Road"):
                st = [e.text for e in road.iter() if e.tag.endswith("sectionType") and e.text]
                code = int(st[0]) if st and st[0].strip().isdigit() else 0
                for poly in road.iter(f"{_GML}Polygon"):
                    pos = poly.find(f"{_GML}exterior/{_GML}LinearRing/{_GML}posList")
                    if pos is None or not pos.text:
                        continue
                    v = np.array([float(t) for t in pos.text.split()], np.float64)
                    v = v[: len(v) // 3 * 3].reshape(-1, 3)
                    if len(v) >= 4:
                        out.append((code, np.stack([v[:, 1], v[:, 0]], 1)))
    return out


def write_cells(polys, data_dir=DATA_DIR):
    """Per z14 cell npz files (rings: concatenated lon / lat, off: ring offsets, sect: sectionType), merged with what a
    file had (another city's polygons). The cells written."""
    by = {}
    for code, ring in polys:
        lo0, la0 = ring.min(0) - PAD_DEG
        lo1, la1 = ring.max(0) + PAD_DEG
        x0, y1 = cell_of(la0, lo0)
        x1, y0 = cell_of(la1, lo1)
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                by.setdefault((cx, cy), []).append((code, ring))
    for (cx, cy), items in by.items():
        path = os.path.join(data_dir, str(ZOOM), str(cx), f"{cy}.npz")
        if os.path.isfile(path):
            with np.load(path) as z:
                old_r, old_o, old_s = z["rings"], z["off"], z["sect"]
            items = [(int(old_s[i]), old_r[old_o[i]:old_o[i + 1]]) for i in range(len(old_s))] + items
            seen, uniq = set(), []
            for code, ring in items:
                k = (code, ring.shape, round(float(ring[0, 0]), 7), round(float(ring[0, 1]), 7), round(float(ring.sum()), 5))
                if k not in seen:
                    seen.add(k)
                    uniq.append((code, ring))
            items = uniq
        off = np.cumsum([0] + [len(r) for _, r in items]).astype(np.int64)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        np.savez_compressed(path, rings=np.concatenate([r for _, r in items]), off=off,
                            sect=np.array([c for c, _ in items], np.int16))
    return len(by)


def _manifest():
    try:
        with open(os.path.join(DATA_DIR, "manifest.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"version": 0, "cities": []}


VERSION = int(_manifest().get("version", 0))


# ------------------------------------------------------------------------------------------------ measure
_cells = {}


def _cell(x, y):
    k = (x, y)
    if k not in _cells:
        path = os.path.join(DATA_DIR, str(ZOOM), str(x), f"{y}.npz")
        got = None
        if os.path.isfile(path):
            with np.load(path) as z:
                got = (z["rings"], z["off"], z["sect"])
        if len(_cells) > 64:
            _cells.clear()
        _cells[k] = got
    return _cells[k]


def has_cell(key):
    return VERSION > 0 and _cell(int(key.x), int(key.y)) is not None


class _Polys(list):
    """_polys_local's list with its boxes as arrays (boxes()): measure() asks which hold a point, thousands of times."""

    def boxes(self):
        """(lo (n, 2), hi (n, 2), may (n,): no junction)."""
        got = self.__dict__.get("_boxes")
        if got is None:
            got = self._boxes = (np.array([p[2] for p in self], np.float64).reshape(-1, 2),
                                 np.array([p[3] for p in self], np.float64).reshape(-1, 2),
                                 np.array([p[0] != 4 for p in self], bool))
        return got


def _polys_local(data, lat0, lon0):
    """_Polys [(sect, ring (k, 2) metres east / north of lat0, lon0, its bbox)]."""
    rings, off, sect = data
    kx = 111320.0 * math.cos(math.radians(lat0))
    out = _Polys()
    for i in range(len(sect)):
        r = rings[off[i]:off[i + 1]]
        xy = np.stack([(r[:, 0] - lon0) * kx, (r[:, 1] - lat0) * 110540.0], 1)
        out.append((int(sect[i]), xy, xy.min(0), xy.max(0)))
    return out


def _next(xy):
    """Each vertex's next one (np.roll(xy, -1, axis=0), a tenth of its time)."""
    return np.concatenate((xy[1:], xy[:1]))


def _inside(xy, p):
    x, y = xy[:, 0], xy[:, 1]
    x2, y2 = _next(xy).T
    c = ((y > p[1]) != (y2 > p[1])) & (p[0] < (x2 - x) * (p[1] - y) / np.where(y2 - y == 0, 1e-12, y2 - y) + x)
    return bool(np.count_nonzero(c) % 2)


def _ray(xy, p, d):
    """Distance from p along unit d to the polygon's nearest edge (REACH when none)."""
    a = xy
    b = _next(xy)
    e = b - a
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    ok = np.abs(den) > 1e-12
    w = a - p
    t = np.where(ok, (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / np.where(ok, den, 1), np.inf)
    u = np.where(ok, (w[:, 0] * d[1] - w[:, 1] * d[0]) / np.where(ok, den, 1), -1)
    hit = ok & (t > 1e-6) & (u >= 0) & (u <= 1)
    return float(t[hit].min()) if hit.any() else REACH


def measure(line, polys):
    """(median width, median offset, samples) of a road line (k, 2) metres against the local polygons; None with fewer
    than MIN_SAMPLES samples inside a road area that is no junction."""
    seg = np.hypot(*np.diff(line, axis=0).T)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    if s[-1] < 2 * END_SKIP + STEP * (MIN_SAMPLES - 1):
        return None
    # (the areas whose box the road's own box touches, then per sample those whose box holds it, in their order: every
    # area asked for every sample took 4 s of a city's cell, Yokohama's 2,000 areas, 2026-12-24)
    lo_, hi_, may = (polys if isinstance(polys, _Polys) else _Polys(polys)).boxes()
    near = np.flatnonzero(may & (lo_ <= line.max(0)).all(1) & (hi_ >= line.min(0)).all(1))
    if len(near) == 0:
        return None
    lo_, hi_ = lo_[near], hi_[near]
    W, O = [], []
    at = np.arange(END_SKIP, s[-1] - END_SKIP + 1e-9, STEP)
    pts = np.stack([np.interp(at, s, line[:, 0]), np.interp(at, s, line[:, 1])], 1)
    ks = np.clip(np.searchsorted(s, at), 1, len(line) - 1)
    ts = line[ks] - line[ks - 1]
    tls = np.hypot(ts[:, 0], ts[:, 1])
    held = (lo_[None] <= pts[:, None]).all(2) & (hi_[None] >= pts[:, None]).all(2)     # (sample, area)
    for m in np.flatnonzero((tls >= 1e-6) & held.any(1)).tolist():
        p, t = pts[m], ts[m] / tls[m]
        n = np.array([-t[1], t[0]])
        for j in near[held[m]].tolist():
            xy = polys[j][1]
            if not _inside(xy, p):
                continue
            left, right = _ray(xy, p, n), _ray(xy, p, -n)
            if left < REACH and right < REACH:
                W.append(left + right)
                O.append((left - right) / 2.0)
            break
    if len(W) < MIN_SAMPLES:
        return None
    return float(np.median(W)), float(np.median(O)), len(W)


def carriage_for(width, offset, oneway):
    """The carriageway (m) of a way in a road area `width` m wide, `offset` m off its middle."""
    walk = 0.0 if width < NO_WALK_W else min(max(WALK_SHARE * width, WALK_MIN), WALK_MAX)
    off = abs(offset)
    if oneway and off > DUAL_OFFSET * width:
        return 2.0 * min(width / 2.0 - walk - off, off - MEDIAN_MIN / 2.0)
    return width - 2.0 * walk


def lanes_for(width, offset, oneway, cls=None):
    """The lane count of a way of class cls in a road area `width` m wide, `offset` m off its middle: a two-way way's
    even (as many each way: a 12.5 m carriageway was three, Munakata's four-lane street drew 3 lanes, the user
    2026-11-27), one where it holds under two."""
    carriage = carriage_for(width, offset, oneway)
    cap = CLASS_MAX.get(cls, MAX_LANES)
    n = carriage / LANE_W
    if oneway or n < 1.5 or cap < 2:
        return int(min(cap, max(1, round(n))))
    return int(min(cap // 2 * 2, 2 * max(1, round(n / 2.0))))


def widen_to(carriage, lanes, drawn):
    """The width rule (m) of a two-way street of `lanes` drawn `drawn` m wide in a measured carriageway, or None."""
    if carriage < drawn + WIDEN_MIN:
        return None
    return float(min(carriage, lanes * LANE_W + WIDEN_MAX))


def apply(key, feats):
    """feats (a cell's roads Features) with the measured lane counts of its car roads that have none (lane_count /
    osm_lanes NaN, lane_source "plateau"); feats itself unchanged outside the converted cells."""
    if VERSION <= 0 or feats is None or not len(feats):
        return feats
    data = _cell(int(key.x), int(key.y))
    if data is None:
        return feats
    a = feats.attrs
    sub, cls = a.get("subtype"), a.get("class")
    if sub is None or cls is None:
        return feats
    n = len(feats)
    lanes = np.asarray(a.get("lane_count", np.full(n, np.nan)), np.float64).copy()
    osm = np.asarray(a.get("osm_lanes", np.full(n, np.nan)), np.float64).copy()
    src = np.asarray(a.get("lane_source", np.full(n, "", dtype="<U16")), dtype="<U16").copy()
    ow = a.get("osm_oneway")
    lat0, lon0 = float(np.mean(feats.lonlat[:, 1])), float(np.mean(feats.lonlat[:, 0]))
    kx = 111320.0 * math.cos(math.radians(lat0))
    polys = _polys_local(data, lat0, lon0)
    changed = 0
    wide = []
    short = []
    wt = feats.rules.get("width")
    has_w = set(np.asarray(wt.feature).tolist()) if wt is not None and len(wt.feature) else set()
    unmeasured = []
    for i in range(n):
        if sub[i] != "road" or cls[i] not in CAR:
            continue
        known = np.isfinite(lanes[i]) or np.isfinite(osm[i])
        parts = feats.parts(i)
        if len(parts) != 1 or len(parts[0]) != 1:
            continue
        ll = np.asarray(parts[0][0], np.float64)
        line = np.stack([(ll[:, 0] - lon0) * kx, (ll[:, 1] - lat0) * 110540.0], 1)
        got = measure(line, polys)
        if got is None:
            unmeasured.append((i, ll[0], ll[-1]))
            if not known:
                short.append((i, ll[0], ll[-1]))
            continue
        if not known:
            oneway = ow is not None and str(ow[i]) in ("yes", "1", "-1", "true")
            lanes[i] = osm[i] = lanes_for(got[0], got[1], oneway, str(cls[i]))
            src[i] = "plateau"
            changed += 1
        wide.append((i, got[0], got[1]))
    changed += _carry(feats, short, lanes, osm, src, sub, cls, ow)
    if changed:
        a["lane_count"], a["osm_lanes"], a["lane_source"] = lanes, osm, src
    if wide:
        _widths(feats, wide, np.where(np.isfinite(lanes), lanes, osm), unmeasured, has_w)
    return feats


def _key(p):
    return (round(float(p[0]), 6), round(float(p[1]), 6))


def _carry(feats, short, lanes, osm, src, sub, cls, ow):
    """Lane counts (in place) for the pieces too short to measure (short [(i, first, last lon / lat)]) between two of
    their class that have one, the same at both ends (a 20 m piece of Munakata's four-lane street drew two lanes
    between its four-lane neighbours). The count of pieces given one."""
    if not short:
        return 0
    ends = {}
    for j in range(len(feats)):
        if sub[j] != "road" or cls[j] not in CAR:
            continue
        a0, b0 = feats.coord_off[feats.ring_off[feats.part_off[j]]], feats.coord_off[feats.ring_off[feats.part_off[j]] + 1]
        if b0 - a0 < 2:
            continue
        for p in (feats.lonlat[a0], feats.lonlat[b0 - 1]):
            ends.setdefault(_key(p), []).append(j)

    def one_way(j):
        return ow is not None and str(ow[j]) in ("yes", "1", "-1", "true")
    n = 0
    for i, first, last in short:
        got = []
        for p in (first, last):
            vals = {float(lanes[j]) for j in ends.get(_key(p), ()) if j != i and cls[j] == cls[i]
                    and np.isfinite(lanes[j]) and one_way(j) == one_way(i)}
            got.append(vals)
        if all(len(v) == 1 for v in got) and got[0] == got[1]:
            lanes[i] = osm[i] = got[0].pop()
            src[i] = "plateau"
            n += 1
    return n


def _widths(feats, wide, lanes, unmeasured=(), has_w=frozenset()):
    """feats' width rules with the ways of wide [(i, road area W, offset)] the lanes draw narrower than their measured
    carriageway added (widen_to): the two-way streets', and the one-way carriageways' of a divided road (out to a
    MEDIAN_MIN median: Hakata's Sumiyoshi-dori, 40 m between its buildings, its old tramway's reservation now lanes,
    drew 10 m carriageways round a 6 m raised median). Then the one-way pieces too short to measure (unmeasured [(i,
    first, last)]: inside a junction) take the narrowest rule of their street's (same name and class) pieces they
    join, along chains of them (the junction's 5 m pieces round an 8 m median were concrete blocks in its middle)."""
    import mapgeom
    import roads as roadsmod
    before = set(feats.__dict__)
    sp = roadsmod.road_specs(feats)
    # (everything road_specs left on feats dropped again: made here, before mapdata hooks the cell up to its
    # neighbours, its level ranges had none of the grade separations the cells round it found for its roads, and were
    # kept. Route 3's northbound bridge over the underpass at Joyama (33.8342 N 130.6072 E) was a road on the ground,
    # the underpass's cut across it: "the road is cut off", the user 2026-12-09)
    for k in set(feats.__dict__) - before:
        feats.__dict__.pop(k, None)
    add = {}
    for i, W, off in wide:
        s_ = sp[i] if i < len(sp) else None
        if s_ is None or not np.isfinite(s_.width) or not np.isfinite(lanes[i]):
            continue
        dual = s_.oneway and abs(off) > DUAL_OFFSET * W
        if (s_.oneway and not dual) or (not dual and i in has_w):
            continue                                # (a one-way street of its own: its lanes as they are; a mapped
                                                    # two-way width kept; a divided road's carriageway measured over
                                                    # its mapped width: Sumiyoshi-dori's width=10 for four lanes)
        w = widen_to(carriage_for(W, off, dual), int(lanes[i]), float(s_.width))
        if w is not None:
            add[i] = w
    name = feats.attrs.get("name")
    if name is not None and add:
        ends = {}
        for i, first, last in unmeasured:
            for p in (first, last):
                ends.setdefault(_key(p), []).append(i)
        for i in add:
            ll = feats.parts(i)[0][0]
            for p in (ll[0], ll[-1]):
                ends.setdefault(_key(p), []).append(i)
        for _ in range(4):                          # (a chain of junction pieces: one more link each round)
            grew = False
            for i, first, last in unmeasured:
                s_ = sp[i] if i < len(sp) else None
                if i in add or s_ is None or not s_.oneway or not str(name[i]):
                    continue
                got = [add[j] for p in (first, last) for j in ends.get(_key(p), ())
                       if j != i and j in add and str(name[j]) == str(name[i])
                       and str(feats.attrs["class"][j]) == str(feats.attrs["class"][i])]
                if got and min(got) > float(s_.width) + WIDEN_MIN:
                    add[i] = float(min(got))
                    grew = True
            if not grew:
                break
    add = sorted(add.items())
    feats.__dict__.pop("_road_specs", None)         # (made above for the drawn widths: made again with the rules)
    feats.__dict__.pop("_spec_inputs", None)
    if not add:
        return
    t = feats.rules.get("width")
    fi = np.array([i for i, _ in add], np.int32)
    val = np.array([w for _, w in add], np.float64)
    if t is not None and len(t.feature):
        keep = ~np.isin(np.asarray(t.feature, np.int32), fi)      # (the features' own rows replaced)
        fi = np.concatenate([np.asarray(t.feature, np.int32)[keep], fi])
        val = np.concatenate([np.asarray(t.value, np.float64)[keep], val])
        st = np.concatenate([np.asarray(t.start, np.float32)[keep], np.zeros(len(add), np.float32)])
        en = np.concatenate([np.asarray(t.end, np.float32)[keep], np.ones(len(add), np.float32)])
    else:
        st, en = np.zeros(len(add), np.float32), np.ones(len(add), np.float32)
    feats.rules["width"] = mapgeom.RuleTable(fi, val, st, en)


def main(argv=None):
    ap = argparse.ArgumentParser(description="PLATEAU road areas into per-cell files (lane counts at run time)")
    ap.add_argument("zips", nargs="*")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    m = _manifest()
    if a.list or not a.zips:
        print(f"version {m.get('version')}: {m.get('cities')}")
        return 0
    for zp in a.zips:
        polys = read_zip(zp)
        n = write_cells(polys)
        m.setdefault("cities", []).append({"zip": os.path.basename(zp), "polygons": len(polys), "cells": n})
        print(f"{os.path.basename(zp)}: {len(polys)} road polygons, {n} cells")
    m["version"] = int(m.get("version", 0)) + 1
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    print(f"manifest version {m['version']}: restart the server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
