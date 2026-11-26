"""Japan's monorails on their viaducts (the user, 2026-11-27 at Kokura: "モノレールの高架がない"): upstream draws no
monorail (railways.DRAWN: subways, monorails and funiculars are left out), so a straddle monorail's line stood nowhere.
Along every OpenStreetMap / Overture monorail inside Japan (gsidem.in_japan), forest rows of
japan/build_jp_props.py's pieces: a track beam every BEAM_LEN m (the chord of the line between two points BEAM_LEN apart,
its underside PIER_H over the ground smoothed along the line) and a pier every PIER_STEP m.

    rows(frame, md, box, elev) -> [[group, x, y, z, yaw, scale, height, rank]] of the road tile box's own points
    tile_lines(frame, road_layers, x0, y0) -> the monorail lines near a building tile (buildings' station lift)
    station(ring, at, area) -> (min_height, attrs) of a footprint the lines run through, lifted over the street

The piers stand off the drawn carriageways (the user, 2026-11-27: "支柱が道路の真ん中に立っていたりします"; OSM's
two tracks by Heiwadori station run 10 m apart, each 2.5 m off a carriageway's middle line): a pier on one slides along
the line up to PIER_SLIDE m, else stands beside the road with a cross arm out to the beam (PIER_ARMS, the straddle
lines' offset piers over streets; one longer than LONG_ARM paired with one from the other kerb where it can stand
there, a gate over a wide street), else is left out (the beam spans on).

A double track (two lines TWIN_MIN to TWIN_MAX m apart and parallel: OSM maps each track) stands on one T pier between
them, as the Kitakyushu line does: the line with the lesser id places it at the midpoint of its pier spot and the other
line's nearest point (slid along as above where that is on a carriageway), the other line places none there; where no
T pier stands clear, each line's own pier (the lesser id's row places both). The pieces sit at fixed arc lengths from each
line's first point, so every tile and anchor makes the same ones. Monorails outside Japan are left as upstream has them
(none).

A footprint a line runs through ROAD_THROUGH_M (a station over the street, mapped as a plain building with no height:
Heiwadori's 18 x 44 m stood on the ground across both carriageways) is lifted to STATION_FLOOR_M, its top at least
STATION_TOP_M (the beam runs through it); a large or tall one (a terminal in a station building: Kokura) stays.
"""
import math

import numpy as np

G_BEAM, G_PIER = "jp_monorail_beam", "jp_monorail_pier"
PIER_ARMS = (3.0, 6.0, 9.0, 12.0, 15.0)     # build_jp_props.PIER_ARMS: the offset piers' arms' lengths (column to beam;
                                            # 12 / 15: south of Kokura station the drawn street ran 10 m and more
                                            # either side of both lines, four piers in a row left out)
LONG_ARM = 9.0                  # a longer arm is paired with one from the other kerb where that stands (a gate)
TWIN_SPANS = (4.0, 5.0, 6.0, 7.0)   # build_jp_props.TWIN_SPANS: the T piers' spans (beam axis to beam axis)
G_PIER_TWIN = {a: "jp_monorail_pier_t%d" % a for a in TWIN_SPANS}
TWIN_MIN, TWIN_MAX = 2.5, TWIN_SPANS[-1]    # m between two lines making a double track ...
TWIN_COS = math.cos(math.radians(15.0))     # ... running this parallel
G_PIER_ARM = {a: "jp_monorail_pier_a%d" % a for a in PIER_ARMS}
BEAM_LEN = 10.0                 # build_jp_props.BEAM_LEN
BEAM_H = 1.6                    # the beam's height (its catalog height)
PIER_H = 9.5                    # build_jp_props.PIER_H: ground to the beam's underside (its catalog height)
PIER_STEP = 30.0
PIER_SLIDE = (2.0, 4.0, 6.0)    # m along the line a pier on a carriageway is tried at, either way, before an arm
PIER_CLEAR = 0.95               # m from a carriageway's drawn edge to a column's axis (its radius 0.75 and a kerb: a
                                # 2 m median holds one, as by Kokura station)
PIER_CLEAR_MIN = 0.5            # m: ... where none stands that clear, this (the column on the kerb line: medians of
                                # 1-2 m once PLATEAU widened the carriageways, 150 m of beam stood unsupported)
PIER_SIDE_STEP = 0.25           # m: the column's offset from the beam tried in these steps, up to the longest arm
DRIVE = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
         "service"}
SAMPLE_M = 10.0                 # the ground is read this often along the line ...
SMOOTH_N = 4                    # ... and averaged over this many samples either side
PAD_M = 60.0                    # the cells read round the tile

