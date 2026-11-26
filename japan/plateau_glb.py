#!/usr/bin/env python3
"""PLATEAU LOD2 buildings as 3D models (glTF binary) for BeamNG.Earth's local models (EJ_PLAN §0.5 D).

    # the LOD2 buildings within 150 m of Kokura station, at most 30, textures at most 512 px
    .venv/Scripts/python.exe japan/plateau_glb.py japan/plateau/40100_kitakyushu-shi_city_2020_citygml_7_op.zip \\
        --near 33.886 130.882 --radius 150 --max 30

    # another place's too, keeping the models already installed (Kokura's); only cities with textures are worth it
    # (of the zips here, Kitakyushu 2020's: Fukuoka / Kanazawa 2024's and Munakata's have none, plain grey-white
    # boxes are no better than the procedural buildings' facades)
    .venv/Scripts/python.exe japan/plateau_glb.py japan/plateau/40100_kitakyushu-shi_city_2020_citygml_7_op.zip \\
        --near 33.8835 130.8810 --radius 150 --max 30 --add

    # what is installed / remove them
    .venv/Scripts/python.exe japan/plateau_glb.py --list
    .venv/Scripts/python.exe japan/plateau_glb.py --clean

Each building's LOD2 surfaces (bldg:RoofSurface / WallSurface / GroundSurface, its BuildingParts' too) become one
.glb: the polygons triangulated (ear clipping on their own plane), in metres east / up / south of the middle of the
building's outline (glTF's +Y up; the server turns it to BeamNG's Z up), the lowest point on the ground. Where the
city has textures (app:ParameterizedTexture: Kitakyushu's photo atlases, one or a few per building) the surfaces
take them (the atlas embedded as a JPEG, at most --tex px); the rest are one plain grey-white material.

The files go to the game's user folder, temp/beamngEarth/threedmr_cache/ (the server's local models,
local_models/README.md), with an entry each in its local_models.json (ours are the files named plateau_*: the
player's own entries are kept). The server leaves out the procedural buildings under a model and rebuilds the
places it was used in (threedmr.local_signature is in the road tiles' keys). Run it with the server's Python
(.venv): numpy and Pillow.
"""
import argparse
import io
import json
import math
import os
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

try:
    from PIL import Image
except ImportError:                     # (no textures without it)
    Image = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_BLDG = "{http://www.opengis.net/citygml/building/2.0}"
_GML = "{http://www.opengis.net/gml}"
_APP = "{http://www.opengis.net/citygml/appearance/2.0}"
SURFACES = ("RoofSurface", "WallSurface", "GroundSurface")
M_LAT = 110540.0                        # m per degree of latitude / of longitude at the equator
M_LON = 111320.0
PLAIN = (0.82, 0.80, 0.76)              # sRGB of an untextured surface
PREFIX = "plateau_"
TEX_PX = 512


# ------------------------------------------------------------------------------------------------ where
def user_cache_dir():
    """<the game's user folder>/temp/beamngEarth/threedmr_cache (apppaths' saved user folder, else the default)."""
    user = None
    try:
        sys.path.insert(0, ROOT)
        import apppaths
        user = apppaths.saved_user_dir()
    except Exception:
        user = None
    if not user:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
        user = os.path.join(base, "BeamNG", "BeamNG.drive", "current")
    return os.path.join(user, "temp", "beamngEarth", "threedmr_cache")


def mesh3(lat, lon):
    """The 3rd (1 km) mesh code of a point (the PLATEAU files' names)."""
    p = int(math.floor(lat * 1.5))
    u = int(math.floor(lon)) - 100
    fq = (lat * 1.5 - p) * 8
    fv = (lon - math.floor(lon)) * 8
    q, v = int(fq), int(fv)
    r, w = int((fq - q) * 10), int((fv - v) * 10)
    return f"{p:02d}{u:02d}{q}{v}{r}{w}"


def meshes_near(lat, lon, radius_m):
    out = set()
    dlat = radius_m / M_LAT
    dlon = radius_m / (M_LON * math.cos(math.radians(lat)))
    for a in (-dlat, 0.0, dlat):
        for b in (-dlon, 0.0, dlon):
            out.add(mesh3(lat + a, lon + b))
    return sorted(out)


