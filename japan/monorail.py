"""Japan's monorails on their viaducts (the user, 2026-11-27 at Kokura: "モノレールの高架がない"): upstream draws no
monorail (railways.DRAWN: subways, monorails and funiculars are left out), so a straddle monorail's line stood nowhere.
Along every OpenStreetMap / Overture monorail inside Japan (gsidem.in_japan), forest rows of
japan/build_jp_props.py's pieces: a track beam every BEAM_LEN m (the chord of the line between two points BEAM_LEN apart,
its underside PIER_H over the ground smoothed along the line) and a pier every PIER_STEP m.

    rows(frame, md, box, elev) -> [[group, x, y, z, yaw, scale, height, rank]] of the road tile box's own points

The pieces sit at fixed arc lengths from each line's first point, so every tile and anchor makes the same ones.
Monorails outside Japan are left as upstream has them (none). Stations and the lines' ends inside buildings are not
told apart (the beam runs on through a station's building, as at Kokura).
"""
import math

import numpy as np

G_BEAM, G_PIER = "jp_monorail_beam", "jp_monorail_pier"
BEAM_LEN = 10.0                 # build_jp_props.BEAM_LEN
BEAM_H = 1.6                    # the beam's height (its catalog height)
PIER_H = 9.5                    # build_jp_props.PIER_H: ground to the beam's underside (its catalog height)
PIER_STEP = 30.0
SAMPLE_M = 10.0                 # the ground is read this often along the line ...
SMOOTH_N = 4                    # ... and averaged over this many samples either side
PAD_M = 60.0                    # the cells read round the tile


def _lines(frame, md, box):
    """[(id, (k, 2) xy)] of the monorail lines of the cells round the tile, in Japan, each once."""
    import japanmods
    import mapcells
    g = japanmods.gsidem()
    if g is None or md is None:
        return []
    x0, y0, x1, y1 = (float(v) for v in box)
    xs = np.array([x0 - PAD_M, x1 + PAD_M, x0 - PAD_M, x1 + PAD_M])
    ys = np.array([y0 - PAD_M, y0 - PAD_M, y1 + PAD_M, y1 + PAD_M])
    la, lo, _ = frame.enu_to_geodetic(xs, ys, np.zeros(4))
    if not g.in_japan(float(np.mean(la)), float(np.mean(lo))):
        return []
    out, seen = [], set()
    for key in mapcells.cells_for_bbox(float(la.min()), float(lo.min()), float(la.max()), float(lo.max())):
        f = md.cell(key, ("roads",)).layers.get("roads")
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


def _at(xy, s, at):
    return np.stack([np.interp(at, s, xy[:, 0]), np.interp(at, s, xy[:, 1])], 1)


def line_rows(xy, ground, box):
    """The rows of one line (xy (k, 2) in the tile's frame; ground(xy (m, 2)) -> heights), its pieces in box only."""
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
        if not (x0 <= px < x1 and y0 <= py < y1):
            continue
        i = min(int(np.searchsorted(s, at)), len(xy) - 1)
        d = xy[i] - xy[max(i - 1, 0)]
        yaw = math.degrees(math.atan2(d[1], d[0])) % 360.0
        rows.append([G_PIER, round(float(px), 2), round(float(py), 2), round(float(np.interp(at, ss, gs)), 2),
                     round(yaw, 1), 1.0, PIER_H, 0.0])
    return rows


def rows(frame, md, box, elev):
    """Forest rows of the monorail viaducts round road tile box (its own points), [] outside Japan."""
    lines = _lines(frame, md, box)
    if not lines:
        return []
    import busstationmesh

    def ground(xy):
        return busstationmesh.ground(frame, elev, xy)
    out = []
    for _fid, xy in lines:
        out += line_rows(xy, ground, box)
    return out
