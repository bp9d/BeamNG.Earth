"""Build Japan's traffic signal (unlit: the stock boom's lights are not wired to it) and the monorail's viaduct pieces
(the user, 2026-11-27: "信号機が日本っぽくない", "モノレールの高架がない"). No Blender, no outside assets: tools/
build_rail_crossing_props' Mesh / write_dae, as japan/build_jp_lamps.py.

    .venv/Scripts/python.exe japan/build_jp_props.py

Metres, Z up, ground origin.
- bne_jp_signal: the left-kerb signal of left-hand traffic in the frame of the stock boom's reflection (signal_left,
  furniture.signal_spot's rows): the pole at the origin, the arm over the road along +X, the horizontal three-lamp head
  (green, yellow, red from the kerb out: red nearest the road's middle) facing -Y, toward the drivers. Catalog height
  9.4 m like the stock boom, so the rows' heights scale it by 1.
- bne_jp_signal_lit: the same with its lenses on the stock signal's switchable material (instanced_trafficlight: the
  traffic signals' controller lights them, its palette's red / amber / green bands by the lenses' UVs, LIT_V): the head
  navgraph.lua raises where the AI's signals switch (approach flag 2, server navgraph._signals in Japan).
- bne_jp_monorail_beam: a straddle monorail's track beam, BEAM_LEN m along +X, its underside at the origin.
- bne_jp_monorail_pier: a concrete column with a cap, PIER_H m to the beam's underside.
- bne_jp_monorail_pier_a3 / a6 / a9 / a12 / a15: an offset pier beside the street (japan/monorail.py: where the beam
  is over a carriageway): the column at the origin, its cross arm along +X out to the beam's axis 3 to 15 m away (the
  long ones deeper; monorail.py pairs them from both kerbs where it can, a gate over a wide street).
- bne_jp_monorail_pier_t4 / t5 / t6 / t7: a double track's T pier (japan/monorail.py: one column between the two
  lines, its cap along X under both beams, their axes up to 4 / 5 / 6 / 7 m apart).
"""
import json
import math
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tools"))
from build_rail_crossing_props import Mesh, write_dae  # noqa: E402

OUT = ROOT / "mod/beamng_earth/levels/beamng_earth/art/shapes/beamngEarth/jp_props"
GRAIN = "/levels/beamng_earth/art/shapes/beamngEarth/regional_poles/concrete_grain.png"
STEEL, HOUSING, VISOR, GREEN, AMBER, RED, CONCRETE = ("bne_jp_steel", "bne_jp_sig_housing", "bne_jp_sig_visor",
                                                       "bne_jp_sig_green", "bne_jp_sig_amber", "bne_jp_sig_red",
                                                       "bne_jp_concrete")
COLOURS = {STEEL: (0.62, 0.64, 0.64), HOUSING: (0.70, 0.71, 0.70), VISOR: (0.10, 0.10, 0.11),
           GREEN: (0.05, 0.30, 0.26), AMBER: (0.35, 0.22, 0.03), RED: (0.32, 0.04, 0.03), CONCRETE: (0.66, 0.65, 0.62)}

LIT = "instanced_trafficlight"  # (the stock material, art/shapes/objects: not defined here)
LIT_V = {"green": 0.166, "amber": 0.496, "red": 0.83}     # its palette's bands: green v < 0.332, amber to 0.66, red over
LIT_UV_R = (0.15, 0.12)         # the lens disc's half extent in u, v (inside its band)
SIGNAL_H = 9.4                  # the catalog height (the stock boom's: furniture rows carry 9.4)
POLE_TOP = 6.4
ARM_Z = 5.6                     # the arm's axis
ARM_LEN = 4.8
HEAD_X = (3.2, 4.6)             # the head's extent along the arm
HEAD_Z = 5.25                   # its middle
HEAD_HALF_YZ = (0.17, 0.22)

BEAM_LEN = 10.0                 # one beam piece (the rows put one every BEAM_LEN m along the line)
BEAM_HALF = (0.425, 0.80)       # half width, half height (a straddle beam ~0.85 x 1.6 m)
PIER_H = 9.5                    # ground to the beam's underside
PIER_ARMS = (3, 6, 9, 12, 15)   # the offset piers' arms (m, column to beam: monorail.PIER_ARMS)
LONG_ARM = 9                    # longer arms are deeper (a girder over a wide street)
TWIN_SPANS = (4, 5, 6, 7)       # the T piers' spans (m between the beams' axes: monorail.TWIN_SPANS)


