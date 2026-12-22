"""How buildings.plan draws a cell's PLATEAU buildings now, and with a class given: roof / row / house shares."""
import os, sys, logging, collections
import numpy as np
sys.path.insert(0, os.path.join(os.environ["DIAG_ROOT"], "server"))
import blockworker, geodesy, roads, buildings as B, mapgeom
blockworker.init(os.environ["DIAG_CACHE"], False, True, True, True, False, None, logging.ERROR, False, True)
s = blockworker._s
lat, lon = map(float, sys.argv[1].split(","))
fr = geodesy.EnuFrame(lat, lon)
key = next(iter(roads.cells_of_tile(fr, 0, 0)))
f = s.md.cell(key, layers=("buildings",), kind="demand").layers["buildings"]
a = f.attrs
T = 256.0
rows = []
for i in range(len(f)):
    if not str(f.ids[i]).startswith("~"): continue
    p = f.parts(i)
    e, n = mapgeom.enu_xy(f, fr, np.asarray(p[0][0], np.float64))
    r = B.clean_ring(np.stack([e, n], 1))
    if r is None: continue
    rows.append((i, r, abs(B._area2(r)) / 2, (int(np.floor(r[:, 0].mean() / T)), int(np.floor(r[:, 1].mean() / T)))))
tile_area = collections.Counter()
for i, r, ar, t in rows: tile_area[t] += ar
print(key, "plateau buildings", len(rows), "tiles", len(tile_area))
cov = np.array([v / T / T for v in tile_area.values()])
print("cover per 256 m tile: median %.2f, p10 %.2f, p90 %.2f; dense(>%.2f) %.0f %%, town(<%.2f) %.0f %%" % (
    np.median(cov), np.percentile(cov, 10), np.percentile(cov, 90), B.BRICK_WALK_COVERAGE,
    100 * (cov > B.BRICK_WALK_COVERAGE).mean(), B.TOWN_COVERAGE, 100 * (cov < B.TOWN_COVERAGE).mean()))
print("class:", collections.Counter(str(a["class"][i]) for i, *_ in rows).most_common(16))
def run(cls_for):
    out = collections.Counter(); n = 0
    for i, r, ar, t in rows:
        if not (40 <= ar <= 260): continue
        c = tile_area[t] / T / T
        at = {k: (a[k][i] if k in a else None) for k in ("class", "subtype", "height", "num_floors", "min_height", "roof_shape", "roof_height", "name", "facade_material", "facade_color", "roof_material", "roof_color", "roof_orientation", "roof_direction", "height_src")}
        at["seed_id"] = str(f.ids[i])
        if cls_for: at["class"], at["subtype"] = cls_for
        sp = B.plan(r, at, neighbours=0, lat=lat, lon=lon, town=c < B.TOWN_COVERAGE, dense=c > B.BRICK_WALK_COVERAGE, cover=c)
        n += 1; out["roof " + str(sp.roof)] += 1
        out["industrial"] += str(sp.cls) in B.INDUSTRIAL_CLASSES
        out["wall " + str(sp.facade).split("|")[0]] += 1
        out["porch" if sp.porch else "no porch"] += 1; out["shop" if sp.shop else "no shop"] += 1
        out["floors %d" % min(sp.floors, 4)] += 1
    print("  n", n, {k: "%.0f%%" % (100 * v / n) for k, v in sorted(out.items())})
print("as it is now:"); run(None)
print("class house / residential:"); run(("house", "residential"))
print("class retail / commercial:"); run(("retail", "commercial"))
