"""Japan's one-way carriageways kept at their lanes' width where upstream paired them with their own continuation
(the user, 2026-11-27 at Kokura: "道幅が狭いところ").

roads.road_specs (earthfast's pairing of nameless one-way pieces, specs.rs) caps two nameless one-way roads of a dual
class that run "side by side" so that they do not overlap. Its side-by-side test measures each sample's distance to the
other polyline, ends included: a 10 m piece carrying the same carriageway on past a junction (OSM splits a way at every
crossing) lies 0-10 m from the other's end, "5 m apart" on average, and the three-lane carriageway it continues was
capped to 4.7 m, its markings two lanes in a road one lane wide (Kokura, Heiwadori's northbound way by the monorail).

    fix(feats, specs) -> specs with such a capped piece back at its own width

Inside Japan (gsidem.in_japan at the cell's middle) only, on road_specs' way out (the remembered specs are upstream's).
A piece is re-measured where its width is under MIN_LANE_W a lane (lanes known) and it is nameless, one-way, of a
dual class: a partner counts only where a sample's nearest point on it lies inside it (not at its ends), parallel
within DUAL_ANGLE_DEG, DUAL_GAP_M apart, over DUAL_SHARE of the shorter one. Its width is the class's carriageway for
its lanes again (roads.carriageway), capped (roads.dual_cap) against such true partners only.
"""
import math
import os

import numpy as np

VERSION = 5                     # (mapdata.versions()' "jproads")
MIN_LANE_W = 2.6                # m a lane under which a capped piece is re-measured
STEP_M = 4.0
# A motorway's one-way carriageway no wider than Japan builds them (the Road Structure Ordinance: 3.5 m a lane, the
# shoulders 2.5 + 1.25 m, an urban expressway's 1.25 + 0.75 m). Upstream's 14 m for two lanes is a US interstate's; capped
# where the other carriageway is near in the same map cell only, the expressway by Fukuoka's dome (33.5958 N 130.3590 E,
# the user 2026-12-22) kept it on one side and stood 3 m into the other side's lanes. A road's own numbers decide here, so
# every cell gives it one width.
MOTORWAY_ON = os.environ.get("BNE_JP_MOTORWAY_W", "on") != "off"
LANE_W = 3.5
SHOULDERS_W = 3.75              # m, both together
SHOULDERS_BRIDGE_W = 2.0        # ... of a road with a viaduct on it
SHOULDERS_RAMP_W = 3.0          # ... of a ramp
RAMP_LANES = 2                  # a ramp's lanes on a bridge at most: more are its toll plaza's booths, mapped on the ramp's
                                # whole length (Kurosaki, 33.8673 N 130.7655 E: five, 20 m between two decks 20 m apart)
# Ramps side by side no wider than the room between them: Kurosaki's on and off ramps (33.8673 N 130.7655 E, one viaduct,
# 6.7 m apart) were 10 and 6.5 m wide, each 1.5-2 m into the other's lanes for 270 m.
RAMP_ROOM_ON = os.environ.get("BNE_JP_RAMP_ROOM", "on") != "off"
RAMP_MIN_W = 5.0                # m: a one-lane ramp at least (a lane and its shoulders)
RAMP_LANE_MIN = 2.75            # m a lane, and the shoulders' least: fewer lanes where they do not fit
RAMP_EDGE_MIN = 1.0
# A ramp diving under the expressway beside it, moved off it: at Kurosaki (33.8674 N 130.7659 E) OpenStreetMap's lines
# are 6.25 m apart where the ramp is 0-3 m below, too near for both, and the ramp's deck cut the expressway's (its
# parapet stood in its lanes). Only the decks' lines, only where one is under the other: a merge (one height) stays.
DIVE_ON = os.environ.get("BNE_JP_RAMP_DIVE", "on") != "off"
DIVE_CLEAR_M = 0.45             # m between the two decks' edges (the parapet's)
DIVE_MAX_M = 1.75               # m a ramp is moved at most
DIVE_NEAR_M = (4.0, 5.0)        # centre gap: not moved under the first (one surface there), wholly from the second
DIVE_DZ_M = (0.3, 1.2)          # m below: not moved under the first, wholly from the second
DIVE_DEEP_M = (3.0, 4.0)        # m below: wholly under the first, not from the second (it passes under)
DIVE_PARALLEL = 0.9             # cos of the angle between them at least
DIVE_RATE = 0.1                 # m sideways a metre along at most: the shift is eased to nothing at this rate
END_T = 0.02                    # a nearest point within this share of a segment's ends of the partner's ends: an end


def _in_japan(feats):
    import japanmods
    g = japanmods.gsidem()
    if g is None or not len(feats.lonlat):
        return False
    lon, lat = (float(v) for v in np.mean(feats.lonlat, axis=0))
    return bool(g.in_japan(lat, lon))


