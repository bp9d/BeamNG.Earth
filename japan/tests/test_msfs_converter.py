"""japan/msfs_converter.py on a package made here (one placed photo mesh: ground, a building, a parked car), and the
server's side of its entries: "base" and "clear" (threedmr.local_base / local_clear, buildings._drop_cleared)."""
import json
import math
import os
import struct
import sys
import tempfile
import types
import unittest

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(ROOT, "japan"), os.path.join(ROOT, "server")):
    if p not in sys.path:
        sys.path.insert(0, p)
import msfs_converter as mc  # noqa: E402

LAT, LON = 33.8, 130.5
KX = mc.M_LON * math.cos(math.radians(LAT))


def placement(lat, lon, heading, scale):
    rec = struct.pack("<HHIIiI", 0x0B, 64, int((lon + 180) / 360 * 3 * 0x10000000),
                      int((90 - lat) / 180 * 2 * 0x10000000), 0, 1)
    rec += struct.pack("<HH", 0, int(heading * 65536 / 360)) + bytes(36) + struct.pack("<f", scale)
    assert len(rec) == 64
    head = bytearray(0x38)
    struct.pack_into("<I", head, 0x14, 1)
    return bytes(head) + struct.pack("<5I", 0x25, 1, 1, 0x4C, 16) + struct.pack("<4I", 1, 1, 0x5C, 64) + rec


def patch(x0, x1, y0, y1, z, step=1.0):
    """A level sheet of triangles in metres east, north, up."""
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    x, y = np.meshgrid(np.linspace(x0, x1, nx), np.linspace(y0, y1, ny))
    v = np.stack([x.ravel(), y.ravel(), np.full(x.size, float(z))], 1)
    a = (np.arange(nx - 1) + nx * np.arange(ny - 1)[:, None]).ravel()
    return v, np.concatenate([np.stack([a, a + 1, a + nx + 1], 1), np.stack([a, a + nx + 1, a + nx], 1)])


def model(parts, heading, scale):
    """A modelLib.BGL holding parts [(vertices enu, triangles)], one primitive and material each."""
    h = math.radians(heading)
    vb, ib, prims, base, start = b"", b"", [], 0, 0
    for k, (v, t) in enumerate(parts):
        ahead = v[:, 0] * math.sin(h) + v[:, 1] * math.cos(h)
        left = -v[:, 0] * math.cos(h) + v[:, 1] * math.sin(h)
        p = np.stack([left, v[:, 2], ahead], 1) / scale
        rec = np.zeros(len(v), [("p", "<f4", 3), ("uv", "<f2", 2)])
        rec["p"], rec["uv"] = p, 0.5
        vb += rec.tobytes()
        ib += t.astype("<u2").tobytes()
        prims.append({"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": k,
                      "extras": {"ASOBO_primitive": {"BaseVertexIndex": base, "StartIndex": start,
                                                     "PrimitiveCount": len(t)}}})
        base, start = base + len(v), start + t.size
    js = json.dumps({
        "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": prims}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": base, "type": "VEC3"},
                      {"bufferView": 0, "byteOffset": 12, "componentType": 5122, "count": base, "type": "VEC2"},
                      {"bufferView": 1, "componentType": 5123, "count": start, "type": "SCALAR"}],
        "bufferViews": [{"buffer": 0, "byteLength": len(vb), "byteStride": 16},
                        {"buffer": 0, "byteOffset": len(vb), "byteLength": len(ib)}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": k}}} for k in range(len(parts))],
        "textures": [{"extensions": {"MSFT_texture_dds": {"source": k}}} for k in range(len(parts))],
        "images": [{"uri": f"T{k}.PNG.DDS"} for k in range(len(parts))]}).encode() + b"\0junk"
    blob = vb + ib
    glb = b"glTF" + struct.pack("<II", 2, 0) + struct.pack("<I4s", len(js), b"JSON") + js
    return b"RIFF" + glb + struct.pack("<I4s", len(blob), b"BIN\0") + blob


GROUND = 3.0
HOUSE = (10.0, 40.0, 20.0, 35.0)        # x0, x1, y0, y1


