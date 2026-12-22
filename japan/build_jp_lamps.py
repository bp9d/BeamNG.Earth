"""Build Japan's road lighting post (道路照明, ベンド型): a tapered galvanised steel pole that bends over the road in one
smooth curve, a flat LED luminaire at its end (the user, 2026-11-27: "街灯が日本っぽくない"; the stock American
eca_lamppost stood on every street). No Blender, no outside assets: tools/build_rail_crossing_props' Mesh / write_dae,
as tools/build_city_lamps.py builds Europe's.

    .venv/Scripts/python.exe japan/build_jp_lamps.py

Metres, Z up, ground origin, the arm over local +X (toward the road: furniture.py rows' yaw). Catalog height 9.0 m and
the luminaire's underside at citylamps.HEAD (2.10, 0, 8.77), the same as Europe's posts, so the lens / glow rows
(furniture.lamp_lenses) sit under it unchanged.
"""
import json
import math
from pathlib import Path
import sys
import uuid

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tools"))
from build_rail_crossing_props import Mesh, write_dae  # noqa: E402

OUT = ROOT / "mod/beamng_earth/levels/beamng_earth/art/shapes/beamngEarth/jp_lamps"
POLE, HEAD, LENS = "bne_lamp_jp_pole", "bne_lamp_jp_head", "bne_lamp_jp_lens"
COLOURS = {POLE: (0.66, 0.68, 0.68), HEAD: (0.36, 0.37, 0.38), LENS: (0.85, 0.86, 0.84)}
H = 9.0
BEND_Z = 7.05                   # where the straight pole starts to bend
BEND_R = 1.75                   # the bend's radius (m)
BEND_DEG = 85.0                 # how far it turns from upright (90: level)
HEAD_HALF = (0.36, 0.16, 0.05)  # the flat LED luminaire's half sizes
HEAD_X = 2.10                   # citylamps.HEAD x
HEAD_UNDER = 8.77               # citylamps.HEAD z: the luminaire's underside
NAME = "bne_lamp_jp_bend"


def ring_at(c, t, r, segs):
    """A ring of radius r around point c, perpendicular to the unit tangent t."""
    a = np.cross(t, [0.0, 1.0, 0.0])
    if np.linalg.norm(a) < 1e-6:
        a = np.array([1.0, 0.0, 0.0])
    a /= np.linalg.norm(a)
    b = np.cross(t, a)
    return [c + r * (math.cos(2 * math.pi * i / segs) * a + math.sin(2 * math.pi * i / segs) * b) for i in range(segs)]


def sweep(m, mat, pts, radii, segs, caps=True):
    """A round tube along pts (each with its radius): rings at each point, perpendicular to the path there."""
    pts = [np.asarray(p, np.float64) for p in pts]
    rings = []
    for i, p in enumerate(pts):
        d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
        rings.append(ring_at(p, d / np.linalg.norm(d), radii[i], segs))
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for i in range(segs):
            j = (i + 1) % segs
            m.face(mat, [a[i], a[j], b[j], b[i]])
    if caps:
        m.face(mat, list(reversed(rings[0])))
        m.face(mat, rings[-1])


def path(detail):
    """(points, radii) of the pole's axis: straight up to BEND_Z, then an arc of BEND_R toward +X."""
    r0, r1 = 0.115, 0.062
    straight = [(0.0, 0.0, 0.0), (0.0, 0.0, BEND_Z * 0.5), (0.0, 0.0, BEND_Z)]
    n = 8 if detail == 0 else 5 if detail == 1 else 3
    arc = []
    for i in range(1, n + 1):
        a = math.radians(BEND_DEG) * i / n
        arc.append((BEND_R * (1 - math.cos(a)), 0.0, BEND_Z + BEND_R * math.sin(a)))
    pts = straight + arc
    # (the end: straight on along the last direction to the luminaire's back)
    a = math.radians(BEND_DEG)
    end = np.array(arc[-1]) + 0.15 * np.array([math.sin(a), 0.0, math.cos(a)])
    pts.append(tuple(end))
    zs = [p[2] for p in pts]
    radii = [r0 + (r1 - r0) * min(1.0, z / (BEND_Z + BEND_R)) for z in zs]
    return pts, radii


def luminaire(m, end):
    hx, hy, hz = HEAD_HALF
    cx = HEAD_X                     # (its middle over citylamps.HEAD: the lens rows' point)
    cz = HEAD_UNDER + hz
    m.box(HEAD, (cx, 0.0, cz), (hx, hy, hz))
    m.box(LENS, (cx + 0.02, 0.0, HEAD_UNDER - 0.004), (hx * 0.8, hy * 0.75, 0.006))
    return cx


def lamp(detail):
    m = Mesh(12 if detail == 0 else 8)
    segs = 12 if detail == 0 else 8 if detail == 1 else 6
    pts, radii = path(detail)
    sweep(m, POLE, pts, radii, segs)
    if detail < 2:
        m.box(POLE, (0.0, 0.0, 0.03), (0.21, 0.21, 0.03))         # the base plate
        m.box(HEAD, (0.13, 0.0, 0.9), (0.012, 0.06, 0.18))        # the hand hole's cover
    luminaire(m, pts[-1])
    return m


def collision():
    m = Mesh(6)
    pts, radii = path(2)
    sweep(m, POLE, [(0.0, 0.0, -0.2), (0.0, 0.0, BEND_Z)], [0.12, 0.08], 8)
    return m


def materials(out):
    data = {}
    for name, colour in COLOURS.items():
        stage = {"baseColorFactor": [*colour, 1.0], "metallicFactor": 0.6 if name == POLE else 0.1,
                 "roughnessFactor": 0.5 if name == POLE else 0.4}
        data[name] = {"name": name, "mapTo": name, "class": "Material", "version": 1.5,
                      "persistentId": str(uuid.uuid5(uuid.NAMESPACE_URL, "beamng-earth:jp-lamps:" + name)),
                      "Stages": [stage], "doubleSided": False}
    (out / "main.materials.json").write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))


def build(out=OUT):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    lods = [(96, lamp(0)), (24, lamp(1)), (2, lamp(2))]
    path_ = out / (NAME + ".dae")
    write_dae(path_, NAME, lods, collision())
    xml = path_.read_text(encoding="utf-8").replace("tools/build_rail_crossing_props.py", "japan/build_jp_lamps.py")
    path_.write_bytes(xml.encode("utf-8"))
    materials(out)
    pts, _ = path(0)
    return {NAME: {"lod_triangles": [sum(map(len, mm.tri.values())) for _, mm in lods],
                   "arm_end": [round(v, 3) for v in pts[-1]]}}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
