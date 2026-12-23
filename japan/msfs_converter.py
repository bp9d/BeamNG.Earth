#!/usr/bin/env python3
"""Buildings of a Microsoft Flight Simulator scenery package as BeamNG.Earth's local models.

    # one package (a placed photo mesh) into the game's local models folder
    .venv/Scripts/python.exe japan/msfs_converter.py "D:/Microsoft Flight Simulator/Packages/Community/my-scenery"

    # look only: what would be made (--out: another folder; --list / --clean: what is installed / take it away)
    .venv/Scripts/python.exe japan/msfs_converter.py <package> --dry-run

Run once, before driving: nothing of the simulator is read while the game runs. The package is only ever read, never
written to. What comes out is somebody else's scenery: for this computer only, never for the repository or a release.

A package like this is one photo mesh with everything baked in: ground, roads, parked cars, trees and buildings. Only
the buildings are wanted (the roads and the ground are ours), so the mesh is laid on the map's building outlines
(PLATEAU's, japan/plateau_data) and only what stands on an outline is kept, one .glb per building or group of
touching ones. Each gets an entry in local_models.json (local_models/README.md):

    base    the height in the model that stands on the ground (a photo mesh has no floor to find it by)
    clear   the outlines [[lat, lon], ...] it replaces: the procedural buildings on them are not drawn

An outline the mesh covers only in part (the package's edge) is left to the procedural buildings.

Read: the placements (scenery/*.bgl, section 0x25, record 0x0B: position, heading, scale), the models (glTF binaries
in a modelLib.BGL, their triangles in ASOBO_primitive) and their DDS textures. Not read: encrypted packages
(.fsarchive) and packages of more than one placed model.
"""
import argparse
import glob
import gzip
import io
import json
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import plateau_glb  # noqa: E402

PREFIX = "msfs_"
M_LAT, M_LON = plateau_glb.M_LAT, plateau_glb.M_LON
PX = 2.0                # raster cells per metre
MARGIN_M = 1.5          # kept this far outside an outline (eaves, the mesh's own rounding) ...
MARGIN_UP_M = 1.0       # ... but there only what reaches this far over the ground (no pavement, no kerb)
COVER_MIN = 0.97        # share of an outline the mesh has to cover
AREA_MIN_M2 = 60.0      # smaller outlines are left alone
RISE_MIN_M = 2.5        # the mesh's middle height on the outline, over the ground: a building stands there
FIT_M = 6.0             # the mesh may be moved this far to fit the outlines
FOOT_M = 0.4            # vertices this near the ground ...
SINK_M = 1.5            # ... go this far into it: no gap under the walls where our ground falls away
ATLAS_PX = 4096


# ----------------------------------------------------------------------------------------- reading a package
def placements(data):
    """[(lat, lon, heading deg, scale)] of a scenery .bgl's bytes."""
    out = []
    if len(data) < 0x38:
        return out
    for k in range(struct.unpack_from("<I", data, 0x14)[0]):
        kind, _size, count, first, _total = struct.unpack_from("<5I", data, 0x38 + 20 * k)
        if kind != 0x25:
            continue
        for s in range(count):
            _id, _n, off, size = struct.unpack_from("<4I", data, first + 16 * s)
            end = off + size
            while off + 4 <= end:
                rec, n = struct.unpack_from("<HH", data, off)
                if n < 4:
                    break
                if rec == 0x0B and n >= 64:
                    lon, lat = struct.unpack_from("<II", data, off + 4)
                    heading = struct.unpack_from("<H", data, off + 22)[0]
                    out.append((90.0 - lat * (180.0 / (2 * 0x10000000)), lon * (360.0 / (3 * 0x10000000)) - 180.0,
                                heading * 360.0 / 65536.0, struct.unpack_from("<f", data, off + n - 4)[0]))
                off += n
    return out


def models(data):
    """[(gltf, binary chunk)] of a modelLib.BGL's bytes."""
    out, at = [], 0
    while True:
        at = data.find(b"glTF\x02\0\0\0", at)
        if at < 0:
            return out
        n = struct.unpack_from("<I", data, at + 12)[0]
        # (padding after the JSON is not always blanks)
        js = json.JSONDecoder(strict=False).raw_decode(data[at + 20:at + 20 + n].decode("utf-8", "replace"))[0]
        q = at + 20 + n
        size = struct.unpack_from("<I", data, q)[0]
        out.append((js, data[q + 8:q + 8 + size]))
        at = q + 8 + size


