#!/usr/bin/env python3
"""
Create a mapping between SectionGraph sections and OSM-based MATSim links by snapping
section geometries to the nearest network link within a distance threshold.

Usage:
  python scripts/build_osm_section_mapping.py \
    --network network_osm_connected.xml \
    --sections SectionGraphParis.csv \
    --arr "1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement" \
    --out osm_section_mapping.csv \
    --max-dist 30
"""
import argparse
import csv
from pathlib import Path
from typing import Dict, Tuple, List

import pandas as pd
from lxml import etree
from shapely.geometry import LineString
from shapely.strtree import STRtree
from pyproj import Transformer


def read_network_links(network_path: Path, transformer) -> Tuple[List[LineString], List[str]]:
    tree = etree.parse(str(network_path))
    root = tree.getroot()
    ns = {"m": root.nsmap.get(None)} if None in root.nsmap else {}

    nodes: Dict[str, Tuple[float, float]] = {}
    for n in root.findall("m:nodes/m:node", namespaces=ns) if ns else root.findall("nodes/node"):
        nid = n.get("id")
        x = float(n.get("x"))
        y = float(n.get("y"))
        # coords are in WGS84 per config; transform to projected meters
        px, py = transformer.transform(x, y)  # lon, lat -> meters (x=E, y=N)
        nodes[nid] = (px, py)

    geoms: List[LineString] = []
    link_ids: List[str] = []
    for l in root.findall("m:links/m:link", namespaces=ns) if ns else root.findall("links/link"):
        lid = l.get("id")
        from_id = l.get("from")
        to_id = l.get("to")
        if from_id not in nodes or to_id not in nodes:
            continue
        geoms.append(LineString([nodes[from_id], nodes[to_id]]))
        link_ids.append(lid)
    return geoms, link_ids


def parse_section_geom(wkt: str, transformer) -> LineString:
    # WKT is "LINESTRING (lon lat, lon lat, ...)"
    coords = []
    body = wkt.strip()
    body = body.replace("LINESTRING", "").replace("(", "").replace(")", "")
    for part in body.split(","):
        lon, lat = [float(v) for v in part.strip().split()]
        x, y = transformer.transform(lon, lat)
        coords.append((x, y))
    return LineString(coords)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--arr", default="1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-dist", type=float, default=30.0, help="snap threshold in meters")
    args = ap.parse_args()

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)

    print("Reading network links...")
    link_geoms, link_ids = read_network_links(Path(args.network), transformer)
    tree = STRtree(link_geoms)
    print(f"  links: {len(link_geoms)}")

    target_arrs = {a.strip() for a in args.arr.split(",")}
    print("Reading sections...")
    sections = pd.read_csv(args.sections)
    arr_col = "arrondissement" if "arrondissement" in sections.columns else "city_name"
    sections = sections[sections[arr_col].isin(target_arrs)].copy()
    print(f"  sections after arr filter: {len(sections)}")

    output_rows = []
    for _, row in sections.iterrows():
        sid = str(row["id"])
        geom_wkt = row["geometry"]
        sec_geom = parse_section_geom(geom_wkt, transformer)
        idxs, dists = tree.query_nearest(sec_geom, return_distance=True, max_distance=args.max_dist)
        if idxs.size == 0:
            continue
        idx = int(idxs[0])
        dist = float(dists[0])
        if dist <= args.max_dist:
            lid = link_ids[idx]
            output_rows.append((sid, lid, dist))

    print(f"Mapped {len(output_rows)} sections within {args.max_dist} m")
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["section_id", "link_id", "distance_m"])
        for sid, lid, dist in output_rows:
            w.writerow([sid, lid, f"{dist:.2f}"])
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