ROAD_THROUGH_M = 15.0           # (buildings.ROAD_THROUGH_M)
STATION_FLOOR_M = 6.0           # a station's underside over the street
STATION_TOP_M = PIER_H + BEAM_H + 4.0
STATION_MAX_M2 = 4000.0         # larger: a station building with the terminal in it (Kokura), left as mapped
STATION_MAX_H = 25.0            # ... or a mapped height over this


def _in_japan(frame, x, y):
    import japanmods
    g = japanmods.gsidem()
    if g is None:
        return False
    la, lo, _ = frame.enu_to_geodetic(np.array([float(x)]), np.array([float(y)]), np.zeros(1))
    return bool(g.in_japan(float(la[0]), float(lo[0])))


def _layer_lines(frame, layers, seen):
    """[(id, (k, 2) xy)] of the monorail lines of the road layers, each id once (seen)."""
    out = []
    for f in layers:
        if f is None or not len(f):
            continue
        sub, cls = f.attrs.get("subtype"), f.attrs.get("class")
        if sub is None or cls is None:
            continue
        for i in range(len(f)):
            if sub[i] != "rail" or cls[i] != "monorail":
                continue
            fid = f.ids[i]
            if fid in seen:
                continue
            seen.add(fid)
            for part in f.parts(i):
                for ringll in part:
                    ll = np.asarray(ringll, np.float64)
                    if len(ll) < 2:
                        continue
                    e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
                    out.append((fid, np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], 1)))
    return out


def _road_segments(frame, layers, seen):
    """(a (m, 2), b (m, 2), half (m,)) of the drawn car roads of the road layers (roads.road_specs' widths), each id
    once (seen)."""
    import roads as roadsmod
    A, B, H = [], [], []
    for f in layers:
        if f is None or not len(f):
            continue
        sub, cls = f.attrs.get("subtype"), f.attrs.get("class")
        if sub is None or cls is None:
            continue
        specs = None
        for i in range(len(f)):
            c = str(cls[i])
            if sub[i] != "road" or not (c in DRIVE or c.endswith("_link")) or f.ids[i] in seen:
                continue
            if specs is None:
                specs = roadsmod.road_specs(f)
            sp = specs[i] if i < len(specs) else None
            if sp is None or not np.isfinite(sp.width) or sp.width <= 0:
                continue
            seen.add(f.ids[i])
            for part in f.parts(i):
                for ringll in part:
                    ll = np.asarray(ringll, np.float64)
                    if len(ll) < 2:
                        continue
                    e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
                    xy = np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], 1)
                    A.append(xy[:-1])
                    B.append(xy[1:])
                    H.append(np.full(len(xy) - 1, float(sp.width) / 2.0))
    if not A:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
    return np.concatenate(A), np.concatenate(B), np.concatenate(H)


def clear_of(segs):
    """clear(p (2,)) -> is a column at p PIER_CLEAR off every carriageway of segs (a, b, half)?"""
    a, b, half = segs

    def clear(p, margin=PIER_CLEAR):
        if not len(a):
            return True
        d = b - a
        L = np.einsum("ij,ij->i", d, d)
        t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.where(L > 0, L, 1.0), 0.0, 1.0)
        q = a + t[:, None] * d
        return bool((np.hypot(*(p - q).T) - half >= margin).all())
    return clear


def _cells_layers(frame, md, box):
    import mapcells
    x0, y0, x1, y1 = (float(v) for v in box)
    xs = np.array([x0 - PAD_M, x1 + PAD_M, x0 - PAD_M, x1 + PAD_M])
    ys = np.array([y0 - PAD_M, y0 - PAD_M, y1 + PAD_M, y1 + PAD_M])
    la, lo, _ = frame.enu_to_geodetic(xs, ys, np.zeros(4))
    return [md.cell(key, ("roads",)).layers.get("roads")
            for key in mapcells.cells_for_bbox(float(la.min()), float(lo.min()), float(la.max()), float(lo.max()))]


def _at(xy, s, at):
    return np.stack([np.interp(at, s, xy[:, 0]), np.interp(at, s, xy[:, 1])], 1)


def _pier(xy, s, total, at, clear):
    """[(group, x, y, yaw)] of the pier for arc length at: under the beam, slid along the line, or beside the road on
    an arm (its yaw from the column toward the beam; a long one with its pair from the other kerb where that stands),
    PIER_CLEAR off the carriageways, else PIER_CLEAR_MIN; None where none stands."""
    if clear is None:
        return _pier_at(xy, s, total, at, None)
    for margin in (PIER_CLEAR, PIER_CLEAR_MIN):
        got = _pier_at(xy, s, total, at, lambda p, m=margin: clear(p, m))
        if got is not None:
            return got
    return None