def _read(gltf, blob, k):
    a = gltf["accessors"][k]
    v = gltf["bufferViews"][a["bufferView"]]
    # (the simulator writes texture coordinates as half floats and calls them SHORT)
    t = {5120: "i1", 5121: "u1", 5122: "<f2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    step = v.get("byteStride") or np.dtype(t).itemsize * n
    at = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.ndarray((a["count"], n), t, blob, at, (step, np.dtype(t).itemsize))


def _matrix(node):
    x, y, z, w = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * np.array(node.get("scale", (1.0, 1.0, 1.0)))
    m[:3, 3] = node.get("translation", (0.0, 0.0, 0.0))
    return m


def mesh(gltf, blob):
    """(positions (n, 3), uv (n, 2), triangles (m, 3), material of each (m,)) of a simulator model, its nodes applied."""
    P, U, T, M = [], [], [], []
    base = 0

    def walk(k, parent):
        nonlocal base
        node = gltf["nodes"][k]
        mat = parent @ _matrix(node)
        done = {}               # (its primitives share the vertices)
        for p in gltf["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            key = (p["attributes"]["POSITION"], p["attributes"]["TEXCOORD_0"])
            if key not in done:
                v = _read(gltf, blob, key[0]).astype(np.float64)
                P.append(v @ mat[:3, :3].T + mat[:3, 3])
                U.append(_read(gltf, blob, key[1]).astype(np.float64))
                done[key] = base
                base += len(v)
            idx = _read(gltf, blob, p["indices"])[:, 0]
            a = p.get("extras", {}).get("ASOBO_primitive", {})
            s = a.get("StartIndex", 0)
            n = 3 * a.get("PrimitiveCount", (len(idx) - s) // 3)
            T.append(idx[s:s + n].astype(np.int64).reshape(-1, 3) + a.get("BaseVertexIndex", 0) + done[key])
            M.append(np.full(n // 3, p.get("material", 0)))
        for c in node.get("children", ()):
            walk(c, mat)
    for k in gltf["scenes"][gltf.get("scene", 0)]["nodes"]:
        walk(k, np.eye(4))
    return np.concatenate(P), np.concatenate(U), np.concatenate(T), np.concatenate(M)


def to_enu(p, heading, scale):
    """Model coordinates (y up, z ahead, x to the left) as metres east, north, up of the placement."""
    h = math.radians(heading)
    a, left = p[:, 2] * scale, p[:, 0] * scale
    return np.stack([a * math.sin(h) - left * math.cos(h), a * math.cos(h) + left * math.sin(h), p[:, 1] * scale], 1)


def tidy(xyz, tris):
    """The numbers of the triangles to use, and whether they face down: a photo mesh may hold every face twice (the
    first is used), none without area; seen from above it has to face up."""
    q = np.round(xyz * 1000).astype(np.int64)
    _, same = np.unique(q, axis=0, return_inverse=True)
    t = np.sort(same.reshape(-1)[tris], 1)
    _, first = np.unique(t, axis=0, return_index=True)
    first = np.sort(first)
    t = t[first]
    first = first[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2])]
    a, b, c = (xyz[tris[first, k], :2] for k in range(3))
    up = float(((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]).sum())
    return first, up < 0


def texture_name(gltf, material):
    t = gltf["materials"][material].get("pbrMetallicRoughness", {}).get("baseColorTexture")
    if t is None:
        return None
    t = gltf["textures"][t["index"]]
    src = t.get("extensions", {}).get("MSFT_texture_dds", {}).get("source", t.get("source"))
    return gltf["images"][src]["uri"]


def read_package(folder):
    """{lat, lon, xyz (metres east, north, up of it), uv, tris, mats, textures: {material: file}}"""
    place, models_, tex_dirs = [], [], []
    for path in glob.glob(os.path.join(glob.escape(folder), "**", "*"), recursive=True):
        if path.lower().endswith(".bgl"):
            with open(path, "rb") as f:
                data = f.read()
            found = models(data)
            if found:
                models_ += found
            else:
                place += placements(data)
        elif os.path.basename(path).lower() == "texture" and os.path.isdir(path):
            tex_dirs.append(path)
    if len(place) != 1 or len(models_) != 1:
        raise SystemExit(f"{folder}: {len(place)} placements of {len(models_)} models: only packages of one placed "
                         "model are read so far")
    lat, lon, heading, scale = place[0]
    p, uv, tris, mats = mesh(*models_[0])
    files = {f.lower(): os.path.join(d, f) for d in tex_dirs for f in os.listdir(d)}
    xyz = to_enu(p, heading, scale)
    use, down = tidy(xyz, tris)
    tris, mats = tris[use][:, ::-1] if down else tris[use], mats[use]
    names = {int(m): texture_name(models_[0][0], int(m)) for m in np.unique(mats)}
    return {"lat": lat, "lon": lon, "heading": heading, "scale": scale, "xyz": xyz, "uv": uv,
            "tris": tris, "mats": mats, "textures": {m: files.get(n.lower()) if n else None for m, n in names.items()}}


# ----------------------------------------------------------------------------------------- the map's outlines
def outlines(data_dir, lat, lon, reach_m):
    """The outer rings (metres east, north of lat, lon) of PLATEAU's buildings near it."""
    kx = M_LON * math.cos(math.radians(lat))
    n = 2 ** 14

    def cell(la, lo):
        r = math.radians(la)
        return int((lo + 180.0) / 360.0 * n), int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n)
    x0, y1 = cell(lat - reach_m / M_LAT, lon - reach_m / kx)
    x1, y0 = cell(lat + reach_m / M_LAT, lon + reach_m / kx)
    out, seen = [], set()
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            path = os.path.join(data_dir, "14", str(x), f"{y}.json.gz")
            if not os.path.exists(path):
                continue
            with gzip.open(path, "rt", encoding="utf-8") as f:
                feats = json.load(f)["features"]
            for ft in feats:
                g, fid = ft["geometry"], ft["properties"].get("id")
                if fid in seen:
                    continue
                seen.add(fid)
                for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
                    r = np.array(poly[0], float)[:, :2]
                    r = np.stack([(r[:, 0] - lon) * kx, (r[:, 1] - lat) * M_LAT], 1)
                    if np.abs(r).max() < reach_m:
                        out.append(r[:-1] if np.allclose(r[0], r[-1]) else r)
    return out


def area(r):
    return abs(float(np.dot(r[:, 0], np.roll(r[:, 1], -1)) - np.dot(r[:, 1], np.roll(r[:, 0], -1)))) / 2


# ----------------------------------------------------------------------------------------- choosing
class Raster:
    """Cells of 1 / PX m over a box."""

    def __init__(self, lo, hi):
        self.lo = np.floor(np.asarray(lo, float))
        self.w, self.h = (int(v) for v in np.ceil((np.asarray(hi, float) - self.lo) * PX) + 1)

    def cells(self, xy):
        c = np.floor((np.asarray(xy) - self.lo) * PX).astype(np.int64)
        return np.clip(c[:, 1], 0, self.h - 1), np.clip(c[:, 0], 0, self.w - 1)

    def rings(self, rings):
        im = Image.new("L", (self.w, self.h))
        d = ImageDraw.Draw(im)
        for r in rings:
            d.polygon([tuple(v) for v in (r - self.lo) * PX], fill=255)
        return np.asarray(im) > 0


def grow(mask, m, shrink=False):
    im = Image.fromarray(mask.astype(np.uint8) * 255)
    f = ImageFilter.MinFilter(3) if shrink else ImageFilter.MaxFilter(3)
    for _ in range(int(round(m * PX))):
        im = im.filter(f)
    return np.asarray(im) > 0


def heights(ras, xyz, tris):
    """The mesh's top surface (h, w) on the raster, nan where it has none."""
    top = np.full(ras.h * ras.w, -np.inf)
    t = xyz[tris]
    for w in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1 / 3, 1 / 3, 1 / 3), (.5, .5, 0), (0, .5, .5), (.5, 0, .5),
              (.6, .2, .2), (.2, .6, .2), (.2, .2, .6)):
        p = np.tensordot(t, np.array(w), axes=(1, 0))
        i, j = ras.cells(p[:, :2])
        np.maximum.at(top, i * ras.w + j, p[:, 2])
    return np.where(np.isfinite(top), top, np.nan).reshape(ras.h, ras.w)


