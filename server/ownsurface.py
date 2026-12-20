"""Each road on its own surface (japan/profile): where a lower road may ease onto a higher one.

grade_points eases a lower-ranked road's ground onto the higher road's beside it (grading.RANK_SIDE_FADE_M), so that a side
road meets it without a step. It did so all along a road that only runs beside a higher one at another level, and bent its
carriageway: a slip road climbing beside a prefectural road fell 1.2-2 m across its lane (Munakata, 33.79686 N 130.57712
E, the user 2026-12-20: "roads are smooth; build them on that premise"). Taken away everywhere, the side roads' mouths
stepped instead (twice the jolts in the same town). So: the ease only along the stretches of a road that really meet a
higher one, or one of its own rank (its carriageway within TOUCH_M, at its level) and NEAR_M past them along the road, gone by FAR_M, through the
pieces that go on from its ends; everywhere else a road's carriageway is its own plan's and the ground between the roads
takes the difference. Field(plans).weight(x, y) is that share at points; grading._grade_points_today blends by it. Pure,
and only + - * / sqrt: the same bits on every platform."""
import os

import numpy as np
import dnp

ON = os.environ.get("BNE_CW_OWN_SURFACE", "on") != "off"
STEP_M = 3.0        # m between a plan's samples
TOUCH_M = 2.5       # m past a higher road's painted edge a road still meets it ...
TOUCH_DZ_M = 1.0    # ... within this much height of it
NEAR_M = 16.0       # m along the road from where it meets it: the whole ease ...
FAR_M = 34.0        # ... to none here
REACH_M = 14.0      # m a sample's share counts round it (the nearest road's counts most)
FREE_FADE_M = 0.01  # grading.RANK_SIDE_FADE_M where a road keeps its own surface
RANK_MIN = 0        # (a plan without a grade rank is no road)
PAIRS_MAX = 4000000 # pairs of points and samples looked at at once


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class _Grid:
    """Points in square cells: pairs(q) of the points within one cell's size of points q."""

    def __init__(self, xy, size):
        self.size = float(size)
        self.lo = xy.min(0) - 2.0 * size if len(xy) else np.zeros(2)
        c = np.floor((xy - self.lo) / self.size).astype(np.int64)
        self.w = int(c[:, 1].max()) + 4 if len(c) else 4
        self.h = int(c[:, 0].max()) + 4 if len(c) else 4
        key = c[:, 0] * self.w + c[:, 1]
        self.order = np.argsort(key, kind="stable")
        self.keys = key[self.order]

    def pairs(self, q):
        """(i of q, j of the points) of every pair in neighbouring cells, by i then cell then the points' own order."""
        c = np.floor((q - self.lo) / self.size).astype(np.int64)
        ok = np.flatnonzero((c >= 0).all(1) & (c[:, 0] < self.h) & (c[:, 1] < self.w))
        if not len(ok) or not len(self.keys):
            return np.zeros(0, np.int64), np.zeros(0, np.int64)
        off = np.array([a * self.w + b for a in (-1, 0, 1) for b in (-1, 0, 1)], np.int64)
        k = ((c[ok, 0] * self.w + c[ok, 1])[:, None] + off).ravel()
        a, b = np.searchsorted(self.keys, k, "left"), np.searchsorted(self.keys, k, "right")
        n = b - a
        tot = int(n.sum())
        if not tot:
            return np.zeros(0, np.int64), np.zeros(0, np.int64)
        start = np.repeat(a - np.r_[0, np.cumsum(n)[:-1]], n)
        return np.repeat(np.repeat(ok, len(off)), n), self.order[start + np.arange(tot)]


