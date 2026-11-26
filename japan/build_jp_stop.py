"""Build Japan's stop sign (規制標識 330-A「一時停止」: the red inverted triangle, 止まれ / STOP) for the road tiles'
stop rows inside Japan (poleprofiles.japan_signals; the user, 2026-11-27: "交通標識 ... 日本っぽくない").

    .venv/Scripts/python.exe japan/build_jp_stop.py

The face is japan/sign_art/japan_road_sign_330-A.svg (Wikimedia Commons, Monaneko, public domain: the drawing of
道路標識、区画線及び道路標示に関する命令 別表第2; sources.json), its checksum checked, rasterised here with numpy
and Pillow only (no system fonts, no outside renderer: the drawing is paths, its triangle three strokes over a fill).
The mesh is the sign's outline (the triangle with its round-joined rim), its front facing -Y as the stock stop sign's
(furniture.approach_pose), on a grey steel pole. Catalog height 3.0 m, the stock sign's, so the rows' heights scale it
by 1: the plate 0.8 m wide, its top 2.95 m up (Japan's signs stand high over the pavement).
"""
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import uuid

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from build_rail_crossing_props import Mesh, write_dae  # noqa: E402

ART = ROOT / "japan/sign_art"
SVG = ART / "japan_road_sign_330-A.svg"
VFS = "/levels/beamng_earth/art/shapes/beamngEarth/jp_signs"
OUT = ROOT / "mod/beamng_earth" / VFS.lstrip("/")
NAME = "bne_jp_stop"
FACE, STEEL, BACK = "bne_jp_stop_face", "bne_jp_sign_steel", "bne_jp_sign_back"
# Japan's speed-limit numbers (規制標識 323: blue on white in the red ring): the stock lettering material's glyphs
# (roadside/exit.materials.json's bne_guide_letters_black) in the signs' blue; signstream swaps it in Japan
LETTERS_BLUE = "bne_jp_letters_blue"
LETTERS_OPACITY = "/levels/beamng_earth/art/shapes/beamngEarth/roadside/sign_letters_o.data.dds"
SIGN_BLUE = [0.0, 0.06, 0.30, 1.0]     # (linear: about sRGB 0, 70, 150)
# Japan's white guard rails (the mod's jpguardrail.lua: the stock Italy pieces with this material): the stock rail's
# normal map on white paint
GUARDRAIL_WHITE = "bne_jp_guardrail_white"
GUARDRAIL_NORMAL = "/assets/materials/trim/metal/m_italy_guardrails/t_italy_guardrails_nm.normal.png"
TEX = 512
SS = 2                          # supersampling
HEIGHT = 3.0                    # catalog height (the stock stop sign's: furniture rows carry 3.0)
PLATE_W = 0.8                   # m, the outline's width
TOP = 2.95                      # m, the plate's top edge
RED = (190, 18, 30)             # #be121e


def _tokens(d):
    return re.findall(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)