def fit(ras, top, rings, ground):
    """(east, north) metres that lay the mesh's tall parts on the outlines best, FIT_M at most each way."""
    foot = ras.rings(rings)
    near = grow(foot, 8.0) & np.isfinite(top)
    i, j = np.nonzero(near)
    tall = (top[i, j] > ground + 3.0).astype(float)
    tall -= tall.mean()
    k, best = int(FIT_M * PX), (-1.0, 0, 0)
    for di in range(-k, k + 1):
        for dj in range(-k, k + 1):
            f = foot[np.clip(i + di, 0, ras.h - 1), np.clip(j + dj, 0, ras.w - 1)].astype(float)
            s = f.std()
            if s > 0:
                c = float((f * tall).mean() / s)
                # (nearer wins a tie: the package's own position is good)
                c -= 1e-4 * math.hypot(di, dj)
                best = max(best, (c, di, dj))
    return best[2] / PX, best[1] / PX


def groups(rings):
    """Rings that touch (MARGIN_M apart at most), as lists of their numbers."""
    parent = list(range(len(rings)))

    def root(k):
        while parent[k] != k:
            k = parent[k]
        return k
    ras = Raster(np.min([r.min(0) for r in rings], 0) - 4, np.max([r.max(0) for r in rings], 0) + 4) if rings else None
    masks = [grow(ras.rings([r]), MARGIN_M / 2) for r in rings]
    for a in range(len(rings)):
        for b in range(a):
            if root(a) != root(b) and (masks[a] & masks[b]).any():
                parent[root(a)] = root(b)
    out = {}
    for k in range(len(rings)):
        out.setdefault(root(k), []).append(k)
    return list(out.values())


