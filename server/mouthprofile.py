"""A side road leaves the road it ends on as one smooth curve (japan/profile, with ownsurface.py: "roads are smooth; build
them on that premise", the user 2026-12-20).

Every road's plan is smooth, and 243 of 245 jolts over 0.15 m in 2 m counted round Munakata's bypass came from the blend of
two plans at a junction: over the through road's core the ground is the through road's (flat across it), and a side road
of its own rank climbing away at 10 % from the node was 0.4-0.6 m off it at the core's edge, made up within 2 m
(grading.trim_side_mouths lands a lower-ranked road only). Here each end of a road on another that goes straight on there
(not higher than it): over that road's core it lies on its surface (height, and cross slope: Plan.bank), and from there
it is the curve of least bending back to its own profile within WINDOW_M (a short road: both its ends at once, so two
junctions 30-50 m apart are one S, not two ramps with a kink between them). Solved in batches; only + - * / sqrt and
fixed elimination order: the same bits on every platform."""
import os

import numpy as np
import dnp
from ownsurface import STEP_M, _Grid, _smooth

ON = os.environ.get("BNE_CW_MOUTH_CURVE", "on") != "off"
JOIN_M = 0.9            # m: an end this near another road's line is on it
JOIN_DZ_M = 3.0         # m: further apart in height they are not one junction (bad data, a missing bridge)
LOOK_M = 10.0           # m along a road its direction at a junction is taken over
THROUGH_COS = -0.77     # two branches turning less than 40 degrees go straight on
MIN_SIN = 0.35          # a road leaving flatter than this merges beside it (a slip road): its own plan's
CORE_PAD_M = 0.5        # m past the through road's core the side road still lies on its surface
CORE_SHARE = 0.4        # ... at most this share of the side road
WINDOW_M = 48.0         # m of the side road that may move
SHORT_M = 60.0          # a road this short is solved whole
MIN_LEN_M = 6.0
BEND_M = 7.0            # m: the length its own profile's deviations are smoothed over
BANK_EASE_M = 15.0      # m past the core its cross slope returns to its own over
BANK_AT_M = 2.0         # m either side the through road's surface is read for it
BANK_MAX = 0.12
PINNED_RANK = 115       # grading's rank of a trunk's link: the carriageways are solved already (carriageways.py)
VERT_M = 2.5            # m between the plan's vertices where it may move
GRID_N = 33             # points of a solve
PASSES = 3              # (a side road's height where a third road ends on it follows)


def _arcs(xy):
    return np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]


def _project(line, s, pts):
    """(distance, segment, fraction) of each point of pts (n, 2) on polyline line. Pure."""
    a, v = line[:-1], line[1:] - line[:-1]
    L2 = np.maximum((v * v).sum(1), 1e-12)
    r = pts[:, None] - a[None]
    t = np.clip((r * v[None]).sum(2) / L2, 0.0, 1.0)
    d = r - t[..., None] * v[None]
    d2 = (d * d).sum(2)
    j = np.argmin(d2, axis=1)
    k = np.arange(len(pts))
    return np.sqrt(d2[k, j]), j, t[k, j]


def solve(w, z0, h, lam):
    """The rows z (b, n) least in sum w (z - z0)^2 + lam / h^4 sum (second differences)^2: a batch of pentadiagonal
    systems, eliminated in order. w, z0 (b, n); h (b,). Pure."""
    b, n = z0.shape
    c = lam / (h * h * h * h)
    k0 = np.full(n, 6.0)
    k0[[0, -1]] = 1.0
    k0[[1, -2]] = 5.0
    k1 = np.full(n - 1, -4.0)
    k1[[0, -1]] = -2.0
    d = w + c[:, None] * k0
    e = c[:, None] * k1
    f = np.repeat(c[:, None], n - 2, 1)
    y = w * z0
    for i in range(n - 1):          # (A = L D L', bands 1 and 2)
        l1 = e[:, i] / d[:, i]
        d[:, i + 1] -= l1 * e[:, i]
        y[:, i + 1] -= l1 * y[:, i]
        if i + 2 < n:
            l2 = f[:, i] / d[:, i]
            e[:, i + 1] -= l1 * f[:, i]
            d[:, i + 2] -= l2 * f[:, i]
            y[:, i + 2] -= l2 * y[:, i]
    z = np.empty_like(y)
    z[:, n - 1] = y[:, n - 1] / d[:, n - 1]
    z[:, n - 2] = (y[:, n - 2] - e[:, n - 2] * z[:, n - 1]) / d[:, n - 2]
    for i in range(n - 3, -1, -1):
        z[:, i] = (y[:, i] - e[:, i] * z[:, i + 1] - f[:, i] * z[:, i + 2]) / d[:, i]
    return z