# ------------------------------------------------------------------------------------------------ geometry
def _ring(poly):
    pos = poly.find(f"{_GML}exterior/{_GML}LinearRing/{_GML}posList")
    if pos is None or not pos.text:
        return None
    v = np.array([float(t) for t in pos.text.split()], np.float64)
    pts = v[: len(v) // 3 * 3].reshape(-1, 3)          # lat, lon, height
    if len(pts) >= 2 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    return pts if len(pts) >= 3 else None


def triangulate(pts):
    """Triangles (index triples) of a planar simple polygon pts (n, 3), by ear clipping on its own plane (Newell's
    normal: the polygon's winding kept). [] for a degenerate one."""
    n = len(pts)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    nx = ny = nz = 0.0
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    ax = int(np.argmax(np.abs([nx, ny, nz])))
    if max(abs(nx), abs(ny), abs(nz)) < 1e-12:
        return []
    keep = [i for i in range(3) if i != ax]
    p2 = pts[:, keep]
    sign = (nx, ny, nz)[ax]
    if ax == 1:                      # (dropping y flips the 2-D orientation)
        sign = -sign
    ccw = sign > 0

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        d1, d2, d3 = cross(a, b, p), cross(b, c, p), cross(c, a, p)
        neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
        return not (neg and pos)

    idx = list(range(n))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 4 * n * n:
        guard += 1
        ear = False
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            c = cross(p2[i0], p2[i1], p2[i2])
            if (c > 0) != ccw or abs(c) < 1e-14:
                continue
            if any(inside(p2[j], p2[i0], p2[i1], p2[i2]) for j in idx if j not in (i0, i1, i2)):
                continue
            out.append((i0, i1, i2))
            idx.pop(k)
            ear = True
            break
        if not ear:                  # (a self-touching or collinear leftover: a fan of what is left)
            break
    if len(idx) >= 3:
        out += [(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)]
    return out


# ------------------------------------------------------------------------------------------------ CityGML
def read_textures(root):
    """{polygon gml:id: (image path relative to the gml, [(u, v), ...])} of a gml's parameterized textures."""
    out = {}
    for tex in root.iter(f"{_APP}ParameterizedTexture"):
        uri = tex.find(f"{_APP}imageURI")
        if uri is None or not uri.text:
            continue
        img = uri.text.strip()
        for tgt in tex.iter(f"{_APP}target"):
            pid = (tgt.get("uri") or "").lstrip("#")
            tc = tgt.find(f"{_APP}TexCoordList/{_APP}textureCoordinates")
            if pid and tc is not None and tc.text:
                v = [float(t) for t in tc.text.split()]
                out[pid] = (img, [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)])
    return out


def building_polys(building):
    """[(polygon gml:id, pts (n, 3) lat / lon / height)] of a building's LOD2 surfaces."""
    out = []
    for tag in SURFACES:
        for surf in building.iter(f"{_BLDG}{tag}"):
            for poly in surf.iter(f"{_GML}Polygon"):
                pts = _ring(poly)
                if pts is not None:
                    out.append((poly.get(f"{_GML}id"), pts))
    return out


# ------------------------------------------------------------------------------------------------ glTF
def _pad(b, fill=b"\x00"):
    return b + fill * ((4 - len(b) % 4) % 4)


def write_glb(prims, images):
    """GLB bytes of one mesh of primitives [(positions (n, 3) f32, uvs (n, 2) f32 or None, indices (m,) u32,
    material index)], materials: one per image (bytes of a JPEG) and a plain last one."""
    bin_parts, views, accessors = [], [], []
    offset = 0

    def add(data, target=None):
        nonlocal offset
        b = _pad(data)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(data),
                      **({"target": target} if target else {})})
        bin_parts.append(b)
        offset += len(b)
        return len(views) - 1

    gl_prims = []
    for pos, uv, ind, mat in prims:
        pv = add(pos.astype("<f4").tobytes(), 34962)
        accessors.append({"bufferView": pv, "componentType": 5126, "count": len(pos), "type": "VEC3",
                          "min": pos.min(0).tolist(), "max": pos.max(0).tolist()})
        attrs = {"POSITION": len(accessors) - 1}
        if uv is not None:
            tv = add(uv.astype("<f4").tobytes(), 34962)
            accessors.append({"bufferView": tv, "componentType": 5126, "count": len(uv), "type": "VEC2"})
            attrs["TEXCOORD_0"] = len(accessors) - 1
        iv = add(ind.astype("<u4").tobytes(), 34963)
        accessors.append({"bufferView": iv, "componentType": 5125, "count": len(ind), "type": "SCALAR"})
        gl_prims.append({"attributes": attrs, "indices": len(accessors) - 1, "material": mat})
    gl_images, textures, materials = [], [], []
    for data in images:
        bv = add(data)
        gl_images.append({"bufferView": bv, "mimeType": "image/jpeg"})
        textures.append({"source": len(gl_images) - 1})
        materials.append({"pbrMetallicRoughness": {"baseColorTexture": {"index": len(textures) - 1},
                                                   "metallicFactor": 0.0, "roughnessFactor": 0.9},
                          "doubleSided": True})
    materials.append({"pbrMetallicRoughness": {"baseColorFactor": [*(c ** 2.2 for c in PLAIN), 1.0],
                                               "metallicFactor": 0.0, "roughnessFactor": 0.9}, "doubleSided": True})
    gltf = {"asset": {"version": "2.0", "generator": "BeamNG.Earth japan/plateau_glb.py"},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": gl_prims}], "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": offset}], "materials": materials}
    if gl_images:
        gltf["images"], gltf["textures"] = gl_images, textures
    js = _pad(json.dumps(gltf, separators=(",", ":")).encode(), b" ")
    binb = b"".join(bin_parts)
    total = 12 + 8 + len(js) + 8 + len(binb)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binb), 0x004E4942) + binb)