def choose(xyz, tris, rings):
    """([(numbers of the rings it replaces, ground height, triangle numbers)], (east, north) the mesh was moved)"""
    ras = Raster(xyz[:, :2].min(0) - 12, xyz[:, :2].max(0) + 12)
    lo, hi = ras.lo, ras.lo + np.array([ras.w, ras.h]) / PX
    near = [k for k, r in enumerate(rings) if (r.max(0) > lo).all() and (r.min(0) < hi).all()]
    top = heights(ras, xyz, tris)
    move = fit(ras, top, [rings[k] for k in near], float(np.nanpercentile(top, 25))) if near else (0.0, 0.0)
    xyz = xyz + [move[0], move[1], 0.0]
    top = heights(ras, xyz, tris)
    solid = grow(grow(np.isfinite(top), 1.0), 1.0, shrink=True)     # (the mesh's own gaps between samples)
    every = grow(ras.rings([rings[k] for k in near]), 1.0)
    good = []
    for k in near:
        if area(rings[k]) < AREA_MIN_M2 or (rings[k].min(0) < lo).any() or (rings[k].max(0) > hi).any():
            continue
        m = ras.rings([rings[k]])
        if solid[m].mean() >= COVER_MIN:
            good.append(k)
    cen = xyz[tris].mean(1)
    ci, cj = ras.cells(cen[:, :2])
    high = xyz[tris][:, :, 2].max(1)
    out = []
    for g in groups([rings[k] for k in good]):
        ids = [good[k] for k in g]
        m = ras.rings([rings[k] for k in ids])
        ring = grow(m, 9.0) & ~every & np.isfinite(top)
        if ring.sum() < 40:
            continue
        ground = float(np.percentile(top[ring], 20))
        if not np.nanmedian(top[m]) > ground + RISE_MIN_M:
            continue
        inside, wide = m[ci, cj], grow(m, MARGIN_M)[ci, cj]
        keep = (inside & (high > ground - 1.0)) | (wide & ~inside & (high > ground + MARGIN_UP_M))
        if keep.sum() > 50:
            # (the small ones on it too: a lift shaft, a shed against its wall)
            wide = grow(m, MARGIN_M)
            for k in near:
                if k not in ids and area(rings[k]) < AREA_MIN_M2:
                    small = ras.rings([rings[k]])
                    if small.any() and wide[small].mean() >= 0.5:
                        ids.append(k)
            out.append((ids, ground, np.nonzero(keep)[0]))
    return out, move


