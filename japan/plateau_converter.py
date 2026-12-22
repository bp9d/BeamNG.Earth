"""PLATEAU CityGML -> GeoJSON building footprints (EJ_PLAN Phase 3).

PLATEAU (Project PLATEAU, MLIT Japan) publishes each city's 3D city model as CityGML. The building
footprints and their heights are what BeamNG.Earth's buildings need (buildings.py.plan reads Overture
attributes: class, height, num_floors, roof_shape). This converter turns a PLATEAU zip's `udx/bldg/*.gml`
into GeoJSON building footprints with `height`, `num_floors` and `roof_type` properties, and the building's `usage`,
`structure` and `year` codes where known (as PLATEAU writes them: plateau_layer.py reads them).

    # one GeoJSON for the whole city
    python japan/plateau_converter.py japan/plateau/40130_fukuoka-shi_city_2024_citygml_2_op.zip \
        japan/plateau/fukuoka_buildings.geojson

    # per z14 map cell, under japan/plateau_data/<z>/<x>/<y>.json.gz (what plateau_layer.py reads)
    python japan/plateau_converter.py japan/plateau/40130_fukuoka-shi_city_2024_citygml_2_op.zip --split

To INSTALL a city (convert AND bump the data version so the server rebuilds the affected map cells),
use install_city.py instead: it runs this converter and updates plateau_data/manifest.json.

    python japan/install_city.py path/to/city.zip

The 2024 PLATEAU data is in EPSG:6697 (JGD2011 geographic, lat/lon degrees) with srsDimension 3, so the
footprint coordinates are already latitude / longitude and no projection is needed. Each point is
"lat lon height"; the footprint uses (lon, lat) as GeoJSON expects. `bldg:lod0FootPrint` holds the
ground footprint; `bldg:measuredHeight` the height in metres; `bldg:storeysAboveGround` the floor count
(9999 = unknown); `bldg:roofType` the roof shape (empty in every city we have, PLATEAU_DATA.md §0.2).

Where a building has LOD2 surfaces (PLATEAU_DATA.md §0.3 A and B):
- roof_shape / roof_height: read from its RoofSurface faces by upstream's tools/lod2_classify.classify_rise (the same
  classifier the German / Swiss / Estonian LoD2 roofs go through), mapped to roof:shape by lod2roofs.SHAPES; a mixed
  roof (5000) says nothing about the shape and is left empty, as lod2roofs does.
- roof_color / facade_color: where the city has textures (Kitakyushu 2020), the mean colour of the texture under its
  roof faces and under its wall faces, shadows and glare left out (the textures are aerial photos with baked shadows:
  PLATEAU Journal j018-3). "#rrggbb", what buildings.parse_color reads.
- parts: a stepped building (every roof face flat within _FLAT_SPAN_M, its levels _STEP_M or more apart: a tower on a
  podium, a penthouse; Fukuoka's Hakata has 920 of its 3,361 LOD2 buildings so) as its roof faces, each a part from
  the ground (its walls' lowest point) to its own level: [{"c": [[lon, lat], ...], "h": m}], what plateau_layer puts
  in the building_parts layer (PLATEAU_DATA.md §0.3 C: buildings.py draws a building's parts in place of its outline).
These need numpy (and Pillow for the colours): the server's .venv has both. Without them the footprints are written
as before.
"""
import argparse
import gzip
import json
import logging
import math
import os
import zipfile
import sys
import xml.etree.ElementTree as ET

log = logging.getLogger("plateau")

# CityGML 2.0 namespaces
_BLDG = "{http://www.opengis.net/citygml/building/2.0}"
_GML = "{http://www.opengis.net/gml}"
_CORE = "{http://www.opengis.net/citygml/2.0}"
_APP = "{http://www.opengis.net/citygml/appearance/2.0}"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:        # (upstream's LoD2 roof classifier and its AdV code -> roof:shape table)
    import numpy as np
    for _d in ("tools", "server"):
        if os.path.join(_ROOT, _d) not in sys.path:
            sys.path.append(os.path.join(_ROOT, _d))
    import lod2_classify
    from lod2roofs import SHAPES as _ROOF_SHAPES