def _xy(feats, i, lat0, lon0):
    ll = np.asarray(feats.parts(i)[0][0], np.float64)
    kx = 111320.0 * math.cos(math.radians(lat0))
    return np.stack([(ll[:, 0] - lon0) * kx, (ll[:, 1] - lat0) * 110540.0], 1)


def _samples(xy):
    seg = np.hypot(*np.diff(xy, axis=0).T)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    if s[-1] < 1.0:
        return None, None
    t = np.linspace(0.0, s[-1], max(2, int(s[-1] / STEP_M) + 1))
    p = np.stack([np.interp(t, s, xy[:, 0]), np.interp(t, s, xy[:, 1])], 1)
    k = np.clip(np.searchsorted(s, t, side="right") - 1, 0, len(seg) - 1)
    d = np.diff(xy, axis=0)[k]
    n = np.hypot(*d.T)
    return p, d / np.where(n > 0, n, 1.0)[:, None]


def motorway_width(lanes, link, bridge):
    """The widest (m) a one-way carriageway of a motorway or its ramp with this many lanes is drawn. Pure."""
    return LANE_W * float(lanes) + (SHOULDERS_RAMP_W if link else SHOULDERS_BRIDGE_W if bridge else SHOULDERS_W)


def motorway_widths(feats, specs):
    """specs with the one-way motorways and their ramps no wider than motorway_width, a new list where one changed. A
    bridge by the map's own tag: the final ranges need the specs of the cells round this one, still being made here."""
    if not MOTORWAY_ON or not _in_japan(feats):
        return specs
    import roads as roadsmod
    out = None
    for i, sp in enumerate(specs):
        if sp is None or sp.cls != "motorway" or not sp.oneway or not sp.lanes:
            continue
        n = min(sp.lanes, RAMP_LANES) if sp.link else sp.lanes
        if float(sp.width) <= motorway_width(n, sp.link, True) + 0.05:
            continue
        bridge = any(r[2] == "bridge" for r in roadsmod.tag_level_ranges(feats, i))
        n = n if bridge else sp.lanes
        w = motorway_width(n, sp.link, bridge)
        if float(sp.width) > w + 0.05:
            if out is None:
                out = list(specs)
            out[i] = sp._replace(width=w, lanes=n)
    return ramp_rooms(feats, specs if out is None else out)


def ramp_room(gap, w, other, other_ramp, median=0.6):
    """The width (m) of a ramp w wide with a carriageway other wide beside it, gap between their centre lines: both ramps
    share the room (the narrower keeps its own width where it has less than half), a main road's stays. Pure."""
    room = 2.0 * (gap - median)
    if other_ramp:
        got = max(room - other, room / 2.0)
    else:
        got = room - other
    return min(w, max(got, RAMP_MIN_W))


def ramp_rooms(feats, specs):
    """specs with the motorway ramps no wider than the room beside the one-way motorway carriageways they run along
    (beside: most of the shorter one), both on a viaduct or both not; next to a main carriageway only a ramp of two lanes
    or more (a one-lane ramp there is a merge, its lane running into the main ones). A new list where one changed."""
    if not RAMP_ROOM_ON:
        return specs
    import roads as roadsmod
    cand = [i for i, sp in enumerate(specs) if sp is not None and sp.cls == "motorway" and sp.oneway and sp.lanes]
    if len(cand) < 2 or not any(specs[i].link for i in cand):
        return specs
    lon0, lat0 = (float(v) for v in np.mean(feats.lonlat, axis=0))
    xy = {i: _xy(feats, i, lat0, lon0) for i in cand}
    bridge = {i: any(r[2] == "bridge" for r in roadsmod.tag_level_ranges(feats, i)) for i in cand}
    out = None
    for i in cand:
        sp = specs[i]
        if not sp.link:
            continue
        w, lo, hi = float(sp.width), xy[i].min(0) - 25.0, xy[i].max(0) + 25.0
        for j in cand:
            o = specs[j]
            if j == i or bridge[i] != bridge[j] or (not o.link and sp.lanes < 2):
                continue
            if (xy[j].max(0) < lo).any() or (xy[j].min(0) > hi).any():
                continue
            gap = beside(xy[i], xy[j])
            if gap is not None:
                w = min(w, ramp_room(gap, float(sp.width), float(o.width), bool(o.link), roadsmod.DUAL_MIN_MEDIAN_M))
        if w < float(sp.width) - 0.05:
            if out is None:
                out = list(specs)
            n = max(1, min(int(sp.lanes), int((w - RAMP_EDGE_MIN) / RAMP_LANE_MIN)))
            out[i] = sp._replace(width=w, lanes=n)
    return specs if out is None else out


