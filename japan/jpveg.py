"""Japan's vegetation map laid over WorldCover's land cover (the user, 2026-11-22: Aso's Milk Road, where the grassland
on both sides drew as bare dirt).

ESA WorldCover calls much of Japan's managed grassland (pasture, mown meadow) "cropland" (40), which surface.py draws
as dirt. The Ministry of the Environment's 1/25,000 vegetation map (Biodiversity Center) names those places as
grassland (二次草原, 自然草原, 牧草地, ...). jpveg_converter.py turns its grass polygons into one uint8 mask per z14 map
cell, japan/jpveg_data/<z>/<x>/<y>.npz, on exactly the pixel grid of maprasters.Rasters.worldcover(cell); this module
reads that mask and puts WorldCover's "grassland" (30) in where WorldCover says cropland, shrub, bare or nothing:

    r = apply(key, raster)          # the WorldCover Raster of the cell key, or raster itself when nothing changes

Where WorldCover says tree cover, built-up, water, wetland or snow it is kept: the vegetation map's survey years are
2000-2007, so a forest or a town that WorldCover (2021) sees where it saw grass is the newer fact; only the classes
that can be a misread pasture are replaced (OVERRIDABLE).

mapdata applies it when a cell's landcover layer is decoded (not in the cached file: that one is shared by every
region and run, keyed by the WorldCover release), and keys its cell versions with VERSION while data is installed.

The same mask also greens the ground photo (the user, 2026-11-22: Aso's grass is beige in GSI's photo, flown in the dry
season, and green in life): imagery.Imagery.render_where calls tint() on a texture that took GSI's photo, with the
Sentinel-2 reference's colour (the rest of the chain) mixed in where grass(lat, lon) is set. BNE_JP_GRASSTINT=0 switches
that off.
"""
import json
import logging
import math
import os
import threading
from collections import OrderedDict

import numpy as np

log = logging.getLogger("earthd.jpveg")

# (BNE_JPVEG_DATA: another folder of that layout; BNE_JPVEG=0 switches the layer off)
DATA_DIR = os.environ.get("BNE_JPVEG_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                            "jpveg_data")
ON = os.environ.get("BNE_JPVEG", "1") != "0"
ZOOM = 14                               # the map cells' zoom (mapcells.ZOOM)
PPD = 12000                             # WorldCover's pixels per degree (maprasters.WORLDCOVER_PPD)
CONIFER, DECIDUOUS, EVERGREEN, MIXED = 1, 2, 3, 4      # the forest kinds a mask's `forest` array holds (0: none)
GRASS = 30                              # WorldCover's grassland class: what the mask holds
OVERRIDABLE = (0, 20, 40, 60)           # WorldCover classes a grass pixel replaces: no data, shrubland, cropland, bare


def _data_version():
    """The installed data's version (jpveg_data/manifest.json, written by jpveg_converter.py), 0 without any."""
    try:
        with open(os.path.join(DATA_DIR, "manifest.json"), encoding="utf-8") as f:
            return int(json.load(f).get("version", 0))
    except (OSError, ValueError, TypeError):
        return 0


# mapdata.versions() carries it (only while it is above 0), so the cached tiles and plans of the cells it changes are
# rebuilt after a conversion; the server reads it once, at its start.
VERSION = _data_version() if ON else 0

PROVENANCE = {
    "id": "moe-vegetation",
    "name": "1/25,000 vegetation map (Biodiversity Center, Ministry of the Environment, Japan)",
    "attribution": "1/25,000 vegetation map (Biodiversity Center, Ministry of the Environment, Japan), "
                   "processed by Pacific Spatial Solutions Inc.",
    "licence": "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
    "url": "https://www.biodic.go.jp/",
}


# the photo tint: Sentinel-2's chroma (YCbCr) mixed into the photo where the grass mask is set
TINT_ON = os.environ.get("BNE_JP_GRASSTINT", "1") != "0"
TINT_MIX = 0.9              # share of the way the photo's chroma goes to the (scaled) reference's, at full grass
TINT_CHROMA = 2.1           # the reference's chroma (distance from grey) times this: tone-mapped Sentinel-2 is dull
TINT_LUM = 0.75             # the photo's brightness times this at full grass (its own detail stays)
TINT_WARM = 8.0             # Cb (YCbCr) taken off at full grass: toward yellow-green (Sentinel-2's green with the chroma
                            # scaled read as mint on sunlit slopes; the user, 2026-11-27)
TINT_FLATTEN = 0.35         # share of the photo's brightness detail (above the reference's scale) taken out at full
                            # grass: a mown pasture is an even carpet, the dry-season photo's tufts and tracks are not
TINT_BLUR_PX = 1.0          # the reference's blur (its own texels)
# Only what the photo itself shows as ground with something growing is tinted: the grass polygons hold roads, paved
# lots and bare rock too (Aso's Milk Road: its side road drew green). Dry grass, soil and dirt tracks are yellowish
# (128 - Cb of 7 to 19 there), paving is grey and bright (-5 to 0 at brightness 180 to 195); shadowed grass is grey too,
# but dark. BNE_JP_GRASSGATE=0: every pixel of the polygons as before.
GATE_ON = os.environ.get("BNE_JP_GRASSGATE", "1") != "0"
GATE_YELLOW = (0.0, 8.0)    # 128 - Cb: no tint at the first and under, full tint at the second and over
GATE_DARK = (110.0, 140.0)  # brightness: full tint at the first and under whatever the colour, none added by the second
GATE_BLUR_PX = 0.8          # (the photo's JPEG noise would speckle the gate)
FOREST_KEY = 1              # bump when the forest kinds' use changes: the trees of the cells with forest data are rebuilt
TINT_KEY = 5                # bump when the formula changes: far textures and block photos made with it are rebuilt


def tint_active():
    return TINT_ON and VERSION > 0


RULES = 1                   # bump when how the masks are used elsewhere changes (the verges): mapdata.versions() has it


def tint_key():
    """Extra revisit-key parts of a texture the tint may have touched: () when it is off (every key as before)."""
    return ("jpgrass", TINT_KEY, VERSION) + (() if GATE_ON else ("ungated",)) if tint_active() else ()


def worldcover_window(bounds):
    """maprasters.worldcover_window: the global pixel window (col0, row0, col1, row1) of a lon/lat box (tests compare)."""
    lon0, lat0, lon1, lat1 = bounds
    return (int(math.floor((lon0 + 180.0) * PPD + 1e-9)), int(math.floor((90.0 - lat1) * PPD + 1e-9)),
            int(math.ceil((lon1 + 180.0) * PPD - 1e-9)), int(math.ceil((90.0 - lat0) * PPD - 1e-9)))


def cell_bounds(x, y, z=ZOOM):
    """(lon0, lat0, lon1, lat1) of the Web-Mercator tile (mapcells.CellKey.bounds)."""
    n = 1 << z

    def lat(yf):
        return math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * yf / n))))
    return (x / n * 360.0 - 180.0, lat(y + 1), (x + 1) / n * 360.0 - 180.0, lat(y))