def _pier_at(xy, s, total, at, clear):
    def tangent(u):
        i = min(max(int(np.searchsorted(s, u)), 1), len(xy) - 1)
        d = xy[i] - xy[i - 1]
        n = float(np.hypot(*d))
        return d / n if n > 1e-9 else np.array([1.0, 0.0])
    for d in (0.0,) + tuple(v for m in PIER_SLIDE for v in (m, -m)):
        u = at + d
        if u < 0.0 or u > total:
            continue
        p = _at(xy, s, np.array([u]))[0]
        if clear is None or clear(p):
            t = tangent(u)
            return [(G_PIER, p, math.degrees(math.atan2(t[1], t[0])) % 360.0)]
    p = _at(xy, s, np.array([at]))[0]
    t = tangent(at)
    nrm = np.array([-t[1], t[0]])

    def arm_at(side, off):
        v = -side * nrm                             # (column to beam: the shortest arm reaching it, its end past)
        arm = next(a for a in PIER_ARMS if a >= off - 1e-9)
        return G_PIER_ARM[arm], p + side * float(off) * nrm, math.degrees(math.atan2(v[1], v[0])) % 360.0
    offs = np.arange(2 * PIER_SIDE_STEP, PIER_ARMS[-1] + 1e-9, PIER_SIDE_STEP)
    for off in offs:
        for side in (1.0, -1.0):
            if clear(p + side * float(off) * nrm):
                out = [arm_at(side, off)]
                if off > LONG_ARM + 1e-9:           # (the other kerb's, a gate)
                    other = next((o for o in offs if clear(p - side * float(o) * nrm)), None)
                    if other is not None:
                        out.append(arm_at(-side, other))
                return out
    return None


class _Line:
    def __init__(self, fid, xy):
        self.fid, self.xy = fid, np.asarray(xy, np.float64)
        self.s = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(self.xy, axis=0).T))))
        self.total = float(self.s[-1])

    def nearest(self, p):
        """(distance, point, unit tangent, arc length) of the line's point nearest p."""
        a, b = self.xy[:-1], self.xy[1:]
        d = b - a
        L = np.einsum("ij,ij->i", d, d)
        t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.where(L > 0, L, 1.0), 0.0, 1.0)
        q = a + t[:, None] * d
        dist = np.hypot(*(p - q).T)
        i = int(np.argmin(dist))
        n = math.sqrt(float(L[i])) or 1.0
        return float(dist[i]), q[i], d[i] / n, float(self.s[i] + t[i] * n)


def _twin(p, tan, fid, others):
    """(other line, its point q, its arc length) of the double track's other line at p (tangent tan), or None."""
    best = None
    for o in others:
        if o.fid == fid or o.total < 1.0:
            continue
        d, q, ot, u = o.nearest(p)
        if TWIN_MIN <= d <= TWIN_MAX and abs(float(tan @ ot)) >= TWIN_COS and (best is None or d < best[0]):
            best = (d, o, q, u)
    return None if best is None else best[1:]


def _twin_pier(xy, s, total, at, o, clear):
    """[(group, x, y, yaw)]: the T pier between the line (at arc length at) and the other line o, slid along the line
    as _pier_at's; None where its column stands on no clear spot."""
    for margin in ((None,) if clear is None else (PIER_CLEAR, PIER_CLEAR_MIN)):
        for d in (0.0,) + tuple(v for m in PIER_SLIDE for v in (m, -m)):
            u = at + d
            if u < 0.0 or u > total:
                continue
            p = _at(xy, s, np.array([u]))[0]
            dist, q, _t, _u = o.nearest(p)
            if not TWIN_MIN <= dist <= TWIN_MAX:
                continue
            c = (p + q) / 2.0
            if margin is None or clear(c, margin):
                v = q - p
                span = next(a for a in TWIN_SPANS if a >= dist - 1e-9)
                return [(G_PIER_TWIN[span], c, math.degrees(math.atan2(v[1], v[0])) % 360.0)]
    return None