def path_rings(d, steps=12):
    """[(k, 2) polyline] of an SVG path's subpaths (M L H V C S Q Z, absolute and relative), curves flattened."""
    t = _tokens(d)
    i, cmd = 0, None
    cur = np.zeros(2)
    start = np.zeros(2)
    last_c = None
    rings, ring = [], []

    def num():
        nonlocal i
        v = float(t[i])
        i += 1
        return v
    while i < len(t):
        if re.match(r"[A-Za-z]", t[i]):
            cmd = t[i]
            i += 1
            if cmd in "Zz":
                if ring:
                    rings.append(np.array(ring))
                ring = []
                cur = start.copy()
                last_c = None
                continue
        rel = cmd.islower()
        c = cmd.upper()
        base = cur if rel else np.zeros(2)
        if c == "M":
            cur = base + [num(), num()]
            if ring:
                rings.append(np.array(ring))
            ring = [cur.copy()]
            start = cur.copy()
            cmd = "l" if rel else "L"           # (more pairs after a moveto are linetos)
            last_c = None
        elif c == "L":
            cur = base + [num(), num()]
            ring.append(cur.copy())
            last_c = None
        elif c == "H":
            x = num()
            cur = np.array([cur[0] + x if rel else x, cur[1]])
            ring.append(cur.copy())
            last_c = None
        elif c == "V":
            y = num()
            cur = np.array([cur[0], cur[1] + y if rel else y])
            ring.append(cur.copy())
            last_c = None
        elif c in "CS":
            if c == "C":
                p1 = base + [num(), num()]
            else:
                p1 = 2 * cur - last_c if last_c is not None else cur.copy()
            p2 = base + [num(), num()]
            p3 = base + [num(), num()]
            for s in np.linspace(0, 1, steps + 1)[1:]:
                q = ((1 - s) ** 3) * cur + 3 * ((1 - s) ** 2) * s * p1 + 3 * (1 - s) * s * s * p2 + s ** 3 * p3
                ring.append(q)
            last_c, cur = p2, p3
        elif c == "Q":
            p1 = base + [num(), num()]
            p2 = base + [num(), num()]
            for s in np.linspace(0, 1, steps + 1)[1:]:
                ring.append((1 - s) ** 2 * cur + 2 * (1 - s) * s * p1 + s * s * p2)
            last_c, cur = None, p2
        else:
            raise ValueError(f"unsupported path command {cmd}")
    if ring:
        rings.append(np.array(ring))
    return rings


def fill(rings, w, h, evenodd=False):
    """(h, w) bool: the rings' inside (pixel centres), the non-zero or even-odd rule."""
    E = []
    for r in rings:
        a, b = r, np.roll(r, -1, axis=0)
        E.append(np.concatenate([a, b], 1))
    E = np.concatenate(E)
    E = E[E[:, 1] != E[:, 3]]
    out = np.zeros((h, w), bool)
    xs = np.arange(w) + 0.5
    for y in range(h):
        yc = y + 0.5
        lo, hi = np.minimum(E[:, 1], E[:, 3]), np.maximum(E[:, 1], E[:, 3])
        e = E[(lo <= yc) & (hi > yc)]
        if not len(e):
            continue
        x = e[:, 0] + (yc - e[:, 1]) * (e[:, 2] - e[:, 0]) / (e[:, 3] - e[:, 1])
        dirn = np.where(e[:, 3] > e[:, 1], 1, -1)
        o = np.argsort(x)
        x, dirn = x[o], dirn[o]
        wind = np.cumsum(dirn) if not evenodd else np.cumsum(np.ones_like(dirn)) % 2
        inside = wind != 0
        k = np.searchsorted(x, xs)              # crossings left of each pixel
        out[y] = np.where(k > 0, inside[np.maximum(k - 1, 0)], False)
    return out


def seg_dist(px, py, ring):
    """(h, w) distance of pixel centres to a closed polyline."""
    d = np.full(px.shape, np.inf)
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        v = b - a
        L = float(v @ v)
        t = np.clip(((px - a[0]) * v[0] + (py - a[1]) * v[1]) / (L if L > 0 else 1.0), 0, 1)
        d = np.minimum(d, np.hypot(px - (a[0] + t * v[0]), py - (a[1] + t * v[1])))
    return d


def _style(attrs):
    st = re.search(r'style="([^"]*)"', attrs)
    out = {}
    for kv in (st.group(1).split(";") if st else ()):
        if ":" in kv:
            k, v = kv.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def parse(svg_text):
    """(viewBox (w, h), translate (tx, ty), [(rings, style)])."""
    vb = [float(v) for v in re.search(r'viewBox="([^"]*)"', svg_text).group(1).split()]
    tr = re.search(r'transform="translate\(([-\d.e]+),([-\d.e]+)\)"', svg_text)
    tx, ty = (float(tr.group(1)), float(tr.group(2))) if tr else (0.0, 0.0)
    paths = []
    for m in re.finditer(r"<path(.*?)/>", svg_text, re.S):
        a = m.group(1)
        d = re.search(r'\sd="([^"]*)"', a).group(1)
        paths.append(([r + [tx, ty] for r in path_rings(d)], _style(a)))
    return (vb[2], vb[3]), (tx, ty), paths