def cell_of(lat, lon, z=ZOOM):
    n = 1 << z
    x = int(math.floor((lon / 360.0 + 0.5) * n))
    y = int(math.floor((0.5 - math.asinh(math.tan(math.radians(lat))) / (2 * math.pi)) * n))
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def _path(key):
    return os.path.join(DATA_DIR, str(key.z), str(key.x), f"{key.y}.npz")


def has_cell(key):
    """True when the cell has a grass mask (the credits ask)."""
    return VERSION > 0 and os.path.isfile(_path(key))


def load_mask(key):
    """The cell's uint8 mask (nonzero = grass in the vegetation map), None when there is none."""
    if VERSION <= 0:
        return None
    try:
        with np.load(_path(key), allow_pickle=False) as z:
            return z["mask"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError) as e:
        log.warning("jpveg %s: unreadable mask (%s: %s): left out", key, type(e).__name__, e)
        return None


def combine(wc, mask):
    """WorldCover classes `wc` (uint8, 2-D) with grass (30) put in where `mask` is set and wc is in OVERRIDABLE.
    The same array when nothing changes."""
    hit = (mask != 0) & np.isin(wc, OVERRIDABLE)
    if not hit.any():
        return wc
    out = wc.copy()
    out[hit] = GRASS
    return out


def apply(key, raster):
    """`raster` (the WorldCover Raster of cell `key`) with the vegetation map's grass in; `raster` itself when the cell
    has no mask, the mask does not fit its grid, or nothing in it changes."""
    mask = load_mask(key)
    if mask is None or raster is None:
        return raster
    if mask.shape != raster.data.shape:
        log.warning("jpveg %s: mask %s does not fit the raster %s (converted with another grid?): left out", key,
                    mask.shape, raster.data.shape)
        return raster
    out = combine(raster.data, mask)
    if out is raster.data:
        return raster
    import dataclasses
    return dataclasses.replace(raster, data=out)


# ---------------------------------------------------------------------------------------------------- photo tint
_masks = OrderedDict()                  # (x, y) -> (mask, forest or None) or None (a file looked for), the last MASKS_KEPT
_masks_lock = threading.Lock()
MASKS_KEPT = 64