def line_rows(xy, ground, box, clear=None, fid=None, others=()):
    """The rows of one line (xy (k, 2) in the tile's frame; ground(xy (m, 2)) -> heights), its pieces in box only;
    clear(p) -> may a column stand at p (None: anywhere); others: [_Line] (the lines round it: double tracks)."""
    seg = np.hypot(*np.diff(xy, axis=0).T)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    total = float(s[-1])
    if total < 1.0:
        return []
    # the ground along the whole line, smoothed (the beam's level must not step from tile to tile)
    ss = np.linspace(0.0, total, max(2, int(math.ceil(total / SAMPLE_M)) + 1))
    gz = np.asarray(ground(_at(xy, s, ss)), np.float64)
    k = np.ones(2 * SMOOTH_N + 1) / (2 * SMOOTH_N + 1)
    pad = np.concatenate((np.full(SMOOTH_N, gz[0]), gz, np.full(SMOOTH_N, gz[-1])))
    gs = np.convolve(pad, k, mode="valid")
    x0, y0, x1, y1 = (float(v) for v in box)
    rows = []
    starts = np.arange(0.0, total, BEAM_LEN)
    a = _at(xy, s, starts)
    b = _at(xy, s, np.minimum(starts + BEAM_LEN, total))
    for (ax, ay), (bx, by), st in zip(a, b, starts):
        if not (x0 <= ax < x1 and y0 <= ay < y1):
            continue
        if math.hypot(bx - ax, by - ay) < 0.5:
            continue
        yaw = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
        z = float(np.interp(st + BEAM_LEN / 2, ss, gs)) + PIER_H
        rows.append([G_BEAM, round(float(ax), 2), round(float(ay), 2), round(z, 2), round(yaw, 2), 1.0, BEAM_H, 0.0])
    piers = np.arange(PIER_STEP / 2, total, PIER_STEP)
    p = _at(xy, s, piers)
    for (px, py), at in zip(p, piers):
        if not (x0 <= px < x1 and y0 <= py < y1):     # (the nominal spot owns it: one tile whatever the slide)
            continue
        got = None
        if others:
            i = min(max(int(np.searchsorted(s, at)), 1), len(xy) - 1)
            tan = xy[i] - xy[i - 1]
            tan = tan / (float(np.hypot(*tan)) or 1.0)
            tw = _twin(np.array([px, py]), tan, fid, others)
            if tw is not None:
                o, _q, ou = tw
                if str(o.fid) < str(fid):             # (the other line's row places this one)
                    continue
                got = _twin_pier(xy, s, total, float(at), o, clear)
                if got is None:                         # (no T pier: each line's own)
                    got = (_pier(xy, s, total, float(at), clear) or []) + (_pier(o.xy, o.s, o.total, ou, clear) or [])
        if got is None:
            got = _pier(xy, s, total, float(at), clear)
        for g, c, yaw in got or ():
            rows.append([g, round(float(c[0]), 2), round(float(c[1]), 2), round(float(np.interp(at, ss, gs)), 2),
                         round(yaw, 1), 1.0, PIER_H, 0.0])
    return rows


def rows(frame, md, box, elev):
    """Forest rows of the monorail viaducts round road tile box (its own points), [] outside Japan."""
    if md is None:
        return []
    x0, y0, x1, y1 = (float(v) for v in box)
    if not _in_japan(frame, (x0 + x1) / 2, (y0 + y1) / 2):
        return []
    layers = _cells_layers(frame, md, box)
    lines = _layer_lines(frame, layers, set())
    if not lines:
        return []
    import busstationmesh
    clear = clear_of(_road_segments(frame, layers, set()))

    def ground(xy):
        return busstationmesh.ground(frame, elev, xy)
    others = [_Line(fid, xy) for fid, xy in lines]
    out = []
    for fid, xy in lines:
        out += line_rows(xy, ground, box, clear, fid, others)
    return out


def tile_lines(frame, road_layers, x0, y0, size=256.0):
    """The monorail lines (k, 2) relative to (x0, y0) of the road layers round a building tile, [] outside Japan."""
    if not _in_japan(frame, x0 + size / 2, y0 + size / 2):
        return []
    return [xy - [x0, y0] for _fid, xy in _layer_lines(frame, road_layers, set())]


def station(at, area):
    """(min_height, attrs) of a footprint (attrs at, area m2) a line runs through ROAD_THROUGH_M: lifted over the street
    with the beam through it; None for a large or tall one (a station building the line ends in)."""
    h = at.get("height")
    h = float(h) if h is not None and np.isfinite(h) else None
    if area > STATION_MAX_M2 or (h is not None and h > STATION_MAX_H):
        return None
    return STATION_FLOOR_M, dict(at, height=max(h or 0.0, STATION_TOP_M), roof_height=None, roof_shape="flat")