except ImportError as _e:      # (a bare Python: footprints only)
    np = lod2_classify = _ROOF_SHAPES = None
    log.warning("plateau: no LOD2 roof shapes (%s)", _e)
try:
    from PIL import Image, ImageDraw
    # (Kitakyushu 2020 has 16384 px square atlases: over Pillow's bomb limit, but a JPEG is decoded at 1/8 by
    # draft(); anything else that large is skipped, _TEX_FULL_PX)
    Image.MAX_IMAGE_PIXELS = 1 << 29
except ImportError:
    Image = ImageDraw = None
_TEX_FULL_PX = 1 << 24
_STEP_M = 2.5           # roof levels this far apart make a stepped building (parts) ...
_FLAT_SPAN_M = 1.0      # ... when every roof face is flat within this (a pitched face: the outline and its roof shape)
_PARTS_MAX = 60         # more roof faces than this: the outline
_PART_MIN_H = 0.5       # m: a face lower over the ground than this is no part

_M_LAT = 110540.0       # m per degree of latitude / of longitude at the equator (a building's local plane)
_M_LON = 111320.0
_TEX_PX = 256           # a texture is read at most this size (a colour, not the image: JPEG draft decodes it smaller)
_TEX_MIN_PX = 12        # pixels under a building's roof (walls) needed for its colour
_SHADOW = 0.7           # pixels darker than this x the median are shadows (the photos' baked shadows), left out
_HIGHLIGHT = 98         # and the brightest 2 % (glare off glass and metal)

# storeysAboveGround / storeysBelowGround use 9999 for "unknown"
_UNKNOWN = 9999
_USAGE_UNKNOWN = 461        # Building_usage.xml's "unknown", ...
_STRUCTURE_UNKNOWN = 611    # ... BuildingDetailAttribute_buildingStructureType.xml's ...
_YEARS = (1800, 2100)       # ... and a yearOfConstruction outside these (0001)
CELL_ZOOM = 14          # mapcells.ZOOM: the map-data cell the split files are keyed by
MAX_LAT = 85.0511287798066


def _poslist_to_ring(poslist):
    """A gml:posList ("lat lon height ...") -> [(lon, lat), ...] (GeoJSON order), dropping the height."""
    vals = [float(v) for v in poslist.split()]
    out = []
    for i in range(0, len(vals) - 2, 3):
        lat, lon = vals[i], vals[i + 1]
        out.append((lon, lat))
    return out


def _footprint(building):
    """The building's ground footprint as a GeoJSON Polygon coordinate list, or None. lod0FootPrint, else lod0RoofEdge
    (the roof's outline): Fukuoka 2024 gives 23,880 of its buildings only the roof edge, every LOD2 one of Hakata,
    Tenjin and Hakozaki among them, and they were all left out (found 2026-11-21)."""
    fp = building.find(f"{_BLDG}lod0FootPrint")
    if fp is None:
        fp = building.find(f"{_BLDG}lod0RoofEdge")
    if fp is None:
        return None
    for ms in fp.iter(f"{_GML}MultiSurface"):
        for poly in ms.iter(f"{_GML}Polygon"):
            ext = poly.find(f"{_GML}exterior")
            if ext is None:
                continue
            ring = ext.find(f"{_GML}LinearRing")
            if ring is None:
                continue
            pos = ring.find(f"{_GML}posList")
            if pos is None or not pos.text:
                continue
            coords = _poslist_to_ring(pos.text)
            if len(coords) >= 4:
                return [coords]
    return None


def _float(el):
    """float of an element's text, or None."""
    if el is None or not el.text:
        return None
    try:
        return float(el.text)
    except ValueError:
        return None


def _int(el):
    """int of an element's text, or None (9999 = unknown)."""
    v = _float(el)
    if v is None or int(v) == _UNKNOWN:
        return None
    return int(v)


def _code(el):
    """int of an element's text when it is all digits, else None."""
    text = (el.text or "").strip() if el is not None else ""
    return int(text) if text.isdecimal() else None