def _mask_of(x, y):
    k = (x, y)
    with _masks_lock:
        if k in _masks:
            _masks.move_to_end(k)
            return _masks[k]
    m = None
    try:
        with np.load(os.path.join(DATA_DIR, str(ZOOM), str(x), f"{y}.npz"), allow_pickle=False) as z:
            m = (z["mask"], z["forest"] if "forest" in z.files else None)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError) as e:
        log.warning("jpveg %s/%s: unreadable mask (%s: %s): left out", x, y, type(e).__name__, e)
    with _masks_lock:
        _masks[k] = m
        while len(_masks) > MASKS_KEPT:
            _masks.popitem(last=False)
    return m


def grass(lat, lon):
    """float32 array (shape of lat / lon: 1 where the vegetation map has grass at the point, else 0) at points given as
    arrays of degrees. Nearest mask pixel; 0 outside the converted cells."""
    lat = np.asarray(lat, np.float64)
    lon = np.asarray(lon, np.float64)
    out = np.zeros(lat.shape, np.float32)
    if VERSION <= 0 or not lat.size:
        return out
    n = 1 << ZOOM
    cx = np.clip(np.floor((lon / 360.0 + 0.5) * n), 0, n - 1).astype(np.int64)
    ty = np.arcsinh(np.tan(np.radians(np.clip(lat, -85.05, 85.05))))
    cy = np.clip(np.floor((0.5 - ty / (2 * np.pi)) * n), 0, n - 1).astype(np.int64)
    code = cx * n + cy
    for c in np.unique(code):
        x, y = int(c // n), int(c % n)
        m = _mask_of(x, y)
        if m is None:
            continue
        m = m[0]
        sel = code == c
        c0, r0, _c1, _r1 = worldcover_window(cell_bounds(x, y))
        col = np.clip(np.floor((lon[sel] + 180.0) * PPD).astype(np.int64) - c0, 0, m.shape[1] - 1)
        row = np.clip(np.floor((90.0 - lat[sel]) * PPD).astype(np.int64) - r0, 0, m.shape[0] - 1)
        out[sel] = (m[row, col] != 0)
    return out


def forest(lat, lon):
    """uint8 array (shape of lat / lon): the forest kind (CONIFER, DECIDUOUS, EVERGREEN, MIXED) of the vegetation map at
    each point, 0 where it has none or the cell is not converted (or was converted before forests were). Nearest pixel."""
    lat = np.asarray(lat, np.float64)
    lon = np.asarray(lon, np.float64)
    out = np.zeros(lat.shape, np.uint8)
    if VERSION <= 0 or not lat.size:
        return out
    n = 1 << ZOOM
    cx = np.clip(np.floor((lon / 360.0 + 0.5) * n), 0, n - 1).astype(np.int64)
    ty = np.arcsinh(np.tan(np.radians(np.clip(lat, -85.05, 85.05))))
    cy = np.clip(np.floor((0.5 - ty / (2 * np.pi)) * n), 0, n - 1).astype(np.int64)
    code = cx * n + cy
    for c in np.unique(code):
        x, y = int(c // n), int(c % n)
        m = _mask_of(x, y)
        if m is None or m[1] is None:
            continue
        sel = code == c
        c0, r0, _c1, _r1 = worldcover_window(cell_bounds(x, y))
        f = m[1]
        col = np.clip(np.floor((lon[sel] + 180.0) * PPD).astype(np.int64) - c0, 0, f.shape[1] - 1)
        row = np.clip(np.floor((90.0 - lat[sel]) * PPD).astype(np.int64) - r0, 0, f.shape[0] - 1)
        out[sel] = f[row, col]
    return out


def forest_tag(x, y):
    """A cache-name suffix for a z14 cell's 3D trees (vegetation.py): "" unless the cell has forest data, else a tag with
    the data's version, so a conversion rebuilds those cells' trees only (every other cell keeps its file)."""
    if VERSION <= 0:
        return ""
    m = _mask_of(x, y)
    return f"-jpf{FOREST_KEY}.{VERSION}" if m is not None and m[1] is not None else ""


def forest_groups(group, lat, lon, is_tree, u, g_conifer, g_deciduous):
    """The tree groups of the trees (`group`, uint8 per item; is_tree: the items that are trees) with the vegetation map's
    kind where it has one: conifer / deciduous (evergreen broadleaf as deciduous: the stock shapes have no other),
    mixed forest conifer for `u` (a hashed [0, 1) per item) below 0.5. Only the generic groups are replaced (not a
    regional rule's: palms, eucalyptus, ...)."""
    kind = forest(lat, lon)
    if not kind.any():
        return group
    out = group.copy()
    generic = np.isin(group, (g_conifer, g_deciduous)) & np.asarray(is_tree, bool)
    out[generic & (kind == CONIFER)] = g_conifer
    out[generic & np.isin(kind, (DECIDUOUS, EVERGREEN))] = g_deciduous
    out[generic & (kind == MIXED)] = np.where(u[generic & (kind == MIXED)] < 0.5, g_conifer, g_deciduous)
    return out


def keep_grass_verge(verge, lat, lon):
    """verge (bool per ground sample: surface.paint_roads' bare verge of the roads without sidewalks) without the samples
    the vegetation map calls grass: there the grass reaches the road's edge (Aso's pastures, as in life), elsewhere the
    verge stays. lat / lon: the samples' positions (the same shape)."""
    rr, cc = np.nonzero(verge)
    if not len(rr):
        return verge
    g = grass(np.asarray(lat)[rr, cc], np.asarray(lon)[rr, cc]) > 0
    if not g.any():
        return verge
    out = verge.copy()
    out[rr[g], cc[g]] = False
    return out


def upsample(grid, px):
    """A (n + 1) x (n + 1) grid of corner values spanning a texture edge to edge, bilinear at the px x px texel centres."""
    n = grid.shape[0] - 1
    u = (np.arange(px, dtype=np.float64) + 0.5) / px * n
    i0 = np.clip(np.floor(u).astype(np.int64), 0, n - 1)
    f = (u - i0).astype(np.float32)
    top = grid[i0] * (1 - f)[:, None] + grid[i0 + 1] * f[:, None]            # rows
    return top[:, i0] * (1 - f)[None, :] + top[:, i0 + 1] * f[None, :]       # columns


def _gate(ycc):
    """float32 [h, w], 0..1: how far each pixel of the photo (YCbCr, float) can be grass (GATE_YELLOW, GATE_DARK)."""
    from PIL import Image, ImageFilter

    def blur(c):
        return np.asarray(Image.fromarray(c.astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(GATE_BLUR_PX)),
                          np.float32)
    y, cb = blur(ycc[..., 0]), blur(ycc[..., 1])
    yellow = np.clip((128.0 - cb - GATE_YELLOW[0]) / (GATE_YELLOW[1] - GATE_YELLOW[0]), 0.0, 1.0)
    dark = np.clip((GATE_DARK[1] - y) / (GATE_DARK[1] - GATE_DARK[0]), 0.0, 1.0)
    return np.maximum(yellow, dark)


def tint(rgb, ref, weight):
    """rgb (uint8 [h, w, 3], the ground photo) greened where `weight` (float [h, w], 0..1) says grass: the chroma
    (YCbCr) moves TINT_MIX * weight of the way to the reference's (ref: uint8, the same or a coarser size, the
    Sentinel-2 colours), scaled TINT_CHROMA times away from grey; the brightness times TINT_LUM at full weight. The
    photo's own detail stays (the reference is only a colour). Grey bright pixels (paving, rock) are left (_gate).
    The same array when nothing is grass."""
    if not (weight > 0.0).any():
        return rgb
    from PIL import Image, ImageFilter
    h, w = rgb.shape[:2]
    ycc = np.asarray(Image.fromarray(rgb, "RGB").convert("YCbCr"), np.float32).copy()
    if GATE_ON:
        weight = weight * _gate(ycc)
    rim = Image.fromarray(ref, "RGB").filter(ImageFilter.GaussianBlur(TINT_BLUR_PX))
    rc = np.asarray(rim.resize((w, h), Image.BILINEAR).convert("YCbCr"), np.float32)
    target = 128.0 + TINT_CHROMA * (rc[..., 1:] - 128.0)
    ycc[..., 1:] += (weight * TINT_MIX)[..., None] * (target - ycc[..., 1:])
    ycc[..., 1] -= weight * TINT_WARM
    if TINT_FLATTEN > 0.0:              # (toward the photo's own brightness blurred at the reference's scale)
        y = Image.fromarray(np.clip(ycc[..., 0], 0, 255).astype(np.uint8), "L")
        r = max(1.0, w / max(1, ref.shape[1]))
        ys = np.asarray(y.filter(ImageFilter.GaussianBlur(r)), np.float32)
        ycc[..., 0] += weight * TINT_FLATTEN * (ys - ycc[..., 0])
    ycc[..., 0] *= 1.0 + weight * (TINT_LUM - 1.0)
    out = np.asarray(Image.fromarray(np.clip(np.rint(ycc), 0, 255).astype(np.uint8), "YCbCr").convert("RGB")).copy()
    out[weight <= 0.0] = rgb[weight <= 0.0]         # (not grass: the exact bytes, whatever the colour round trip did)
    return out
