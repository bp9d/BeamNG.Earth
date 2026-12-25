"""The Japan provider's modules (the repository's japan/ folder: gsidem.py, plateau_layer.py), when present.

They live outside server/ and are put on the path here, the one place that does it; the server keeps working without
the folder (each accessor returns None: dem._japan, mapdata's PLATEAU buildings and crossings.REGION stay off, as
upstream). Imported on first use, not at the server's import (the workers import mapdata early).

    g = japanmods.gsidem()          # the module, or None (no folder, or BNE_GSI=0)
    p = japanmods.plateau_layer()   # the module, or None
"""
import os
import sys

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "japan")
_MODS = {}

# Japan's own building style (buildings.STYLES["japan"]; PLATEAU_ATTRS_DESIGN.md stage E): off unless BNE_JP_STYLE=1,
# until it has been judged in game. STYLE_VERSION: in mapdata.versions() while on; bump when the style changes.
STYLE_ON = os.environ.get("BNE_JP_STYLE", "0") == "1"
STYLE_VERSION = 1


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


def jproads():
    """jproads (Japan's one-way carriageways' widths: road_specs' way out), or None without the folder or with gsidem
    off."""
    return _load("jproads") if gsidem() is not None else None


def plateau_tran():
    """plateau_tran (lane counts from PLATEAU's road areas), or None when absent or without converted data."""
    mod = _load("plateau_tran")
    return mod if mod is not None and getattr(mod, "VERSION", 0) > 0 else None


def plateau_layer():
    """plateau_layer (PLATEAU's building footprints), or None when absent."""
    return _load("plateau_layer")