def write_package(folder, heading=271.5, scale=40.0):
    lib = os.path.join(folder, "scenery", "co")
    os.makedirs(os.path.join(lib, "TEXTURE"))
    x0, x1, y0, y1 = HOUSE
    wall = patch(x0, x1, y0, y1, 0.0)
    v, t = wall[0].copy(), wall[1]
    side = np.stack([v[:, 0], np.full(len(v), y0), GROUND + (v[:, 1] - y0) / (y1 - y0) * 8.0], 1)
    parts = [patch(-30, 80, -30, 80, GROUND), patch(x0, x1, y0, y1, GROUND + 8.0), (side, t),
             patch(50, 54, 25, 27, GROUND + 1.5, 0.5)]
    parts = [(v, np.concatenate([t, t])) for v, t in parts]         # (every face twice, as the photo meshes have them)
    with open(os.path.join(folder, "scenery", "place.bgl"), "wb") as f:
        f.write(placement(LAT, LON, heading, scale))
    with open(os.path.join(lib, "modelLib.BGL"), "wb") as f:
        f.write(model(parts, heading, scale))
    for k in range(4):
        Image.new("RGBA", (32, 32), (60 * k, 90, 90, 255)).save(os.path.join(lib, "TEXTURE", f"T{k}.PNG.DDS"))


def ring(x0, x1, y0, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)


def write_outlines(folder, rings):
    n = 2 ** 14
    r = math.radians(LAT)
    x, y = int((LON + 180) / 360 * n), int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n)
    import gzip
    os.makedirs(os.path.join(folder, "14", str(x)))
    feats = [{"properties": {"id": str(k)}, "geometry": {"type": "Polygon", "coordinates": [
        [[LON + a / KX, LAT + b / mc.M_LAT] for a, b in np.vstack([q, q[:1]])]]}} for k, q in enumerate(rings)]
    with gzip.open(os.path.join(folder, "14", str(x), f"{y}.json.gz"), "wt") as f:
        json.dump({"features": feats}, f)


class Converter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pack, self.data, self.out = (os.path.join(self.tmp.name, d) for d in ("pack", "data", "out"))
        write_package(self.pack)
        # the building, one off the mesh's edge, one where the mesh is bare ground
        write_outlines(self.data, [ring(*HOUSE), ring(70, 95, 0, 20), ring(-20, -5, -20, -5),
                                    ring(20, 24, 24, 28)])

    def files(self):
        return {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns
                for d, _, fs in os.walk(self.pack) for f in fs}

    def run_it(self):
        return mc.convert(self.pack, self.data, self.out, log=lambda *_: None)

    def test_the_building_only_where_it_stands(self):
        before = self.files()
        es = self.run_it()
        self.assertEqual(self.files(), before, "the package is only read")
        self.assertEqual(len(es), 1, "not the outline at the edge, not the bare ground")
        self.assertEqual(len(es[0]["clear"]), 2, "the small outline on its roof goes too")
        import threedmr
        with open(os.path.join(self.out, es[0]["file"]), "rb") as f:
            pos, _uv, tris, _n, tex, _m = threedmr.gltf_mesh(f.read())
        self.assertEqual(len(tex), 1, "one sheet of textures")
        self.assertEqual(len(np.unique(np.sort(tris, 1), axis=0)), len(tris), "no face twice")
        a, b, c = (pos[tris[:, k]] for k in range(3))
        self.assertGreater(np.cross(b - a, c - a)[:, 2].sum(), 0, "the roof faces up")
        p = pos[np.unique(tris)] + [(es[0]["lon"] - LON) * KX, (es[0]["lat"] - LAT) * mc.M_LAT, 0]
        x0, x1, y0, y1 = HOUSE
        np.testing.assert_allclose(p[:, :2].min(0), [x0, y0], atol=1.0)
        np.testing.assert_allclose(p[:, :2].max(0), [x1, y1], atol=1.0)
        self.assertAlmostEqual(es[0]["base"], GROUND, delta=0.05)
        self.assertAlmostEqual(p[:, 2].max() - es[0]["base"], 8.0, delta=0.1)
        self.assertAlmostEqual(p[:, 2].min() - es[0]["base"], -mc.SINK_M, delta=0.5)

    def test_any_heading(self):
        for heading in (0.0, 90.0, 200.0):
            with self.subTest(heading), tempfile.TemporaryDirectory() as d:
                write_package(os.path.join(d, "p"), heading, 1.0)
                got = mc.read_package(os.path.join(d, "p"))
                self.assertAlmostEqual(got["heading"], heading, delta=0.01)
                roof = got["xyz"][got["tris"][got["mats"] == 1]].reshape(-1, 3)
                np.testing.assert_allclose(roof.min(0), [HOUSE[0], HOUSE[2], GROUND + 8], atol=0.05)
                np.testing.assert_allclose(roof.max(0), [HOUSE[1], HOUSE[3], GROUND + 8], atol=0.05)

    def test_catalog_keeps_the_players_own(self):
        os.makedirs(self.out)
        with open(os.path.join(self.out, "local_models.json"), "w") as f:
            json.dump([{"file": "mine.glb", "lat": 1, "lon": 2}, {"file": "msfs_pack_009.glb", "lat": 1, "lon": 2},
                       {"file": "msfs_other_000.glb", "lat": 1, "lon": 2}], f)
        open(os.path.join(self.out, "msfs_pack_009.glb"), "w").close()
        self.assertEqual(mc.main([self.pack, "--data", self.data, "--out", self.out]), 0)
        self.assertEqual([e["file"] for e in mc._catalog(self.out)],
                         ["mine.glb", "msfs_other_000.glb", "msfs_pack_000.glb"])
        self.assertFalse(os.path.exists(os.path.join(self.out, "msfs_pack_009.glb")))
        png = [os.path.join(self.out, f"threedmr_local_{n}_000.png") for n in ("msfs_pack", "mine")]
        for f in png:
            open(f, "w").close()
        mc.main(["--clean", "--out", self.out])
        self.assertEqual([os.path.exists(f) for f in png], [False, True])
        self.assertEqual([e["file"] for e in mc._catalog(self.out)], ["mine.glb"])