def _mouths(roads):
    """[(road, end, [through roads], sin)]: the ends of roads ({k: (xy, z, arcs, rank, rid, half, abut, pinned)}) that lie
    on a road going straight on there."""
    ks = sorted(roads)
    xs, of = [], []
    for k in ks:
        xy, s = roads[k][0], roads[k][2]
        a = np.arange(max(2, int(s[-1] // STEP_M) + 2)) * 1.0
        a *= s[-1] / (len(a) - 1)
        xs.append(np.stack([dnp.interp(a, s, xy[:, 0]), dnp.interp(a, s, xy[:, 1])], 1))
        of.append(np.full(len(a), k, np.int64))
    if not xs:
        return []
    xs, of = np.concatenate(xs), np.concatenate(of)
    ends = np.array([roads[k][0][e] for k in ks for e in (0, -1)], np.float64)
    i, j = _Grid(xs, STEP_M / 2 + JOIN_M + 0.6).pairs(ends)
    near = {}
    for a, b in zip(i.tolist(), of[j].tolist()):
        near.setdefault(a, set()).add(b)

    def way(k, arc, sgn):
        xy, s = roads[k][0], roads[k][2]
        a = min(max(arc + sgn * LOOK_M, 0.0), float(s[-1]))
        d = np.array([dnp.interp(a, s, xy[:, 0]) - dnp.interp(arc, s, xy[:, 0]),
                      dnp.interp(a, s, xy[:, 1]) - dnp.interp(arc, s, xy[:, 1])])
        n = float(dnp.hypot(d[0], d[1]))
        return d / n if n > 0.5 else None

    out = []
    for q, (k, e) in enumerate((k, e) for k in ks for e in (0, 1)):
        xy, z, s, rank, _rid, _half, abut, pinned = roads[k]
        if pinned or abut[e] or s[-1] < MIN_LEN_M or len(near.get(q, ())) < 2:
            continue
        at = 0 if e == 0 else len(xy) - 1
        own = way(k, 0.0 if e == 0 else float(s[-1]), 1.0 if e == 0 else -1.0)
        if own is None:
            continue
        br = [(k, own, rank)]
        for m in sorted(near[q]):
            if m == k:
                continue
            x2, z2, s2, r2 = roads[m][:4]
            d, j2, t2 = _project(x2, s2, xy[at][None])
            if d[0] > JOIN_M or abs(float(z2[j2[0]] + t2[0] * (z2[j2[0] + 1] - z2[j2[0]]) - z[at])) > JOIN_DZ_M:
                continue
            arc = float(s2[j2[0]] + t2[0] * (s2[j2[0] + 1] - s2[j2[0]]))
            for sgn in (1.0, -1.0):
                if (arc > 1.0 if sgn < 0 else arc < s2[-1] - 1.0):
                    d2 = way(m, arc, sgn)
                    if d2 is not None:
                        br.append((m, d2, r2))
        best = None
        for a in range(len(br)):
            for b in range(a + 1, len(br)):
                c = float(br[a][1][0] * br[b][1][0] + br[a][1][1] * br[b][1][1])
                if c > THROUGH_COS:
                    continue
                key = (min(br[a][2], br[b][2]), -round(c, 4), -min(br[a][0], br[b][0]))
                if best is None or key > best[0]:
                    best = (key, a, b)
        if best is None or 0 in best[1:] or best[0][0] < rank:
            continue
        a, b = br[best[1]], br[best[2]]
        ax = a[1] - b[1]
        n = float(dnp.hypot(ax[0], ax[1]))
        sin = abs(float(own[0] * ax[1] - own[1] * ax[0])) / n
        if sin >= MIN_SIN:
            out.append((k, e, sorted({a[0], b[0]}), sin))
    return out


def _dense(p, spans):
    """(xy, z, rows of the old segments) of plan p with vertices at most VERT_M apart over the arc spans."""
    xy, z = np.asarray(p.xy, np.float64), np.asarray(p.z, np.float64)
    s = _arcs(xy[:, :2])
    n = np.ones(len(s) - 1, np.int64)
    for a, b in spans:
        m = (s[1:] > a) & (s[:-1] < b)
        n[m] = np.maximum(n[m], np.ceil((s[1:] - s[:-1])[m] / VERT_M).astype(np.int64))
    seg = np.repeat(np.arange(len(n)), n)
    t = (np.arange(len(seg)) - np.repeat(np.r_[0, np.cumsum(n)[:-1]], n)) / np.repeat(n, n)

    def lay(v):
        v = np.asarray(v, np.float64)
        w = t if v.ndim == 1 else t[:, None]
        return np.concatenate([v[seg] + w * (v[seg + 1] - v[seg]), v[-1:]])
    return lay, seg


def apply(plans, replan):
    """plans ([(fid, Plan)], changed in place: new Plans) with their ends' mouths curved. replan(p, xy, z): grading's new
    Plan of p's road on another line. Returns how many ends moved."""
    roads = {}
    for k, (_f, p) in enumerate(plans):
        xy = np.asarray(p.xy, np.float64)[:, :2]
        rank = getattr(p, "rank", -1)
        if rank is None or rank < 0 or len(xy) < 2 or getattr(p, "open_tunnel", False):
            continue
        s = _arcs(xy)
        if s[-1] > 0.5 and np.isfinite(np.asarray(p.z, np.float64)).all():
            w = getattr(p, "widen", None)
            roads[k] = (xy, np.asarray(p.z, np.float64), s, int(rank), p.rid,
                        p.half + (float(np.max(w)) if w is not None and len(w) else 0.0), p.abut, rank >= PINNED_RANK)
    mouths = _mouths(roads)
    if not mouths:
        return 0
    by = {}
    for k, e, thr, sin in mouths:
        by.setdefault(k, {})[e] = (thr, sin)
    rows = []           # (road, arc at its first point, arc at its last, {grid end: through roads})
    for k in sorted(by):
        L = float(roads[k][2][-1])
        if L <= SHORT_M:
            rows.append((k, 0.0, L, {(0 if e == 0 else 1): v for e, v in by[k].items()}))
        else:
            W = min(L / 2, WINDOW_M)
            for e, v in sorted(by[k].items()):
                rows.append((k, 0.0, W, {0: v}) if e == 0 else (k, L, L - W, {0: v}))
    spans = {}
    for k, a, b, _v in rows:
        spans.setdefault(k, []).append((min(a, b), max(a, b)))
    lay, zs, off = {}, {}, {}
    for k in roads:
        if k in spans:
            lay[k] = _dense(plans[k][1], spans[k])
            xy = lay[k][0](roads[k][0])
            roads[k] = (xy, lay[k][0](roads[k][1]), _arcs(xy)) + roads[k][3:]
        zs[k] = roads[k][1]
    at = 0
    for k in sorted(roads):
        off[k] = at
        at += len(zs[k])
    Z = np.concatenate([zs[k] for k in sorted(roads)])
    Z0 = Z.copy()
    B, N = len(rows), GRID_N
    z0, hs = np.zeros((B, N)), np.zeros(B)
    W_ = np.ones((B, N))
    inside = np.zeros((B, N), bool)
    ti = np.zeros((B, N, 3), np.int64)          # (the through surface at the point and either side: vertex, fraction)
    tt = np.zeros((B, N, 3))
    ease = np.zeros((B, N))
    for r, (k, a, b, ends) in enumerate(rows):
        xy, z, s = roads[k][:3]
        g = a + (b - a) * (np.arange(N) / (N - 1.0))
        hs[r] = abs(b - a) / (N - 1.0)
        z0[r] = dnp.interp(g, s, z)
        pts = np.stack([dnp.interp(g, s, xy[:, 0]), dnp.interp(g, s, xy[:, 1])], 1)
        u = np.empty_like(pts)
        u[1:-1], u[0], u[-1] = pts[2:] - pts[:-2], pts[1] - pts[0], pts[-1] - pts[-2]
        u = u / np.maximum(dnp.hypot(u[:, 0], u[:, 1]), 1e-9)[:, None] * (1.0 if b > a else -1.0)   # (the plan's way)
        left = np.stack([-u[:, 1], u[:, 0]], 1)
        m_at = np.abs(g - a)
        for e, (thr, _sin) in sorted(ends.items()):
            d = m_at if e == 0 else m_at[-1] - m_at
            q = np.concatenate([pts, pts + BANK_AT_M * left, pts - BANK_AT_M * left])
            bd, bi, bt, bh = np.full(len(q), np.inf), np.zeros(len(q), np.int64), np.zeros(len(q)), np.zeros(len(q))
            for m in thr:
                dd, j, t = _project(roads[m][0], roads[m][2], q)
                c = dd < bd
                bd[c], bi[c], bt[c], bh[c] = dd[c], j[c] + off[m], t[c], roads[m][5]
            core = bd[:N] <= bh[:N] + CORE_PAD_M
            walk = np.arange(N) if e == 0 else np.arange(N)[::-1]
            run = np.cumprod(core[walk].astype(np.int64)).astype(bool) & (d[walk] <= CORE_SHARE * m_at[-1])
            run[0] = True
            on = walk[run]
            inside[r, on] = True
            ti[r, on], tt[r, on] = bi.reshape(3, N).T[on], bt.reshape(3, N).T[on]
            far = d - float(d[on].max())
            ea = np.where(far <= 0.0, 1.0, 1.0 - _smooth(far / BANK_EASE_M))
            new = ea > ease[r]
            # (past the core the cross slope the side road leaves it with)
            last = on[-1]
            hold = new & ~inside[r]
            ti[r, hold, 1:], tt[r, hold, 1:] = ti[r, last, 1:], tt[r, last, 1:]
            ease[r] = np.maximum(ease[r], ea)
        if 1 not in ends:               # (its far end, or where it stops moving: its own height and grade)
            W_[r, -2:] = 0.0
        if 0 not in ends:
            W_[r, :2] = 0.0
    lam = BEND_M * BEND_M * BEND_M * BEND_M / 4.0
    heavy = 1e4 * np.maximum(1.0, lam / (hs * hs * hs * hs))
    W_ = np.where(inside | (W_ == 0.0), heavy[:, None], 1.0)
    first = {k: off[k] for k in roads}
    for _ in range(PASSES):
        T = Z[ti] + tt * (Z[ti + 1] - Z[ti])
        sol = solve(W_.copy(), np.where(inside, T[..., 0], z0), hs, lam)
        new = Z0.copy()
        for r, (k, a, b, _e) in enumerate(rows):
            s = roads[k][2]
            m = np.flatnonzero((s >= min(a, b) - 1e-9) & (s <= max(a, b) + 1e-9))
            x = np.abs(s[m] - a)
            new[first[k] + m] += dnp.interp(x, np.arange(N) * hs[r], sol[r] - z0[r])
        Z = new
    T = Z[ti] + tt * (Z[ti + 1] - Z[ti])
    slope = np.clip((T[..., 1] - T[..., 2]) / (2.0 * BANK_AT_M), -BANK_MAX, BANK_MAX)
    banks = {}
    for r, (k, a, b, _e) in enumerate(rows):
        s = roads[k][2]
        if k not in banks:
            own = getattr(plans[k][1], "bank", None)
            banks[k] = np.zeros(len(s)) if own is None else lay[k][0](own)
        m = np.flatnonzero((s >= min(a, b) - 1e-9) & (s <= max(a, b) + 1e-9))
        x, g = np.abs(s[m] - a), np.arange(N) * hs[r]
        w = dnp.interp(x, g, ease[r])
        banks[k][m] = banks[k][m] * (1.0 - w) + w * dnp.interp(x, g, slope[r])
    for k in sorted(spans):
        fid, p = plans[k]
        fn, seg = lay[k]
        q = replan(p, fn(np.asarray(p.xy, np.float64)), Z[off[k]:off[k] + len(roads[k][0])].copy())
        q.bank = banks[k]
        if p.cut is not None:
            q.cut = np.asarray(p.cut, np.float64)[seg].copy()
        wd = getattr(p, "widen", None)
        if wd is not None:
            q.widen = fn(wd)
            q.bbox = p.bbox
        for name in ("open_tunnel", "surface_width"):
            setattr(q, name, getattr(p, name, False))
        plans[k] = (fid, q)
    return len(mouths)
