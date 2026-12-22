"""The Japan provider's modules (the repository's japan/ folder: gsidem.py, plateau_layer.py), when present.

They live outside server/ and are put on the path here, the one place that does it; the server keeps working without
the folder (each accessor returns None: dem._japan, mapdata's PLATEAU buildings and crossings.REGION stay off, as
upstream). Imported on first use, not at the server's import (the workers import mapdata early).

    g = japanmods.gsidem()          # the module, or None (no folder, or BNE_GSI=0)
    p = japanmods.plateau_layer()   # the module, or None
    m = japanmods.gsimap()          # the module, or None (no folder, BNE_GSI_MAP=0 or gsidem off)
"""
import os
import sys

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "japan")
_MODS = {}


def _load(name):
    if name not in _MODS:
        mod = None
        if os.path.isdir(DIR):
            if DIR not in sys.path:
                sys.path.append(DIR)        # (after server/: a name there is never shadowed)
            try:
                mod = __import__(name)
            except ImportError:
                mod = None
        _MODS[name] = mod
    return _MODS[name]


def gsidem():
    """gsidem (GSI Japan's elevation), or None when absent or off (BNE_GSI=0)."""
    mod = _load("gsidem")
    return mod if mod is not None and getattr(mod, "ON", False) else None


def gsimap():
    """gsimap (GSI Japan's tiles for the world map), or None when absent or off (BNE_GSI_MAP=0, or gsidem off)."""
    if gsidem() is None:
        return None
    mod = _load("gsimap")
    return mod if mod is not None and getattr(mod, "ON", False) else None


def jproads():
    """jproads (Japan's one-way carriageways' widths: road_specs' way out), or None without the folder or with gsidem
    off."""
    return _load("jproads") if gsidem() is not None else None


def plateau_tran():
    """plateau_tran (lane counts from PLATEAU's road areas), or None when absent or without converted data."""
    mod = _load("plateau_tran")
    return mod if mod is not None and getattr(mod, "VERSION", 0) > 0 else None


def monorail():
    """monorail (Japan's monorail viaducts as forest rows), or None without the folder or with gsidem off."""
    return _load("monorail") if gsidem() is not None else None


def plateau_layer():
    """plateau_layer (PLATEAU's building footprints), or None when absent."""
    return _load("plateau_layer")


def jpveg():
    """jpveg (the Ministry of the Environment's grass polygons over WorldCover), or None when absent, off
    (BNE_JPVEG=0) or without any converted data (japan/jpveg_converter.py)."""
    mod = _load("jpveg")
    return mod if mod is not None and getattr(mod, "VERSION", 0) > 0 else None
