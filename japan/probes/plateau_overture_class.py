"""What Overture says of the buildings PLATEAU replaces: class / subtype / name / height shares, per cell."""
import os, sys, logging, collections
import numpy as np
sys.path.insert(0, os.path.join(os.environ["DIAG_ROOT"], "server"))
import blockworker, geodesy, roads, japanmods, mapgeom
blockworker.init(os.environ["DIAG_CACHE"], False, True, True, True, False, None, logging.ERROR, False, True)
s = blockworker._s
pl = japanmods.plateau_layer()
orig = pl.load_and_merge_plateau_buildings
def cap(key, f, frame):
    out = orig(key, f, frame)
    if f is None or not len(f) or not out.__dict__.get("_plateau"):
        return out
    p = pl._features_from_geojson(pl._geojson(pl._path(key)), "buildings").localize(frame)
    cx, cy = f.outer_centres(frame)
    cov = pl._covered(np.stack([cx, cy], 1), p.boxes(frame))
    col = lambda k: np.array([str(v) for v in f.attrs[k]]) if k in f.attrs else np.full(len(f), "")
    cls, sub, name, src = col("class"), col("subtype"), col("name"), col("src_dataset")
    h = f.attrs.get("height"); nf = f.attrs.get("num_floors")
    print(f"== {key}: overture {len(f)}, covered {int(cov.sum())}, plateau {len(p)}")
    c = cov
    print("  class   ", collections.Counter(cls[c]).most_common(14))
    print("  subtype ", collections.Counter(sub[c]).most_common(10))
    print("  named   ", int((name[c] != "").sum()), "src", collections.Counter(src[c]).most_common(4))
    print("  class or subtype known", int(((cls[c] != "") | (sub[c] != "")).sum()))
    if "roof_shape" in f.attrs: print("  roof_shape", collections.Counter(col("roof_shape")[c]).most_common(6))
    for k in ("facade_material", "roof_material", "facade_color", "roof_color"):
        if k in f.attrs: print("  ", k, int((col(k)[c] != "").sum()))
    print("  examples", [(a, b, n) for a, b, n in zip(cls[c], sub[c], name[c]) if n][:12])
    return out
pl.load_and_merge_plateau_buildings = cap
for a in sys.argv[1:]:
    lat, lon = map(float, a.split(","))
    fr = geodesy.EnuFrame(lat, lon)
    for k in roads.cells_of_tile(fr, 0, 0):
        s.md.cell(k, layers=("buildings",), kind="demand")
        break