def ring(r, z, segs, cx=0.0, cy=0.0):
    return [(cx + r * math.cos(2 * math.pi * i / segs), cy + r * math.sin(2 * math.pi * i / segs), z)
            for i in range(segs)]


def column(m, mat, z0, z1, r0, r1, segs, cx=0.0, cy=0.0):
    a, b = ring(r0, z0, segs, cx, cy), ring(r1, z1, segs, cx, cy)
    for i in range(segs):
        j = (i + 1) % segs
        m.face(mat, [a[i], a[j], b[j], b[i]])
    m.face(mat, list(reversed(a)))
    m.face(mat, b)


def signal(detail, lit=False):
    m = Mesh(12)
    segs = 12 if detail == 0 else 8 if detail == 1 else 6
    column(m, STEEL, 0.0, POLE_TOP, 0.13, 0.09, segs)
    # the arm: a tapered tube along +X at ARM_Z (boxes: square enough at its size)
    m.box(STEEL, (ARM_LEN / 2, 0.0, ARM_Z), (ARM_LEN / 2, 0.055, 0.055))
    if detail < 2:
        m.box(STEEL, (0.35, 0.0, ARM_Z - 0.35), (0.35, 0.03, 0.03),     # the brace under the arm
              [(0.707, 0, 0.707), (0, 1, 0), (-0.707, 0, 0.707)])      # (up from the pole to the arm)
        m.box(STEEL, ((HEAD_X[0] + HEAD_X[1]) / 2, 0.0, (ARM_Z + HEAD_Z + HEAD_HALF_YZ[1]) / 2),
              (0.03, 0.03, (ARM_Z - HEAD_Z - HEAD_HALF_YZ[1]) / 2 + 0.03))     # the hanger
    # the head: a flat housing, three lenses on its -Y face, each under a visor
    hx = (HEAD_X[1] - HEAD_X[0]) / 2
    cx = (HEAD_X[0] + HEAD_X[1]) / 2
    hy, hz = HEAD_HALF_YZ
    m.box(HOUSING, (cx, 0.0, HEAD_Z), (hx, hy, hz))
    step = 2 * hx / 3
    for k, mat in enumerate((GREEN, AMBER, RED)):          # (from the kerb out: green, yellow, red)
        lx = HEAD_X[0] + step * (k + 0.5)
        r = min(step, 2 * hz) * 0.38
        n = 16 if detail == 0 else 10 if detail == 1 else 6
        pts = [(lx + r * math.cos(2 * math.pi * i / n), -hy - 0.006, HEAD_Z + r * math.sin(2 * math.pi * i / n))
               for i in range(n)]
        if lit:
            vc = LIT_V[{GREEN: "green", AMBER: "amber", RED: "red"}[mat]]
            uvs = [(0.5 + LIT_UV_R[0] * math.cos(2 * math.pi * i / n), vc + LIT_UV_R[1] * math.sin(2 * math.pi * i / n))
                   for i in range(n)]
            m.face(LIT, pts, uvs)                           # (counter-clockwise seen from -Y)
            # (the material adds its light: a dark lens under it, as the stock's, an unlit lamp black, not the housing)
            m.face(VISOR, [(x, y + 0.003, z) for x, y, z in pts])
        else:
            m.face(mat, pts)                                # (counter-clockwise seen from -Y)
        if detail < 2:
            m.box(VISOR, (lx, -hy - 0.12, HEAD_Z + r + 0.01), (r + 0.02, 0.12, 0.008))       # the visor's top
            for sx in (-1, 1):
                m.box(VISOR, (lx + sx * (r + 0.02), -hy - 0.09, HEAD_Z + 0.1), (0.006, 0.09, r * 0.6))
    if detail < 2:
        m.box(HOUSING, (0.0, -0.14, 2.6), (0.10, 0.04, 0.22))     # the pedestrian push box (a plain box)
    return m


def signal_collision():
    m = Mesh(6)
    column(m, STEEL, -0.2, POLE_TOP, 0.14, 0.1, 8)
    return m


def beam(detail):
    m = Mesh(6)
    hw, hh = BEAM_HALF
    m.box(CONCRETE, (BEAM_LEN / 2, 0.0, hh), (BEAM_LEN / 2 + 0.03, hw, hh))
    return m


