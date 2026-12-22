"""PLATEAU converter: LOD2 roof shapes (PLATEAU_DATA.md §0.3 A), texture colours (§0.3 B), and per-cell files that
keep another city's buildings. Synthetic data only: no zip needed."""
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "japan"))

import plateau_converter as conv  # noqa: E402
import plateau_layer  # noqa: E402

LAT, LON = 33.886, 130.880          # Kokura
_DLAT = 1.0 / conv._M_LAT          # degrees per metre
_DLON = 1.0 / (conv._M_LON * np.cos(np.radians(LAT)))


def _ll(e, n, z):
    """(lat, lon, z) of a point e, n metres from Kokura (PLATEAU's axis order)."""
    return (LAT + n * _DLAT, LON + e * _DLON, z)


def _pos(pts):
    return " ".join(f"{float(a)!r} {float(b)!r} {float(c)!r}" for a, b, c in pts)


def _gml(roofs, walls=(), texture=None):
    """A CityModel with one Building: a 10 x 6 m footprint, the given roof / wall rings [(e, n, z), ...] (closed)
    with polygon ids R<i> / W<i>; texture: (image name, {polygon id: [(u, v), ...]})."""
    fp = [_ll(e, n, 0.0) for e, n in ((0, 0), (10, 0), (10, 6), (0, 6), (0, 0))]

    def surf(tag, rings, p):
        return "".join(
            f'<bldg:boundedBy><bldg:{tag}><bldg:lod2MultiSurface><gml:MultiSurface><gml:surfaceMember>'
            f'<gml:Polygon gml:id="{p}{i}"><gml:exterior><gml:LinearRing gml:id="{p}{i}r"><gml:posList>'
            f'{_pos([_ll(*q) for q in r])}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon>'
            f'</gml:surfaceMember></gml:MultiSurface></bldg:lod2MultiSurface></bldg:{tag}></bldg:boundedBy>'
            for i, r in enumerate(rings))
    app = ""
    if texture:
        img, uvs = texture
        app = ("<app:appearanceMember><app:Appearance><app:surfaceDataMember><app:ParameterizedTexture>"
               f"<app:imageURI>{img}</app:imageURI>" + "".join(
                   f'<app:target uri="#{pid}"><app:TexCoordList><app:textureCoordinates ring="#{pid}r">'
                   f'{" ".join(f"{u} {v}" for u, v in uv)}</app:textureCoordinates></app:TexCoordList></app:target>'
                   for pid, uv in uvs.items()) +
               "</app:ParameterizedTexture></app:surfaceDataMember></app:Appearance></app:appearanceMember>")
    return (
        '<core:CityModel xmlns:core="http://www.opengis.net/citygml/2.0" xmlns:gml="http://www.opengis.net/gml" '
        'xmlns:bldg="http://www.opengis.net/citygml/building/2.0" '
        'xmlns:app="http://www.opengis.net/citygml/appearance/2.0"><core:cityObjectMember>'
        '<bldg:Building gml:id="b1"><bldg:measuredHeight uom="m">7.0</bldg:measuredHeight>'
        '<bldg:lod0FootPrint><gml:MultiSurface><gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing>'
        f'<gml:posList>{_pos(fp)}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>'
        '</gml:MultiSurface></bldg:lod0FootPrint>'
        + surf("RoofSurface", roofs, "R") + surf("WallSurface", walls, "W") +
        '</bldg:Building></core:cityObjectMember>' + app + '</core:CityModel>')


# a gabled roof over the 10 x 6 m box: eaves at 5 m, the ridge along e at n = 3, 7 m
GABLE = [[(0, 0, 5), (10, 0, 5), (10, 3, 7), (0, 3, 7), (0, 0, 5)],
         [(0, 3, 7), (10, 3, 7), (10, 6, 5), (0, 6, 5), (0, 3, 7)]]