def _attributes(building):
    """{"usage", "structure", "year"} of a bldg:Building, the keys PLATEAU does not know left out. The codes are the
    city's codelists' (plateau_layer.py maps them: a new table needs no reconversion)."""
    out = {}
    usage = _code(building.find(f"{_BLDG}usage"))
    if usage is not None and usage != _USAGE_UNKNOWN:
        out["usage"] = usage
    # (uro:'s namespace differs between the cities' i-UR versions: the local name only. The first one: the Building's
    # own comes before its BuildingParts')
    st = next((el for el in building.iter()
               if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] == "buildingStructureType"), None)
    structure = _code(st)
    if structure is not None and structure != _STRUCTURE_UNKNOWN:
        out["structure"] = structure
    year = _code(building.find(f"{_BLDG}yearOfConstruction"))
    if year is not None and _YEARS[0] <= year <= _YEARS[1]:
        out["year"] = year
    return out


def _surface_rings(building):
    """{"roof": [(polygon id, [(lat, lon, z), ...]), ...], "wall": [...]}: the LOD2 RoofSurface / WallSurface
    polygons of a building, its BuildingParts' included (they are inside the Building element)."""
    out = {"roof": [], "wall": []}
    for kind, tag in (("roof", "RoofSurface"), ("wall", "WallSurface")):
        for surf in building.iter(f"{_BLDG}{tag}"):
            for poly in surf.iter(f"{_GML}Polygon"):
                pos = poly.find(f"{_GML}exterior/{_GML}LinearRing/{_GML}posList")
                if pos is None or not pos.text:
                    continue
                v = [float(t) for t in pos.text.split()]
                out[kind].append((poly.get(f"{_GML}id"), [tuple(v[i:i + 3]) for i in range(0, len(v) - 2, 3)]))
    return out


def _roof(rings):
    """(roof_shape, roof_height m) of LOD2 roof rings [(lat, lon, z), ...] (lod2_classify on a local metre plane);
    (None, None) when the shape is none of roof:shape's (mixed, no usable face) or the classifier is missing."""
    if lod2_classify is None or not rings:
        return None, None
    lat0, lon0 = rings[0][0][0], rings[0][0][1]
    kx = _M_LON * math.cos(math.radians(lat0))
    local = [np.array([((p[1] - lon0) * kx, (p[0] - lat0) * _M_LAT, p[2]) for p in r]) for r in rings if len(r) >= 3]
    try:
        code, rise = lod2_classify.classify_rise(local)
    except (ValueError, IndexError, FloatingPointError) as e:     # (a degenerate building: footprint only)
        log.debug("plateau: roof not classified: %s", e)
        return None, None
    shape = _ROOF_SHAPES.get(code) if code else None
    if shape is None:
        return None, None
    return shape, (round(float(rise), 2) if shape != "flat" and rise > 0 else None)


def _parts(building, surf):
    """[{"c": ring [[lon, lat], ...], "h": height m}] of a stepped building's roof faces, None for any other (see the
    module's doc: parts). A face with a hole (a courtyard's level inside it) leaves the building to its outline."""
    roofs, walls = surf["roof"], surf["wall"]
    if np is None or not 2 <= len(roofs) <= _PARTS_MAX or not walls:
        return None
    for surf_el in building.iter(f"{_BLDG}RoofSurface"):
        if surf_el.find(f".//{_GML}interior") is not None:
            return None
    ground = min(p[2] for _, r in walls for p in r)
    tops = []
    for _, r in roofs:
        zs = [p[2] for p in r]
        if not zs or max(zs) - min(zs) > _FLAT_SPAN_M:
            return None
        tops.append(max(zs))
    if max(tops) - min(tops) < _STEP_M:
        return None
    out = []
    for (_, r), top in zip(roofs, tops):
        h = top - ground
        ring = [[round(p[1], 7), round(p[0], 7)] for p in r]
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        if h >= _PART_MIN_H and len(ring) >= 4:
            out.append({"c": ring, "h": round(h, 2)})
    return out if len(out) >= 2 else None


