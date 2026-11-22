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
"""
import json
import logging
import os

import numpy as np

log = logging.getLogger("earthd.jpveg")

# (BNE_JPVEG_DATA: another folder of that layout; BNE_JPVEG=0 switches the layer off)
DATA_DIR = os.environ.get("BNE_JPVEG_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                            "jpveg_data")
ON = os.environ.get("BNE_JPVEG", "1") != "0"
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