# ----------------------------------------------------------------------------------------- writing
def atlases(images, size=ATLAS_PX, pad=4):
    """(sheets, {key: (sheet, x, y, w, h)}): the images on shelves, their edges repeated round them (mipmaps)."""
    order = sorted(images, key=lambda k: (-images[k].shape[0], -images[k].shape[1], k))
    spots, sheets, x, y, row = {}, [[0, 0]], 0, 0, 0
    for k in order:
        h, w = images[k].shape[0] + 2 * pad, images[k].shape[1] + 2 * pad
        if x + w > size:
            x, y, row = 0, y + row, 0
        if y + h > size:
            sheets.append([0, 0])
            x = y = row = 0
        spots[k] = (len(sheets) - 1, x + pad, y + pad, w - 2 * pad, h - 2 * pad)
        sheets[-1] = [max(sheets[-1][0], x + w), max(sheets[-1][1], y + h)]
        x, row = x + w, max(row, h)
    out = [np.zeros((*(2 ** max(6, math.ceil(math.log2(v))) for v in (h, w)), 3), np.uint8) for w, h in sheets]
    for k, (s, x, y, w, h) in spots.items():
        out[s][y - pad:y + h + pad, x - pad:x + w + pad] = np.pad(images[k], ((pad, pad), (pad, pad), (0, 0)), "edge")
    return out, spots


def building(pack, xyz, ground, sel, tex_scale=1.0, quality=92):
    """(glb bytes, (east, north) of its middle, sheets' sizes) of the triangles sel."""
    tris, mats = pack["tris"][sel], pack["mats"][sel]
    images = {}
    for m in np.unique(mats):
        path = pack["textures"].get(int(m))
        if path is None:
            images[int(m)] = np.full((8, 8, 3), 200, np.uint8)
            continue
        with Image.open(path) as im:
            im = im.convert("RGB")
            if tex_scale != 1.0:
                im = im.resize([max(4, int(v * tex_scale)) for v in im.size], Image.LANCZOS)
            images[int(m)] = np.asarray(im)
    sheets, spots = atlases(images)
    prims, xy = [], xyz[np.unique(tris)][:, :2]
    mid = (xy.min(0) + xy.max(0)) / 2
    for s, sheet in enumerate(sheets):
        ps, us, ix, base = [], [], [], 0
        for m, (sm, x, y, w, h) in spots.items():
            if sm != s:
                continue
            v, idx = np.unique(tris[mats == m], return_inverse=True)
            # (one vertex where place and texture are the same, whatever its normal: the server splits a model past
            # 65,536 vertices, and every part gets its own copy of the sheet)
            _, one, idx2 = np.unique(np.round(np.c_[xyz[v] * 1000, pack["uv"][v] * 4096]).astype(np.int64), axis=0,
                                     return_index=True, return_inverse=True)
            v, idx = v[one], idx2.reshape(-1)[idx.reshape(-1)]
            p = xyz[v] - [mid[0], mid[1], 0.0]
            p[p[:, 2] < ground + FOOT_M, 2] -= SINK_M
            uv = np.clip(pack["uv"][v], 0.0, 1.0)
            ps.append(np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1))
            us.append(np.stack([(x + uv[:, 0] * w) / sheet.shape[1], (y + uv[:, 1] * h) / sheet.shape[0]], 1))
            ix.append(idx.reshape(-1) + base)
            base += len(v)
        prims.append((np.concatenate(ps), np.concatenate(us), np.concatenate(ix), s))
    jpegs = []
    for sheet in sheets:
        b = io.BytesIO()
        Image.fromarray(sheet).save(b, "JPEG", quality=quality)
        jpegs.append(b.getvalue())
    return plateau_glb.write_glb(prims, jpegs), mid, [s.shape[:2] for s in sheets]