def _building_feature(building):
    """(a GeoJSON Feature for one bldg:Building, its LOD2 surfaces); (None, None) without a usable footprint."""
    fp = _footprint(building)
    if fp is None:
        return None, None
    gid = building.get(f"{_GML}id")
    height = _float(building.find(f"{_BLDG}measuredHeight"))
    nf = _int(building.find(f"{_BLDG}storeysAboveGround"))
    roof = building.find(f"{_BLDG}roofType")
    # (PLATEAU's roofType is a code of its own list, not a roof:shape word: only a word is passed on)
    roof_shape = roof.text.strip() if roof is not None and roof.text and not roof.text.strip().isdigit() else None
    surf = _surface_rings(building)
    roof_height = None
    if not roof_shape and surf["roof"]:
        roof_shape, roof_height = _roof([r for _, r in surf["roof"]])
    props = {"id": gid, "height": height, "num_floors": nf, "roof_shape": roof_shape}
    if roof_height is not None:
        props["roof_height"] = roof_height
    parts = _parts(building, surf) if surf["roof"] else None
    if parts:
        props["parts"] = parts
    props.update(_attributes(building))
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": fp}}, surf


def _ring_uv(text):
    """[(u, v), ...] of an app:textureCoordinates text."""
    v = [float(t) for t in text.split()]
    return [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]


def _color(px):
    """'#rrggbb' of pixels (n, 3) with shadows and glare left out, or None with too few."""
    if px is None or len(px) < _TEX_MIN_PX:
        return None
    lum = px @ np.array([0.299, 0.587, 0.114])
    keep = (lum >= _SHADOW * np.median(lum)) & (lum <= np.percentile(lum, _HIGHLIGHT))
    if keep.sum() < _TEX_MIN_PX:
        return None
    r, g, b = (int(round(c)) for c in px[keep].mean(0))
    return f"#{r:02x}{g:02x}{b:02x}"


def _texture_colors(z, gml_name, root, owners, feats):
    """Set roof_color / facade_color on feats from the gml's textures; the count set. owners: polygon id ->
    (index in feats, "roof" | "wall"). Each image is read once, small (_TEX_PX), and its targets' UV rings are
    filled as masks over it."""
    if Image is None or np is None:
        return 0
    base = os.path.dirname(gml_name)
    names = set(z.namelist())
    px = {}                                       # (index, kind) -> [pixel arrays]
    for tex in root.iter(f"{_APP}ParameterizedTexture"):
        uri = tex.find(f"{_APP}imageURI")
        if uri is None or not uri.text:
            continue
        rings = []
        for tgt in tex.iter(f"{_APP}target"):
            own = owners.get((tgt.get("uri") or "").lstrip("#"))
            tc = tgt.find(f"{_APP}TexCoordList/{_APP}textureCoordinates")
            if own is not None and tc is not None and tc.text:
                rings.append((own, _ring_uv(tc.text)))
        path = f"{base}/{uri.text.strip()}".lstrip("/")
        if not rings or path not in names:
            continue
        try:
            with z.open(path) as fh:
                img = Image.open(fh)
                if img.format != "JPEG" and img.width * img.height > _TEX_FULL_PX:
                    log.warning("%s: %dx%d %s not read", path, img.width, img.height, img.format)
                    continue
                img.draft("RGB", (_TEX_PX, _TEX_PX))      # (JPEG: decoded at 1/2, 1/4 or 1/8 of its size)
                img = img.convert("RGB")
                img.thumbnail((_TEX_PX, _TEX_PX))
        except (OSError, ValueError) as e:
            log.warning("%s: %s", path, e)
            continue
        w, h = img.size
        arr = np.asarray(img).reshape(-1, 3)
        for own, uv in rings:
            if len(uv) < 3:
                continue
            mask = Image.new("L", (w, h), 0)
            # (CityGML texture coordinates: v up from the image's bottom)
            ImageDraw.Draw(mask).polygon([(u * w, (1.0 - v) * h) for u, v in uv], fill=1)
            m = np.asarray(mask).reshape(-1).astype(bool)
            if m.any():
                px.setdefault(own, []).append(arr[m])
    n = 0
    for (i, kind), parts in px.items():
        c = _color(np.concatenate(parts).astype(np.float64))
        if c is not None:
            feats[i]["properties"]["roof_color" if kind == "roof" else "facade_color"] = c
            n += 1
    return n