def _jpeg(z, path, max_px):
    if Image is None or path not in z.namelist():
        return None
    with z.open(path) as fh:
        img = Image.open(fh)
        img.draft("RGB", (max_px, max_px))
        img = img.convert("RGB")
        img.thumbnail((max_px, max_px))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return buf.getvalue()


def building_glb(polys, textures, z, gml_dir, max_px=TEX_PX):
    """(GLB bytes, lat, lon of the middle of its outline, triangles) of one building's polygons."""
    allp = np.concatenate([p for _, p in polys])
    lat0, lon0 = float(allp[:, 0].mean()), float(allp[:, 1].mean())
    kx = M_LON * math.cos(math.radians(lat0))

    def local(p):
        return np.stack([(p[:, 1] - lon0) * kx, (p[:, 0] - lat0) * M_LAT, p[:, 2]], 1)
    loc = local(allp)
    cx = (loc[:, 0].min() + loc[:, 0].max()) / 2
    cy = (loc[:, 1].min() + loc[:, 1].max()) / 2
    floor = loc[:, 2].min()
    lat_c, lon_c = lat0 + cy / M_LAT, lon0 + cx / kx
    groups = {}                         # material key (image path or None) -> [positions], [uvs], [indices]
    n_tri = 0
    for pid, pts in polys:
        tri = triangulate(local(pts))
        if not tri:
            continue
        xyz = local(pts) - (cx, cy, floor)
        tex = textures.get(pid)
        uv = None
        key = None
        if tex is not None and len(tex[1]) >= len(pts):
            key = tex[0]
            uv = np.array(tex[1][: len(pts)], np.float64)
        g = groups.setdefault(key, ([], [], [], [0]))
        base = g[3][0]
        g[0].append(np.stack([xyz[:, 0], xyz[:, 2], -xyz[:, 1]], 1))     # glTF: x east, y up, z south
        g[1].append(np.stack([uv[:, 0], 1.0 - uv[:, 1]], 1) if uv is not None else np.zeros((len(pts), 2)))
        g[2].append(np.array(tri, np.uint32).ravel() + base)
        g[3][0] += len(pts)
        n_tri += len(tri)
    images, prims = [], []
    plain = []
    for key, (ps, us, ix, _) in groups.items():
        data = _jpeg(z, f"{gml_dir}/{key}".lstrip("/"), max_px) if key else None
        if data is None:
            plain.append((ps, ix))
            continue
        images.append(data)
        prims.append((np.concatenate(ps), np.concatenate(us), np.concatenate(ix), len(images) - 1))
    if plain:                           # (each group's indices start at 0: offset by the groups before it)
        ps, ix, base = [], [], 0
        for p_list, i_list in plain:
            p = np.concatenate(p_list)
            ps.append(p)
            ix.append(np.concatenate(i_list) + base)
            base += len(p)
        prims.append((np.concatenate(ps), None, np.concatenate(ix), "plain"))
    plain_index = len(images)
    prims = [(p, u, i, plain_index if m == "plain" else m) for p, u, i, m in prims]
    return write_glb(prims, images), lat_c, lon_c, n_tri