def texture(svg_text, size=TEX):
    """The face (size x size RGB) of the drawing stretched over its viewBox, and the triangle (3, 2) in viewBox units
    with its rim's half width."""
    (W, H), _, paths = parse(svg_text)
    n = size * SS
    px, py = np.meshgrid((np.arange(n) + 0.5) * W / n, (np.arange(n) + 0.5) * H / n)
    img = np.zeros((n, n, 3), np.float64) + RED            # (outside the sign: red, no fringe at its edge)
    tri, rim = None, 0.0
    for rings, st in paths:
        if len(rings) == 1 and len(rings[0]) == 3:          # the triangle's strokes and fill
            r = rings[0]
            if tri is None:
                tri = r
            d = seg_dist(px, py, r)
            sw = float(st.get("stroke-width", 0) or 0)
            rim = max(rim, sw / 2)
            if st.get("fill", "none") != "none":
                inside = fill([r], n, n) if False else _tri_inside(px, py, r)
                img[inside] = _hex(st["fill"])
            if st.get("stroke", "none") != "none" and sw > 0:
                img[d <= sw / 2] = _hex(st["stroke"])
        else:                                               # the letters
            scaled = [np.stack([q[:, 0] * n / W, q[:, 1] * n / H], 1) for q in rings]
            m = fill(scaled, n, n, evenodd=st.get("fill-rule") == "evenodd")
            img[m] = _hex(st.get("fill", "#ffffff"))
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize((size, size), Image.Resampling.LANCZOS)
    return im, tri, rim


def _tri_inside(px, py, r):
    s = []
    for a, b in zip(r, np.roll(r, -1, axis=0)):
        s.append((b[0] - a[0]) * (py - a[1]) - (b[1] - a[1]) * (px - a[0]) >= 0)
    return (s[0] & s[1] & s[2]) | (~s[0] & ~s[1] & ~s[2])


def outline(tri, rim, arc_steps=6):
    """The triangle offset by rim with round corners, (k, 2) in viewBox units, counter-clockwise on screen (y down)."""
    c = tri.mean(0)
    pts = []
    for i in range(3):
        p, a, b = tri[i], tri[i - 1], tri[(i + 1) % 3]
        n1 = _out_normal(a, p, c)
        n2 = _out_normal(p, b, c)
        a1, a2 = math.atan2(n1[1], n1[0]), math.atan2(n2[1], n2[0])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for s in np.linspace(0, 1, arc_steps + 1):
            ang = a1 + s * da
            pts.append(p + rim * np.array([math.cos(ang), math.sin(ang)]))
    pts = np.array(pts)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    return pts[np.argsort(ang)]


def _out_normal(a, b, c):
    v = b - a
    n = np.array([v[1], -v[0]]) / max(np.hypot(*v), 1e-9)
    return n if (a - c) @ n > 0 else -n