def beam_collision():
    return beam(2)


def pier(detail):
    m = Mesh(12)
    segs = 16 if detail == 0 else 10 if detail == 1 else 6
    column(m, CONCRETE, 0.0, PIER_H - 0.9, 0.75, 0.7, segs)
    m.box(CONCRETE, (0.0, 0.0, PIER_H - 0.45), (0.9, 1.0, 0.45))          # the cap under the beam
    return m


def pier_collision():
    m = Mesh(6)
    column(m, CONCRETE, -0.2, PIER_H - 0.9, 0.75, 0.7, 8)
    return m


def arm_pier(arm):
    def build(detail):
        m = Mesh(12)
        segs = 16 if detail == 0 else 10 if detail == 1 else 6
        hd = 0.55 if arm <= LONG_ARM else 0.8                                             # (the arm's half depth)
        column(m, CONCRETE, 0.0, PIER_H - 2 * hd, 0.75 if arm <= LONG_ARM else 0.9, 0.7, segs)
        m.box(CONCRETE, (arm / 2.0, 0.0, PIER_H - hd), (arm / 2.0 + 0.9, 0.8, hd))         # the cross arm under the beam
        if detail < 2:                                                                    # (its haunch over the column)
            m.box(CONCRETE, (0.0, 0.0, PIER_H - 2 * hd - 0.4), (0.8 if arm <= LONG_ARM else 0.95, 0.75, 0.4))
        return m
    return build


def twin_pier(span):
    def build(detail):
        m = Mesh(12)
        segs = 16 if detail == 0 else 10 if detail == 1 else 6
        hx = span / 2.0 + 0.9                                                             # (past each beam's side)
        column(m, CONCRETE, 0.0, PIER_H - 1.3, 0.9, 0.75, segs)
        m.box(CONCRETE, (0.0, 0.0, PIER_H - 0.6), (hx, 0.8, 0.6))                         # the cap under both beams
        if detail < 2:                                                                    # (its haunch over the column)
            m.box(CONCRETE, (0.0, 0.0, PIER_H - 1.6), (1.4, 0.8, 0.4))
        return m
    return build


def signal_lit(detail):
    m = signal(detail, lit=True)
    m.rgb = [(1.0, 1.0, 1.0)] * len(m.p)                   # (the material's vertColor / vertColorEmissive: full)
    return m


MODELS = {"bne_jp_signal": (signal, signal_collision), "bne_jp_signal_lit": (signal_lit, signal_collision), "bne_jp_monorail_beam": (beam, beam_collision),
          "bne_jp_monorail_pier": (pier, pier_collision)}
MODELS.update({"bne_jp_monorail_pier_a%d" % a: (arm_pier(float(a)), pier_collision) for a in PIER_ARMS})
MODELS.update({"bne_jp_monorail_pier_t%d" % a: (twin_pier(float(a)), pier_collision) for a in TWIN_SPANS})


def materials(out):
    data = {}
    for name, colour in COLOURS.items():
        stage = {"baseColorFactor": [*colour, 1.0], "metallicFactor": 0.6 if name == STEEL else 0.0,
                 "roughnessFactor": 0.9 if name == CONCRETE else 0.5}
        if name == CONCRETE:
            stage["baseColorMap"] = GRAIN
        if name in (GREEN, AMBER, RED):
            stage["roughnessFactor"] = 0.15
        data[name] = {"name": name, "mapTo": name, "class": "Material", "version": 1.5,
                      "persistentId": str(uuid.uuid5(uuid.NAMESPACE_URL, "beamng-earth:jp-props:" + name)),
                      "Stages": [stage], "doubleSided": name in (GREEN, AMBER, RED)}
    (out / "main.materials.json").write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))


def build(out=OUT):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    info = {}
    for name, (fn, col) in MODELS.items():
        lods = [(96, fn(0)), (24, fn(1)), (2, fn(2))]
        path = out / (name + ".dae")
        write_dae(path, name, lods, col())
        xml = path.read_text(encoding="utf-8").replace("tools/build_rail_crossing_props.py", "japan/build_jp_props.py")
        path.write_bytes(xml.encode("utf-8"))
        info[name] = [sum(map(len, mm.tri.values())) for _, mm in lods]
    materials(out)
    return info


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