# ------------------------------------------------------------------------------------------------ run
def convert(zip_path, lat, lon, radius_m, max_n, out_dir, max_px=TEX_PX, log=print):
    """Write the LOD2 buildings within radius_m of (lat, lon) as GLBs into out_dir; their local_models entries."""
    entries = []
    kx = M_LON * math.cos(math.radians(lat))
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        cands = []
        for code in meshes_near(lat, lon, radius_m):
            gml = f"udx/bldg/{code}_bldg_6697_op.gml"
            if gml not in names:
                continue
            log(f"reading {gml}")
            root = ET.fromstring(z.read(gml))
            textures = read_textures(root)
            for b in root.iter(f"{_BLDG}Building"):
                polys = building_polys(b)
                if not polys:
                    continue
                allp = np.concatenate([p for _, p in polys])
                d = math.hypot((allp[:, 1].mean() - lon) * kx, (allp[:, 0].mean() - lat) * M_LAT)
                if d <= radius_m:
                    cands.append((d, b.get(f"{_GML}id"), polys, textures, os.path.dirname(gml)))
        cands.sort(key=lambda c: c[0])
        os.makedirs(out_dir, exist_ok=True)
        for d, gid, polys, textures, gdir in cands[:max_n]:
            glb, lat_c, lon_c, n_tri = building_glb(polys, textures, z, gdir, max_px)
            name = f"{PREFIX}{gid}.glb".replace(":", "_")
            with open(os.path.join(out_dir, name), "wb") as f:
                f.write(glb)
            entries.append({"file": name, "lat": round(lat_c, 8), "lon": round(lon_c, 8),
                            "title": f"PLATEAU {gid} ({n_tri} triangles)"})
            log(f"  {name}: {n_tri} triangles, {len(glb) // 1024} KB, {d:.0f} m away")
    return entries


def update_catalog(out_dir, entries, add=False):
    """local_models.json in out_dir: the player's own entries kept, ours (PREFIX files) replaced by `entries` (add:
    ours kept too, but those `entries` write again)."""
    path = os.path.join(out_dir, "local_models.json")
    try:
        with open(path, encoding="utf-8") as f:
            cur = json.load(f)
    except (OSError, ValueError):
        cur = []
    new = {e["file"] for e in entries}
    keep = [e for e in cur if (add or not str(e.get("file", "")).startswith(PREFIX)) and e.get("file") not in new]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(keep + entries, f, ensure_ascii=False, indent=1)
    return len(keep)


def clean(out_dir):
    n = 0
    for fn in os.listdir(out_dir) if os.path.isdir(out_dir) else ():
        if fn.startswith(PREFIX) and fn.endswith(".glb"):
            os.remove(os.path.join(out_dir, fn))
            n += 1
    update_catalog(out_dir, [])
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="PLATEAU LOD2 buildings as BeamNG.Earth local models (.glb)")
    ap.add_argument("zip", nargs="?", help="a PLATEAU CityGML zip")
    ap.add_argument("--near", nargs=2, type=float, metavar=("LAT", "LON"))
    ap.add_argument("--radius", type=float, default=150.0, help="m around --near (default 150)")
    ap.add_argument("--max", type=int, default=30, help="buildings at most, nearest first (default 30)")
    ap.add_argument("--tex", type=int, default=TEX_PX, help=f"texture size at most, px (default {TEX_PX})")
    ap.add_argument("--out", default=None, help="the local models folder (default: the game's threedmr_cache)")
    ap.add_argument("--add", action="store_true", help="keep the PLATEAU models already installed (another place's)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--clean", action="store_true", help="remove this tool's models (plateau_*) and their entries")
    a = ap.parse_args(argv)
    out = a.out or user_cache_dir()
    if a.list:
        try:
            with open(os.path.join(out, "local_models.json"), encoding="utf-8") as f:
                cur = json.load(f)
        except (OSError, ValueError):
            cur = []
        ours = [e for e in cur if str(e.get("file", "")).startswith(PREFIX)]
        print(f"{out}: {len(ours)} PLATEAU models, {len(cur) - len(ours)} other")
        for e in ours:
            print(" ", e.get("file"), e.get("lat"), e.get("lon"))
        return 0
    if a.clean:
        print(f"removed {clean(out)} models from {out}")
        return 0
    if not a.zip or not a.near:
        ap.error("a zip and --near LAT LON are needed")
    entries = convert(a.zip, a.near[0], a.near[1], a.radius, a.max, out, a.tex)
    kept = update_catalog(out, entries, a.add)
    print(f"{len(entries)} models in {out} (local_models.json: {kept} others kept); restart the server, drive there")
    return 0


if __name__ == "__main__":
    sys.exit(main())