def beside(a, b, gap=(4.0, 45.0), share=0.6, cos_par=math.cos(math.radians(25.0))):
    """The median centre gap (m) of polylines a, b (k, 2) m where they run side by side (each sample of the shorter one
    nearest to the inside of the other, parallel, gap apart, over share of it); None where they do not."""
    la, lb = (float(np.hypot(*np.diff(x, axis=0).T).sum()) for x in (a, b))
    p_line, q_line = (a, b) if la <= lb else (b, a)
    p, tp = _samples(p_line)
    if p is None or len(q_line) < 2:
        return None
    qa, qb = q_line[:-1], q_line[1:]
    d = qb - qa
    L = np.einsum("ij,ij->i", d, d)
    ok = []
    for pt, tv in zip(p, tp):
        t = np.einsum("ij,ij->i", pt - qa, d) / np.where(L > 0, L, 1.0)
        tc = np.clip(t, 0.0, 1.0)
        dist = np.hypot(*(pt - (qa + tc[:, None] * d)).T)
        j = int(np.argmin(dist))
        at_end = (j == 0 and t[j] < END_T) or (j == len(d) - 1 and t[j] > 1.0 - END_T)
        if at_end or not (gap[0] <= dist[j] <= gap[1]):
            continue
        u = d[j] / max(math.sqrt(L[j]), 1e-9)
        if abs(float(u @ tv)) >= cos_par:
            ok.append(float(dist[j]))
    return float(np.median(ok)) if ok and len(ok) >= share * len(p) else None


JUNCTION_SHARE = 0.6            # a piece this much inside PLATEAU's junction areas (sectionType 4) ...
JUNCTION_MAX_M = 60.0           # ... and no longer: a piece across a junction
JUNCTION_STEP_M = 2.0


def _ramp(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def dive_shifts(decks, lines):
    """{deck index: (k,) m, + left of its line} for the motorway ramps among decks [(fid, spec, pts, lon)] that run
    beside and under a motorway carriageway; lines[i]: deck i's line (k, 3) as drawn so far. Each vertex's shift comes
    from the two lines round it alone (gap, height, direction), so the tiles either side of a seam agree."""
    if not DIVE_ON:
        return {}
    main = [np.asarray(lines[i], np.float64)[:, :3] for i, d in enumerate(decks)
            if d[1].cls == "motorway" and not d[1].link and len(lines[i]) >= 2]
    widths = [float(d[1].width) for d in decks if d[1].cls == "motorway" and not d[1].link]
    out = {}
    if not main:
        return out
    for i, d in enumerate(decks):
        sp = d[1]
        p = np.asarray(lines[i], np.float64)
        if sp.cls != "motorway" or not sp.link or len(p) < 2:
            continue
        t = np.gradient(p[:, :2], axis=0)
        t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
        best = np.zeros(len(p))
        for q, w in zip(main, widths):
            a, ab = q[:-1], np.diff(q, axis=0)
            L = np.maximum((ab[:, :2] * ab[:, :2]).sum(1), 1e-9)
            u = np.clip(((p[:, None, :2] - a[None, :, :2]) * ab[None, :, :2]).sum(2) / L, 0.0, 1.0)
            v = p[:, None, :2] - (a[None, :, :2] + u[:, :, None] * ab[None, :, :2])
            r = np.hypot(v[:, :, 0], v[:, :, 1])
            j = r.argmin(1)
            k = np.arange(len(p))
            r, v, u = r[k, j], v[k, j], u[k, j]
            dz = a[j, 2] + u * ab[j, 2] - p[:, 2]
            along = np.abs((ab[j, :2] * t).sum(1)) / np.sqrt(L[j])
            need = np.clip((w + float(sp.width)) / 2.0 + DIVE_CLEAR_M - r, 0.0, DIVE_MAX_M)
            need *= (_ramp(r, *DIVE_NEAR_M) * _ramp(dz, *DIVE_DZ_M) * (1.0 - _ramp(dz, *DIVE_DEEP_M))
                     * (along >= DIVE_PARALLEL))
            side = np.sign(v[:, 1] * t[:, 0] - v[:, 0] * t[:, 1])          # (+: the ramp is on its own left of it)
            got = need * side
            best = np.where(np.abs(got) > np.abs(best), got, best)
        if (np.abs(best) > 0.05).any():
            s = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))))
            fall = DIVE_RATE * np.abs(s[:, None] - s[None, :])          # (each vertex's need, eased both ways)
            out[i] = (np.maximum((np.maximum(best, 0.0)[None, :] - fall).max(1), 0.0)
                      - np.maximum((np.maximum(-best, 0.0)[None, :] - fall).max(1), 0.0))
    return out


def fix(feats, specs):
    """specs with Japan's wrongly capped one-way pieces at their own width, and the pieces across a junction without a
    median or sidewalks (junction_pieces), a new list where one changed."""
    if feats is None or not len(specs) or not _in_japan(feats):
        return specs
    return junction_pieces(feats, motorway_widths(feats, _fix_widths(feats, specs)))