def convert(folder, data_dir, out_dir, tex_scale=1.0, dry=False, log=print):
    """The package's buildings as .glb files in out_dir; their local_models entries."""
    pack = read_package(folder)
    lat, lon = pack["lat"], pack["lon"]
    kx = M_LON * math.cos(math.radians(lat))
    name = re.sub(r"[^a-z0-9]+", "_", os.path.basename(os.path.normpath(folder)).lower()).strip("_")
    log(f"{name}: at {lat:.6f}, {lon:.6f}, heading {pack['heading']:.1f}, {len(pack['tris'])} triangles")
    rings = outlines(data_dir, lat, lon, float(np.abs(pack["xyz"][:, :2]).max()) + 100.0)
    if not rings:
        raise SystemExit(f"no PLATEAU buildings here in {data_dir} (japan/install_city.py installs a city's)")
    picked, move = choose(pack["xyz"], pack["tris"], rings)
    xyz = pack["xyz"] + [move[0], move[1], 0.0]
    log(f"moved {move[0]:+.1f} m east, {move[1]:+.1f} m north onto the map; {len(picked)} buildings")
    entries = []
    if not dry:
        os.makedirs(out_dir, exist_ok=True)
    for k, (ids, ground, sel) in enumerate(picked):
        glb, mid, sizes = building(pack, xyz, ground, sel, tex_scale)
        fn = f"{PREFIX}{name}_{k:03d}.glb"
        if not dry:
            with open(os.path.join(out_dir, fn), "wb") as f:
                f.write(glb)
        entries.append({"file": fn, "lat": round(lat + mid[1] / M_LAT, 8), "lon": round(lon + mid[0] / kx, 8),
                        "base": round(ground, 2), "title": f"MSFS {name} {k}",
                        "clear": [[[round(lat + y / M_LAT, 7), round(lon + x / kx, 7)] for x, y in rings[i]]
                                  for i in ids]})
        log(f"  {fn}: {len(sel)} triangles, {len(glb) // 1024} KB, textures "
            + ", ".join(f"{w}x{h}" for h, w in sizes) + f", {len(ids)} outlines")
    return entries


def _catalog(out_dir):
    try:
        with open(os.path.join(out_dir, "local_models.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def update_catalog(out_dir, entries, prefix):
    """local_models.json: the entries of files named prefix* replaced by these, every other kept."""
    keep = [e for e in _catalog(out_dir) if not str(e.get("file", "")).startswith(prefix)]
    path = os.path.join(out_dir, "local_models.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(keep + entries, f, indent=1)
    os.replace(path + ".tmp", path)
    return len(keep)


def clean(out_dir, prefix=PREFIX, but=()):
    n = 0
    for fn in os.listdir(out_dir) if os.path.isdir(out_dir) else ():
        if fn.startswith(prefix) and fn.endswith(".glb") and fn not in but:
            os.remove(os.path.join(out_dir, fn))
            n += 1
        elif fn.startswith("threedmr_local_" + prefix) and fn.endswith(".png") and not but:
            os.remove(os.path.join(out_dir, fn))        # (the server's copy of its textures)
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="a flight simulator scenery's buildings as BeamNG.Earth local models")
    ap.add_argument("package", nargs="?", help="the package's folder (read only)")
    ap.add_argument("--data", default=os.environ.get("BNE_PLATEAU_DATA") or os.path.join(HERE, "plateau_data"),
                    help="the PLATEAU buildings (default japan/plateau_data)")
    ap.add_argument("--tex", type=float, default=1.0, help="texture size, 0.5: half (default 1)")
    ap.add_argument("--out", default=None, help="the local models folder (default: the game's threedmr_cache)")
    ap.add_argument("--dry-run", action="store_true", help="say what would be made, write nothing")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--clean", action="store_true", help=f"remove this tool's models ({PREFIX}*) and their entries")
    a = ap.parse_args(argv)
    out = a.out or plateau_glb.user_cache_dir()
    if a.list:
        for e in _catalog(out):
            if str(e.get("file", "")).startswith(PREFIX):
                print(e["file"], e["lat"], e["lon"])
        return 0
    if a.clean:
        if _catalog(out):
            update_catalog(out, [], PREFIX)
        print(f"removed {clean(out)} models from {out}")
        return 0
    if not a.package:
        ap.error("a package folder is needed")
    entries = convert(a.package, a.data, out, a.tex, a.dry_run)
    if not a.dry_run and entries:
        own = entries[0]["file"].rsplit("_", 1)[0] + "_"
        kept = update_catalog(out, entries, own)
        clean(out, own, {e["file"] for e in entries})
        print(f"{len(entries)} models in {out} (local_models.json: {kept} others kept); restart the server, drive there")
    return 0


if __name__ == "__main__":
    sys.exit(main())