def panel(out_vb, size_vb, detail=True):
    W, H = size_vb
    xs, ys = out_vb[:, 0], out_vb[:, 1]
    k = PLATE_W / float(xs.max() - xs.min())
    cx = float(xs.max() + xs.min()) / 2
    top = float(ys.min())

    def to_m(x, y):
        return (x - cx) * k, TOP - (y - top) * k
    m = Mesh(10 if detail else 5)
    front = [(to_m(x, y)[0], -0.055, to_m(x, y)[1]) for x, y in out_vb]
    uvs = [(x / W, 1.0 - y / H) for x, y in out_vb]
    # (the points run counter-clockwise on the drawing, y down: seen from -Y with z up that is clockwise: reversed)
    m.face(FACE, front[::-1], uvs[::-1])
    back = [(x, -0.03, z) for x, _, z in front]
    m.face(BACK, back)
    for i in range(len(front)):
        j = (i + 1) % len(front)
        m.face(BACK, [front[i], back[i], back[j], front[j]][::-1])
    bottom = min(z for _, _, z in front)
    m.cylinder(STEEL, 0.0, 0.0, -0.035, TOP - 0.05, 0.030)
    if detail:
        for z in (bottom + 0.12, TOP - 0.12):
            m.box(STEEL, (0.0, -0.015, z), (0.08, 0.02, 0.02))
    return m


def collision():
    m = Mesh(4)
    m.box(STEEL, (0.0, 0.0, TOP / 2), (0.035, 0.035, TOP / 2))
    return m


def material(name, **stage):
    return {"name": name, "mapTo": name, "class": "Material", "version": 1.5,
            "persistentId": str(uuid.uuid5(uuid.NAMESPACE_URL, "beamng-earth/" + name)), "Stages": [stage, {}, {}, {}]}


def build(out=OUT):
    src = json.loads((ART / "sources.json").read_text(encoding="utf-8"))["330-A"]
    data = SVG.read_bytes().replace(b"\r\n", b"\n")       # (git autocrlf checkouts: the drawing as LF bytes)
    if hashlib.sha256(data).hexdigest() != src["sha256"]:
        raise ValueError("330-A drawing checksum mismatch")
    text = data.decode("utf-8")
    for tag in ("<text", "<image", "<script", "<foreignObject"):
        if tag in text:
            raise ValueError("the drawing must be local vector paths only")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    im, tri, rim = texture(text)
    im.save(out / (NAME + ".png"), optimize=True)
    (W, H), _, _ = parse(text)
    ol = outline(tri, rim)
    write_dae(str(out / (NAME + ".dae")), "jp_stop", [(40, panel(ol, (W, H))), (4, panel(ol, (W, H), False))],
              collision())
    mats = {FACE: material(FACE, baseColorMap=VFS + "/" + NAME + ".png", baseColorFactor=[1, 1, 1, 1],
                           roughnessFactor=0.48, metallicFactor=0.0, retroreflectivity=0.8),
            STEEL: material(STEEL, baseColorFactor=[0.62, 0.64, 0.65, 1], metallicFactor=0.6, roughnessFactor=0.45),
            BACK: material(BACK, baseColorFactor=[0.55, 0.57, 0.58, 1], metallicFactor=0.5, roughnessFactor=0.55)}
    mats[GUARDRAIL_WHITE] = material(GUARDRAIL_WHITE, baseColorFactor=[0.80, 0.81, 0.80, 1], normalMap=GUARDRAIL_NORMAL,
                                     roughnessFactor=0.45, metallicFactor=0.05, vertColor=True)
    mats[LETTERS_BLUE] = dict(material(LETTERS_BLUE, baseColorFactor=SIGN_BLUE, roughnessFactor=0.65, metallicFactor=0.0,
                                       opacityMap=LETTERS_OPACITY, opacityFactor=1.0),
                              castShadows=False, alphaTest=True, alphaRef=64, translucent=False)
    (out / "main.materials.json").write_text(json.dumps(mats, indent=2) + "\n", encoding="utf-8")
    (out / "SIGN_ART.NOTICE.md").write_text(
        "# Japan's sign faces\n\n"
        f"- {NAME}.png: [{src['title']}]({src['page']}), {src['artist']}, {src['license']} ({src['credit']}). "
        "Rasterised by japan/build_jp_stop.py.\n", encoding="utf-8")
    return ol, im.size


if __name__ == "__main__":
    ol, size = build()
    print(f"{NAME}: outline {len(ol)} points, texture {size}")
