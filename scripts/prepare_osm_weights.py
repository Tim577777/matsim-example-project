#!/usr/bin/env python3
"""
Prepare O/D weights from OSM for central Paris (arr. 1-4 area approx).

Outputs two CSVs in project root:
  - osm_zone_weights.csv
  - osm_node_weights.csv

Weights:
  O (origin)  = residential building footprint area per grid cell
  D (dest)    = POI count per grid cell (office + retail + education)
  P(i->j) ∝ O_i * D_j * exp(-d_ij / alpha)  (alpha ~ 3000 m, in Java)

Node selection:
  For each network node, we compute distance to nearest POI.
  Node weight w_node = 1 / (1 + dist_m). Nodes are grouped by grid cell.

Dependencies: requests, shapely, pyproj, lxml, pandas
"""
import json
import math
import sys
from pathlib import Path

import pandas as pd
import requests
from lxml import etree
from shapely.geometry import Polygon, Point
from shapely.ops import transform
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "network.xml"
OUT_ZONE = ROOT / "osm_zone_weights.csv"
OUT_NODE = ROOT / "osm_node_weights.csv"

# Bounding box covering arrondissements 1-4 roughly
MIN_LAT, MAX_LAT = 48.84, 48.88
MIN_LON, MAX_LON = 2.32, 2.38

# Grid size in degrees (~220 m)
GRID_DEG = 0.002

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Transformer for area/distance (WebMercator)
to_m = Transformer.from_crs("epsg:4326", "epsg:3857", always_xy=True).transform


def fetch_overpass(query: str) -> dict:
    resp = requests.post(OVERPASS_URL, data={"data": query})
    resp.raise_for_status()
    return resp.json()


def download_buildings():
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:120];
    (
      way["building"]["building"!~"industrial|commercial|retail|warehouse|farm|roof|garage"]({bbox});
      relation["building"]["building"!~"industrial|commercial|retail|warehouse|farm|roof|garage"]({bbox});
    );
    out geom;
    """
    return fetch_overpass(q)["elements"]


def download_pois():
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:120];
    (
      node["office"]({bbox});
      node["shop"]({bbox});
      node["amenity"~"school|university|college|kindergarten"]({bbox});
      way["office"]({bbox});
      way["shop"]({bbox});
      way["amenity"~"school|university|college|kindergarten"]({bbox});
    );
    out center;
    """
    return fetch_overpass(q)["elements"]


def make_grid_key(lon, lat):
    ix = int((lon - MIN_LON) / GRID_DEG)
    iy = int((lat - MIN_LAT) / GRID_DEG)
    return ix, iy


def grid_bounds(ix, iy):
    min_lon = MIN_LON + ix * GRID_DEG
    max_lon = min_lon + GRID_DEG
    min_lat = MIN_LAT + iy * GRID_DEG
    max_lat = min_lat + GRID_DEG
    return min_lon, min_lat, max_lon, max_lat


def load_network_nodes():
    nodes = []
    with NETWORK.open("rb") as f:
        tree = etree.parse(f)
        for n in tree.xpath("//node"):
            nid = n.get("id")
            lon = float(n.get("x"))
            lat = float(n.get("y"))
            if MIN_LON <= lon <= MAX_LON and MIN_LAT <= lat <= MAX_LAT:
                nodes.append((nid, lon, lat))
    return nodes


def main():
    print("Downloading OSM buildings...")
    buildings = download_buildings()
    print(f"Buildings: {len(buildings)}")

    print("Downloading OSM POIs (office/retail/education)...")
    pois = download_pois()
    print(f"POIs: {len(pois)}")

    # Build POI list (lon,lat)
    poi_coords = []
    for e in pois:
        if "center" in e:
            lon = e["center"]["lon"]
            lat = e["center"]["lat"]
        elif "lon" in e and "lat" in e:
            lon = e["lon"]
            lat = e["lat"]
        else:
            continue
        poi_coords.append((lon, lat))

    # Grid weights
    o_weight = {}
    d_weight = {}

    for b in buildings:
        if "geometry" not in b:
            continue
        coords = [(p["lon"], p["lat"]) for p in b["geometry"]]
        if len(coords) < 3:
            continue
        poly = Polygon(coords)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty:
            continue
        area = transform(to_m, poly).area
        lon, lat = poly.centroid.x, poly.centroid.y
        key = make_grid_key(lon, lat)
        o_weight[key] = o_weight.get(key, 0.0) + area

    for lon, lat in poi_coords:
        key = make_grid_key(lon, lat)
        d_weight[key] = d_weight.get(key, 0) + 1

    # Build zone dataframe
    records = []
    keys = set(o_weight.keys()) | set(d_weight.keys())
    for ix, iy in keys:
        min_lon, min_lat, max_lon, max_lat = grid_bounds(ix, iy)
        cx = (min_lon + max_lon) / 2
        cy = (min_lat + max_lat) / 2
        records.append(
            {
                "zone_id": f"{ix}_{iy}",
                "min_lon": min_lon,
                "min_lat": min_lat,
                "max_lon": max_lon,
                "max_lat": max_lat,
                "centroid_lon": cx,
                "centroid_lat": cy,
                "o_weight": o_weight.get((ix, iy), 0.0),
                "d_weight": d_weight.get((ix, iy), 0),
            }
        )

    df_zone = pd.DataFrame(records)
    df_zone.to_csv(OUT_ZONE, index=False)
    print(f"Wrote zones: {OUT_ZONE} ({len(df_zone)} rows)")

    # Node weights
    nodes = load_network_nodes()
    print(f"Network nodes in bbox: {len(nodes)}")

    def haversine_m(lon1, lat1, lon2, lat2):
        R = 6371000
        dlon = math.radians(lon2 - lon1)
        dlat = math.radians(lat2 - lat1)
        a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(
            math.radians(lat2)
        ) * math.sin(dlon / 2) ** 2
        return 2 * R * math.asin(math.sqrt(a))

    node_rows = []
    for nid, lon, lat in nodes:
        key = make_grid_key(lon, lat)
        if not poi_coords:
            dist = 9999.0
        else:
            dist = min(haversine_m(lon, lat, px, py) for px, py in poi_coords)
        w_node = 1.0 / (1.0 + dist)
        node_rows.append(
            {
                "node_id": nid,
                "zone_id": f"{key[0]}_{key[1]}",
                "lon": lon,
                "lat": lat,
                "w_node": w_node,
            }
        )

    df_node = pd.DataFrame(node_rows)
    df_node.to_csv(OUT_NODE, index=False)
    print(f"Wrote node weights: {OUT_NODE} ({len(df_node)} rows)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