class Field:
    """Where the roads of plans (grading.Plan: xy, z, half, road_half, rid, rank) ease onto higher ones."""

    def __init__(self, plans):
        xs, zs, arcs, of = [], [], [], []
        rank, half, rid, ends, length = [], [], [], [], []
        for p in plans:
            rk = getattr(p, "rank", None)
            xy = np.asarray(p.xy, np.float64)[:, :2]
            if rk is None or rk < RANK_MIN or len(xy) < 2:
                continue
            s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
            if not s[-1] > 0.0:
                continue
            m = max(2, int(s[-1] // STEP_M) + 1)
            a = np.arange(m) * (s[-1] / (m - 1))
            xs.append(np.stack([dnp.interp(a, s, xy[:, 0]), dnp.interp(a, s, xy[:, 1])], 1))
            zs.append(dnp.interp(a, s, np.asarray(p.z, np.float64)))
            arcs.append(a)
            of.append(np.full(m, len(rank), np.int64))
            rank.append(int(rk))
            h = getattr(p, "road_half", None)
            half.append(float(np.max(np.asarray(p.half if h is None else h, np.float64))))
            rid.append(getattr(p, "rid", -1))
            ends.append(xy[[0, -1]])
            length.append(float(s[-1]))
        self.grid = None
        if not xs:
            return
        xy, z, arc, of = np.concatenate(xs), np.concatenate(zs), np.concatenate(arcs), np.concatenate(of)
        rank, half, rid = np.array(rank), np.array(half), np.array([-1 if r is None else r for r in rid], np.int64)
        meet = np.zeros(len(xy), bool)
        far = float(half.max()) + TOUCH_M + STEP_M
        g = _Grid(xy, far)
        for n in range(0, len(xy), 20000):
            i, j = g.pairs(xy[n:n + 20000])
            i = i + n
            ok = (rank[of[j]] >= rank[of[i]]) & (rid[of[i]] != rid[of[j]]) & (np.abs(z[i] - z[j]) <= TOUCH_DZ_M)
            i, j = i[ok], j[ok]
            d = xy[i] - xy[j]
            reach = half[of[j]] + TOUCH_M
            ok = d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1] <= reach * reach
            meet[i[ok]] = True
        if not meet.any():
            return
        # m along the road to where it meets a higher one, on through the pieces joined at its ends
        first = np.r_[0, np.flatnonzero(np.diff(of)) + 1, len(of)]
        dist = np.full(len(xy), np.inf)
        nodes = {}
        for k, e in enumerate(ends):
            for q in (0, 1):
                nodes.setdefault((round(float(e[q, 0])), round(float(e[q, 1]))), []).append((k, q))
        at_end = np.full((len(ends), 2), np.inf)

        def lay(k, starts):
            a, b = first[k], first[k + 1]
            s = arc[a:b]
            d = dist[a:b]
            for s0, d0 in starts:
                np.minimum(d, np.abs(s - s0) + d0, out=d)
        for k in np.unique(of[meet]).tolist():
            a, b = first[k], first[k + 1]
            hit = np.flatnonzero(meet[a:b])
            s = arc[a:b]
            r = np.searchsorted(s[hit], s)
            dist[a:b] = np.minimum(np.abs(s - s[hit][np.minimum(r, len(hit) - 1)]),
                                   np.abs(s - s[hit][np.maximum(r - 1, 0)]))
        todo = np.unique(of[meet]).tolist()
        for _ in range(4):
            more = {}
            for k in todo:
                for q, v in ((0, dist[first[k]]), (1, dist[first[k + 1] - 1])):
                    if v >= FAR_M or v >= at_end[k, q]:
                        continue
                    at_end[k, q] = v
                    node = (round(float(ends[k][q, 0])), round(float(ends[k][q, 1])))
                    for k2, q2 in nodes[node]:
                        if k2 != k and v < at_end[k2, q2]:
                            more.setdefault(k2, []).append((0.0 if q2 == 0 else length[k2], float(v)))
            if not more:
                break
            for k in sorted(more):
                lay(k, more[k])
            todo = sorted(more)
        self.share = 1.0 - _smooth((dist - NEAR_M) / (FAR_M - NEAR_M))
        self.share[~np.isfinite(dist)] = 0.0
        self.xy = xy
        if (self.share > 0.0).any():
            self.grid = _Grid(xy, REACH_M)
            self.near = _Grid(xy[self.share > 0.0], REACH_M)

    def weight(self, x, y):
        """The share of the ease at points (x, y): 1 at a road's mouth onto a higher one, 0 where roads pass by."""
        out = np.zeros(len(x), np.float64)
        if self.grid is None:
            return out
        q = np.stack([np.asarray(x, np.float64), np.asarray(y, np.float64)], 1)
        fin = np.flatnonzero(np.isfinite(q).all(1))
        g = self.near
        c = np.floor((q[fin] - g.lo) / g.size).astype(np.int64)
        fin = fin[(c >= 0).all(1) & (c[:, 0] < g.h) & (c[:, 1] < g.w)]
        if not len(fin):
            return out
        c = np.floor((q[fin] - g.lo) / g.size).astype(np.int64)
        occ = np.zeros((g.h + 2, g.w + 2), bool)
        occ[g.keys // g.w + 1, g.keys % g.w + 1] = True
        wide = np.zeros_like(occ)
        wide[1:-1, 1:-1] = np.logical_or.reduce([occ[1 + a:occ.shape[0] - 1 + a, 1 + b:occ.shape[1] - 1 + b]
                                                 for a in (-1, 0, 1) for b in (-1, 0, 1)])
        fin = fin[wide[c[:, 0] + 1, c[:, 1] + 1]]
        for n in range(0, len(fin), 30000):
            idx = fin[n:n + 30000]
            i, j = self.grid.pairs(q[idx])
            d = q[idx][i] - self.xy[j]
            d2 = d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1]
            ok = d2 < REACH_M * REACH_M
            i, j, d2 = i[ok], j[ok], d2[ok]
            k = 1.0 - d2 / (REACH_M * REACH_M)
            k = k * k / ((d2 + 1.0) * (d2 + 1.0))
            den = np.bincount(i, k, len(idx))
            num = np.bincount(i, k * self.share[j], len(idx))
            out[idx] = np.where(den > 0.0, num / np.where(den > 0.0, den, 1.0), 0.0)
        return out