class Server(unittest.TestCase):
    def test_clear_takes_exactly_those_outlines(self):
        import buildings
        frame = types.SimpleNamespace(geodetic_to_enu=lambda la, lo, z: (
            (np.asarray(lo) - LON) * KX, (np.asarray(la) - LAT) * mc.M_LAT, z))
        L = np.array([[0, 0], [40, 0], [40, 5], [5, 5], [5, 40], [0, 40]], float)    # (its middle is outside it)
        items = [(types.SimpleNamespace(ring=r, cls=c),) for r, c in
                 ((L, ""), (ring(10, 20, 10, 20), ""), (ring(41, 50, 0, 9), ""), (ring(0, 4, 0, 4), "toll_booth"))]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "threedmr_cache"))
            cat = os.path.join(d, "threedmr_cache", "local_models.json")
            clear = [[[LAT + y / mc.M_LAT, LON + x / KX] for x, y in L + [100.0, 200.0]]]
            with open(cat, "w") as f:
                json.dump([{"file": "a.glb", "lat": LAT, "lon": LON, "clear": clear}], f)
            same = buildings._drop_cleared(frame, items, d, 100.0, 200.0)
            self.assertEqual(len(same), 4, "no model file: nothing is taken away")
            open(os.path.join(d, "threedmr_cache", "a.glb"), "w").close()
            left = buildings._drop_cleared(frame, items, d, 100.0, 200.0)
        self.assertEqual([i[0].ring is L for i in left], [False] * 3)
        self.assertEqual(buildings._drop_cleared(frame, items, None, 0, 0), items)

    def test_base_stands_on_the_ground(self):
        import cdae
        import threedmr
        pos = np.array([[0, 0, 1.0], [5, 0, 1.0], [0, 5, 1.0], [0, 0, 9.0]])
        tris = np.array([[0, 1, 2], [0, 1, 3]])
        with tempfile.TemporaryDirectory() as d:
            for base, low in ((2.5, 98.5), (None, 99.8)):
                r = threedmr.write_model(d, "t", pos, tris, np.zeros((4, 2)), None, None, 100.0, support_z=base)
                z = cdae.mesh_arrays(cdae.read(os.path.join(d, r["shape"]))["meshes"][0])["verts"][:, 2]
                self.assertAlmostEqual(float(z.min()), low, places=3)
        self.assertIsNone(threedmr.local_base({"base": "x"}))
        self.assertIsNone(threedmr.local_base({}))
        self.assertEqual(threedmr.local_clear({"clear": [[[1, 2]], "no"]}), [])


if __name__ == "__main__":
    unittest.main()