def _junction_polys(feats):
    """PLATEAU's junction areas (sectionType 4) of feats' cell, [(ring (k, 2) m, lo, hi)] in metres from the layer's
    mean point, or None without converted data."""
    import japanmods
    pt = japanmods.plateau_tran()
    if pt is None:
        return None
    lon0, lat0 = (float(v) for v in np.mean(feats.lonlat, axis=0))
    data = pt._cell(*pt.cell_of(lat0, lon0))
    if data is None:
        return None
    return [(xy, lo, hi) for sect, xy, lo, hi in pt._polys_local(data, lat0, lon0) if sect == 4], (lat0, lon0)


def inside_share(line, polys, step=JUNCTION_STEP_M):
    """The share of polyline line (k, 2) m inside the polygons [(ring, lo, hi)], sampled every step m."""
    import plateau_tran as pt
    seg = np.hypot(*np.diff(line, axis=0).T)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    if s[-1] <= 0:
        return 0.0
    at = np.linspace(0.0, s[-1], max(2, int(s[-1] / step) + 1))
    pts = np.stack([np.interp(at, s, line[:, 0]), np.interp(at, s, line[:, 1])], 1)
    n = 0
    for p in pts:
        for xy, lo, hi in polys:
            if lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1] and pt._inside(xy, p):
                n += 1
                break
    return n / len(pts)


def junction_pieces(feats, specs):
    """specs with the car-road pieces mostly inside PLATEAU's junction areas (JUNCTION_SHARE, at most JUNCTION_MAX_M:
    OpenStreetMap's short pieces across a crossing) without a median or sidewalks (sides ()): Hakata's Chikushi-dori
    pieces across the Sumiyoshi-dori junction, a divided pair 7.7 m apart, drew a curbed median across the junction's
    middle (the user, 2026-11-27: "道がふさがれています"); the junction's surface is the approaches' road."""
    import roads as roadsmod
    got = _junction_polys(feats)
    if got is None or not got[0]:
        return specs
    polys, (lat0, lon0) = got
    out = None
    for i, sp in enumerate(specs):
        if sp is None or sp.kind not in roadsmod.BUILT or sp.cls in ("footway", "path", "steps", "cycleway"):
            continue
        if not (sp.median or roadsmod.has_sidewalks(sp)):
            continue
        line = _xy(feats, i, lat0, lon0)
        if float(np.hypot(*np.diff(line, axis=0).T).sum()) > JUNCTION_MAX_M:
            continue
        if inside_share(line, polys) < JUNCTION_SHARE:
            continue
        if out is None:
            out = list(specs)
        out[i] = sp._replace(median=None, sides=())
    return specs if out is None else out


def _fix_widths(feats, specs):
    """specs with Japan's wrongly capped one-way pieces at their own width (a new list where one changed)."""
    import roads as roadsmod
    name = feats.attrs.get("name")
    cand = []
    for i, sp in enumerate(specs):
        if sp is None or not sp.oneway or sp.link or sp.cls not in roadsmod.DUAL_CLASSES or sp.cls == "motorway":
            continue
        if name is not None and str(name[i]):
            continue
        cand.append(i)
    narrow = [i for i in cand if specs[i].lanes and float(specs[i].width) < MIN_LANE_W * float(specs[i].lanes)]
    if not narrow:
        return specs
    lon0, lat0 = (float(v) for v in np.mean(feats.lonlat, axis=0))
    xy = {}

    def line(i):
        if i not in xy:
            xy[i] = _xy(feats, i, lat0, lon0)
        return xy[i]
    out = None
    for i in narrow:
        a = line(i)
        lo, hi = a.min(0) - 50.0, a.max(0) + 50.0
        sp = specs[i]
        w = roadsmod.carriageway(sp.cls, sp.kind, sp.urban, None, True, sp.lanes, sp.link)
        if not np.isfinite(w):
            continue
        for j in cand:
            if j == i or specs[j].cls != specs[i].cls:
                continue
            b = line(j)
            if (b.max(0) < lo).any() or (b.min(0) > hi).any():
                continue
            gap = beside(a, b, roadsmod.DUAL_GAP_M, roadsmod.DUAL_SHARE,
                         math.cos(math.radians(roadsmod.DUAL_ANGLE_DEG)))
            if gap is not None and (w + float(specs[j].width)) / 2.0 + roadsmod.DUAL_MIN_MEDIAN_M > gap:
                w = min(w, roadsmod.dual_cap(gap, w, sp.lanes, specs[j].lanes))     # (a true other carriageway)
        if w > sp.width + 0.05:
            if out is None:
                out = list(specs)
            out[i] = sp._replace(width=float(w))
    return specs if out is None else out
