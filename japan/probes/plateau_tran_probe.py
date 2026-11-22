#!/usr/bin/env python3
"""Inspect a PLATEAU CityGML zip's transportation (tran) data.

    python japan/probes/plateau_tran_probe.py japan/plateau/<city>.zip
    python japan/probes/plateau_tran_probe.py japan/plateau/<city>.zip --gml udx/tran/12345_tran.gml

Prints: which udx packages exist; which tran GML files exist; which CityGML /
PLATEAU element names appear (tran:Road, tran:TrafficArea, tran:AuxiliaryTrafficArea,
tran:Intersection, lane / RoadNetwork extensions); the attributes each carries;
the coordinate dimensionality (2D vs 3D: does the data carry heights?); samples.
Standard library only; writes no files.
"""
import argparse
import collections
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = {
    "gml": "http://www.opengis.net/gml",
    "core": "http://www.opengis.net/citygml/2.0",
    "tran": "http://www.opengis.net/citygml/transportation/2.0",
    "uro": "http://www.opengis.net/citygml/urbanobject/2.0",
    "gen": "http://www.opengis.net/citygml/generics/2.0",
    "dem": "http://www.opengis.net/citygml/relief/2.0",
    "bldg": "http://www.opengis.net/citygml/building/2.0",
    "luse": "http://www.opengis.net/citygml/landuse/2.0",
    "frn": "http://www.opengis.net/citygml/cityfurniture/2.0",
    "veg": "http://www.opengis.net/citygml/vegetation/2.0",
}


def _local(tag):
    if tag.startswith("{"):
        uri, _, name = tag[1:].partition("}")
        for prefix, ns in NS.items():
            if uri == ns:
                return f"{prefix}:{name}"
        return name
    return tag


def _packages(names):
    out = collections.defaultdict(list)
    for n in names:
        parts = n.replace("\\", "/").split("/")
        if len(parts) >= 2 and parts[0] == "udx":
            out[parts[1]].append(n)
        elif n.lower().endswith((".gml", ".xml")):
            out["(other)"].append(n)
    return out


def _poslist_dims(text):
    vals = text.split()
    n = len(vals)
    if n == 0:
        return 0, 0
    for dims in (3, 2):
        if n % dims == 0:
            return n // dims, dims
    return n, 1


def _report_gml(z, name, max_samples=3):
    try:
        root = ET.fromstring(z.read(name))
    except ET.ParseError as e:
        print(f"  !! parse error: {e}")
        return
    tags = collections.Counter()
    attrs = collections.defaultdict(collections.Counter)
    dims = collections.Counter()
    samples = collections.defaultdict(list)
    for el in root.iter():
        t = _local(el.tag)
        tags[t] += 1
        for k, v in el.attrib.items():
            attrs[t][_local(k)] += 1
        if t in ("gml:posList", "gml:pos") and el.text:
            if t == "gml:posList":
                n, d = _poslist_dims(el.text)
                dims[d] += 1
            else:
                dims[len(el.text.split())] += 1
        if t in ("tran:function", "tran:width", "gml:name", "core:creationDate",
                 "uro:lane", "tran:Intersection", "tran:Road", "tran:TrafficArea",
                 "tran:AuxiliaryTrafficArea") and len(samples[t]) < max_samples:
            txt = (el.text or "").strip()
            if txt:
                samples[t].append(txt)
    print(f"  elements ({len(tags)} kinds):")
    for t, c in tags.most_common():
        if t.startswith(("tran:", "uro:", "gen:", "core:", "gml:")) or "lane" in t.lower() \
                or "intersection" in t.lower() or "road" in t.lower():
            print(f"    {t:40} {c}")
    print(f"  coordinate dimensions: {dict(dims)}  (3 = lat/lon/height, 2 = lat/lon)")
    for t, vals in samples.items():
        print(f"  sample {t}: {vals}")
    for t in ("tran:Road", "tran:TrafficArea", "tran:AuxiliaryTrafficArea", "tran:Intersection"):
        if attrs.get(t):
            print(f"  attributes of {t}: {dict(attrs[t])}")


def main():
    ap = argparse.ArgumentParser(description="Inspect a PLATEAU zip's tran data")
    ap.add_argument("zip")
    ap.add_argument("--gml")
    ap.add_argument("--max-files", type=int, default=3)
    args = ap.parse_args()
    if not os.path.isfile(args.zip):
        ap.error(f"no such file: {args.zip}")
    with zipfile.ZipFile(args.zip) as z:
        names = z.namelist()
        pkgs = _packages(names)
        print(f"{args.zip}: {len(names)} members")
        print("packages:")
        for p in sorted(pkgs):
            gmls = [n for n in pkgs[p] if n.lower().endswith(".gml")]
            print(f"  {p:10} {len(pkgs[p]):5} members, {len(gmls):4} .gml")
        tran = [n for n in pkgs.get("tran", []) if n.lower().endswith(".gml")]
        if not tran:
            print("\nNO udx/tran/*.gml: this city has no transportation data.")
            return 0
        print(f"\ntran GML files: {len(tran)}")
        for n in tran[:10]:
            print(f"  {n}  ({z.getinfo(n).file_size / 1e6:.1f} MB)")
        if len(tran) > 10:
            print(f"  ... and {len(tran) - 10} more")
        todo = [args.gml] if args.gml else tran[:max(1, args.max_files)]
        for n in todo:
            if n not in names:
                print(f"\n!! not in the zip: {n}")
                continue
            print(f"\n--- {n} ---")
            _report_gml(z, n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