FLAT = [[(0, 0, 6), (10, 0, 6), (10, 6, 6), (0, 6, 6), (0, 0, 6)]]
WALL = [[(0, 0, 0), (10, 0, 0), (10, 0, 5), (0, 0, 5), (0, 0, 0)]]


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _zip(gml, images=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("udx/bldg/1_bldg_6697_op.gml", gml)
        for name, data in images:
            z.writestr(f"udx/bldg/{name}", data)
    return buf


def _jpeg(left, right):
    """A 64 x 64 JPEG: its left half one colour, its right half another."""
    from PIL import Image
    a = np.zeros((64, 64, 3), np.uint8)
    a[:, :32] = left
    a[:, 32:] = right
    out = io.BytesIO()
    Image.fromarray(a).save(out, "JPEG", quality=95)
    return out.getvalue()


@unittest.skipIf(conv.lod2_classify is None, "numpy / tools/lod2_classify not importable")
class RoofTest(unittest.TestCase):
    def _props(self, gml):
        feats = conv.convert_zip(_zip(gml))
        self.assertEqual(len(feats), 1)
        return feats[0]["properties"]

    def test_gabled_roof_and_its_rise(self):
        p = self._props(_gml(GABLE))
        self.assertEqual(p["roof_shape"], "gabled")
        self.assertAlmostEqual(p["roof_height"], 2.0, delta=0.1)

    def test_flat_roof_has_no_roof_height(self):
        p = self._props(_gml(FLAT))
        self.assertEqual(p["roof_shape"], "flat")
        self.assertNotIn("roof_height", p)

    def test_lod1_only_building_has_no_shape(self):
        self.assertIsNone(self._props(_gml([]))["roof_shape"])

    def test_roof_edge_when_no_footprint(self):
        # Fukuoka 2024: every LOD2 building has lod0RoofEdge and no lod0FootPrint
        p = self._props(_gml(GABLE).replace("lod0FootPrint", "lod0RoofEdge"))
        self.assertEqual(p["roof_shape"], "gabled")


# a stepped building: a 6 m podium over the east half, a 20 m tower over the west, on walls from 0.5 m
STEPS = [[(0, 0, 20.5), (5, 0, 20.5), (5, 6, 20.5), (0, 6, 20.5), (0, 0, 20.5)],
         [(5, 0, 6.5), (10, 0, 6.5), (10, 6, 6.5), (5, 6, 6.5), (5, 0, 6.5)]]
WALL_LOW = [[(0, 0, 0.5), (10, 0, 0.5), (10, 0, 6.5), (0, 0, 6.5), (0, 0, 0.5)]]


@unittest.skipIf(conv.np is None, "numpy missing")
class PartsTest(unittest.TestCase):
    def _props(self, roofs, walls=WALL_LOW):
        return conv.convert_zip(_zip(_gml(roofs, walls)))[0]["properties"]

    def test_stepped_building_as_its_roof_faces(self):
        parts = self._props(STEPS)["parts"]
        self.assertEqual(sorted(p["h"] for p in parts), [6.0, 20.0])         # (over the walls' lowest point)
        tower = next(p for p in parts if p["h"] == 20.0)
        self.assertEqual(len(tower["c"]), 5)
        self.assertEqual(tower["c"][0], tower["c"][-1])
        self.assertAlmostEqual(tower["c"][0][0], LON, places=6)               # ([lon, lat])
        self.assertAlmostEqual(tower["c"][0][1], LAT, places=6)

    def test_one_level_or_pitched_no_parts(self):
        self.assertNotIn("parts", self._props(FLAT, WALL))
        self.assertNotIn("parts", self._props(GABLE, WALL))
        low = [[(e, n, z - 13.0) if z > 10 else (e, n, z) for e, n, z in r] for r in STEPS]   # (7.5 / 6.5: 1 m apart)
        self.assertNotIn("parts", self._props(low))

    def test_no_walls_no_parts(self):
        self.assertNotIn("parts", self._props(STEPS, ()))

    def test_layer_makes_the_parts(self):
        gj = {"features": [{"type": "Feature", "properties": dict(self._props(STEPS), facade_color="#445566"),
                            "geometry": {"type": "Polygon", "coordinates": [[[LON, LAT], [LON + 1e-4, LAT],
                                                                             [LON + 1e-4, LAT + 1e-4], [LON, LAT]]]}}]}
        b = plateau_layer._features_from_geojson(gj, "buildings")
        p = plateau_layer._parts_from_geojson(gj, "building_parts")
        self.assertEqual(len(p), 2)
        self.assertEqual({str(v) for v in p.attrs["building_id"]}, {str(b.ids[0])})   # (the building's own id)
        self.assertTrue(str(b.ids[0]).startswith(plateau_layer._ID_PREFIX))
        self.assertEqual(sorted(float(v) for v in p.attrs["height"]), [6.0, 20.0])
        self.assertEqual({str(v) for v in p.attrs["roof_shape"]}, {"flat"})
        self.assertEqual({str(v) for v in p.attrs["facade_color"]}, {"#445566"})
        self.assertTrue(np.isnan(p.attrs["min_height"]).all())
        self.assertEqual(list(p.ids), sorted(p.ids))
        self.assertIsNone(plateau_layer._parts_from_geojson({"features": gj["features"][:0]}, "building_parts"))


@unittest.skipIf(conv.Image is None or conv.lod2_classify is None, "Pillow / numpy missing")
class ColourTest(unittest.TestCase):
    def test_roof_and_wall_colours_from_their_own_uv(self):
        # the roof's UV ring on the image's red left half, the wall's on its blue right half
        uv = {"R0": [(0.05, 0.05), (0.45, 0.05), (0.45, 0.95), (0.05, 0.95), (0.05, 0.05)],
              "W0": [(0.55, 0.05), (0.95, 0.05), (0.95, 0.95), (0.55, 0.95), (0.55, 0.05)]}
        gml = _gml(FLAT, WALL, texture=("1_bldg_6697_appearance/t.jpg", uv))
        z = _zip(gml, [("1_bldg_6697_appearance/t.jpg", _jpeg((200, 30, 30), (30, 30, 200)))])
        p = conv.convert_zip(z)[0]["properties"]
        r = _rgb(p["roof_color"])
        w = _rgb(p["facade_color"])
        self.assertGreater(r[0], 150)
        self.assertLess(r[2], 80)
        self.assertGreater(w[2], 150)
        self.assertLess(w[0], 80)

    def test_shadows_left_out(self):
        px = np.array([[180, 180, 180]] * 60 + [[20, 20, 20]] * 40, np.float64)
        self.assertEqual(conv._color(px), "#b4b4b4")

    def test_too_few_pixels_no_colour(self):
        self.assertIsNone(conv._color(np.full((3, 3), 100.0)))


_URO = ("https://www.geospatial.jp/iur/uro/1.4", "https://www.geospatial.jp/iur/uro/3.1")


def _attr_gml(usage=None, structure=None, year=None, uro=_URO[0]):
    """_gml's building with these attributes (the texts PLATEAU writes; None: no element)."""
    add = ""
    if usage is not None:
        add += f"<bldg:usage>{usage}</bldg:usage>"
    if year is not None:
        add += f"<bldg:yearOfConstruction>{year}</bldg:yearOfConstruction>"
    if structure is not None:
        add += (f'<uro:buildingDetailAttribute xmlns:uro="{uro}"><uro:BuildingDetailAttribute>'
                f"<uro:buildingStructureType>{structure}</uro:buildingStructureType>"
                "</uro:BuildingDetailAttribute></uro:buildingDetailAttribute>")
    return _gml([]).replace("<bldg:lod0FootPrint>", add + "<bldg:lod0FootPrint>")


class AttributeTest(unittest.TestCase):
    def _props(self, gml):
        return conv.convert_zip(_zip(gml))[0]["properties"]

    def test_usage_structure_year(self):
        p = self._props(_attr_gml(411, 601, 1985))
        self.assertEqual((p["usage"], p["structure"], p["year"]), (411, 601, 1985))

    def test_unknown_values_leave_no_key(self):
        for gml in (_attr_gml(461, 611, "0001"), _attr_gml("x", "", 2101), _attr_gml()):
            p = self._props(gml)
            for k in ("usage", "structure", "year"):
                self.assertNotIn(k, p)

    def test_structure_whatever_the_uro_namespace(self):
        for uro in _URO:
            self.assertEqual(self._props(_attr_gml(structure=603, uro=uro))["structure"], 603)


class SplitTest(unittest.TestCase):
    def _f(self, fid, lon=LON, lat=LAT):
        ring = [[lon, lat], [lon + 1e-4, lat], [lon + 1e-4, lat + 1e-4], [lon, lat]]
        return {"type": "Feature", "properties": {"id": fid}, "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_a_second_city_keeps_the_first_ones_buildings(self):
        with tempfile.TemporaryDirectory() as d:
            conv.split_by_cell([self._f("a1"), self._f("a2")], d)
            conv.split_by_cell([self._f("b1"), self._f("a2")], d)     # (a2 again: replaced, not doubled)
            z, x, y = conv._cell_of(LAT, LON)
            with gzip.open(os.path.join(d, str(z), str(x), f"{y}.json.gz"), "rt", encoding="utf-8") as fh:
                ids = [f["properties"]["id"] for f in json.load(fh)["features"]]
            self.assertEqual(sorted(ids), ["a1", "a2", "b1"])


class LayerTest(unittest.TestCase):
    def test_layer_reads_the_new_attributes(self):
        f = self._one({"id": "x", "height": 7.0, "roof_shape": "gabled", "roof_height": 2.0,
                       "roof_color": "#112233", "facade_color": "#445566"})
        self.assertEqual(str(f.attrs["roof_shape"][0]), "gabled")
        self.assertAlmostEqual(float(f.attrs["roof_height"][0]), 2.0)
        self.assertEqual(str(f.attrs["roof_color"][0]), "#112233")
        self.assertEqual(str(f.attrs["facade_color"][0]), "#445566")

    def test_layer_reads_old_files(self):
        f = self._one({"id": "x", "height": 7.0, "roof_type": None})
        self.assertEqual(str(f.attrs["roof_shape"][0]), "")
        self.assertTrue(np.isnan(f.attrs["roof_height"][0]))

    def _one(self, props):
        ring = [[LON, LAT], [LON + 1e-4, LAT], [LON + 1e-4, LAT + 1e-4], [LON, LAT]]
        gj = {"features": [{"type": "Feature", "properties": props,
                            "geometry": {"type": "Polygon", "coordinates": [ring]}}]}
        return plateau_layer._features_from_geojson(gj, "buildings")


if __name__ == "__main__":
    unittest.main()