def convert_zip(zip_path):
    """All building footprints of a PLATEAU zip as a list of GeoJSON Features."""
    feats = []
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if not name.endswith(".gml") or "/bldg/" not in name:
                continue
            try:
                root = ET.fromstring(z.read(name))
            except ET.ParseError as e:
                log.warning("%s: parse error: %s", name, e)
                continue
            owners = {}
            first = len(feats)
            for building in root.iter(f"{_BLDG}Building"):
                f, surf = _building_feature(building)
                if f is None:
                    continue
                for kind, rs in surf.items():
                    for pid, _ in rs:
                        if pid:
                            owners[pid] = (len(feats) - first, kind)
                feats.append(f)
            if owners and root.find(f".//{_APP}ParameterizedTexture") is not None:
                _texture_colors(z, name, root, owners, feats[first:])
    return feats


def _cell_of(lat, lon, z=CELL_ZOOM):
    """The Web-Mercator z14 cell (z, x, y) holding lat / lon (mapcells.cell_of's formula)."""
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n) % n
    y = int((1.0 - math.asinh(math.tan(math.radians(max(-MAX_LAT, min(MAX_LAT, lat))))) / math.pi) / 2.0 * n)
    return z, x, max(0, min(n - 1, y))


def _centroid(feature):
    """(lat, lon) of a footprint's first ring (its centroid is close enough to pick the cell)."""
    coords = feature["geometry"]["coordinates"]
    ring = coords[0] if feature["geometry"]["type"] == "Polygon" else coords[0][0]
    lon = sum(p[0] for p in ring) / len(ring)
    lat = sum(p[1] for p in ring) / len(ring)
    return lat, lon


def split_by_cell(feats, out_dir):
    """Write the features into per-cell GeoJSON.gz files under out_dir/<z>/<x>/<y>.json.gz."""
    buckets = {}
    for f in feats:
        lat, lon = _centroid(f)
        buckets.setdefault(_cell_of(lat, lon), []).append(f)
    for (z, x, y), fs in buckets.items():
        path = os.path.join(out_dir, str(z), str(x), f"{y}.json.gz")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # a cell another city already wrote (a z14 cell, ~2.4 km, can straddle a city border): its buildings are kept,
        # those of this city (same ids: a re-install) replaced
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                old = json.load(fh).get("features", [])
        except (OSError, ValueError):
            old = []
        if old:
            ids = {f["properties"].get("id") for f in fs}
            fs = [f for f in old if f.get("properties", {}).get("id") not in ids] + fs
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({"type": "FeatureCollection", "features": fs}, fh)
    return len(buckets)


def main():
    ap = argparse.ArgumentParser(description="PLATEAU CityGML -> GeoJSON building footprints")
    ap.add_argument("zip", help="the PLATEAU citygml zip")
    ap.add_argument("out", nargs="?", help="the GeoJSON file to write (omit with --split)")
    ap.add_argument("--split", action="store_true",
                    help="write per z14 cell files under japan/plateau_data/<z>/<x>/<y>.json.gz")
    ap.add_argument("--out-dir", default=os.environ.get("BNE_PLATEAU_DATA")
                    or os.path.join(os.path.dirname(os.path.abspath(__file__)), "plateau_data"),
                    help="the --split output directory (default: japan/plateau_data)")
    ap.add_argument("--pretty", action="store_true", help="indent the JSON")
    args = ap.parse_args()

    feats = convert_zip(args.zip)
    if args.split:
        n = split_by_cell(feats, args.out_dir)
        print(f"{len(feats)} buildings -> {n} cells under {args.out_dir}")
        return
    if not args.out:
        ap.error("an output GeoJSON path is needed (or --split)")
    fc = {"type": "FeatureCollection", "features": feats}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False, indent=2 if args.pretty else None)
    print(f"{len(feats)} buildings -> {args.out}")


if __name__ == "__main__":
    main()
