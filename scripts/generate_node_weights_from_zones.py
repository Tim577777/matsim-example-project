#!/usr/bin/env python3
"""
Generate node weights from zone weights and network.
This avoids slow OSM API calls by using already downloaded zone data.
"""
import pandas as pd
import xml.etree.ElementTree as ET
from pathlib import Path
import math

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "network_sectiongraph_extended.xml"
ZONE_WEIGHTS = ROOT / "osm_zone_weights_extended.csv"
OUT_NODE = ROOT / "osm_node_weights_extended.csv"

# Grid parameters (must match prepare_osm_weights.py)
MIN_LAT, MAX_LAT = 48.83, 48.90
MIN_LON, MAX_LON = 2.28, 2.42
GRID_DEG = 0.002

def make_grid_key(lon, lat):
    ix = int((lon - MIN_LON) / GRID_DEG)
    iy = int((lat - MIN_LAT) / GRID_DEG)
    return ix, iy

def haversine_m(lon1, lat1, lon2, lat2):
    R = 6371000
    dlon = math.radians(lon2 - lon1)
    dlat = math.radians(lat2 - lat1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(
        math.radians(lat2)
    ) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

def main():
    print("=" * 60)
    print("Generating node weights from zone weights")
    print("=" * 60)
    
    # Load zone weights to get POI locations (zones with d_weight > 0)
    print(f"\nLoading zone weights: {ZONE_WEIGHTS}")
    zones = pd.read_csv(ZONE_WEIGHTS)
    print(f"Loaded {len(zones)} zones")
    
    # Get zones with destinations (d_weight > 0) - these have POIs
    dest_zones = zones[zones['d_weight'] > 0]
    print(f"Zones with destinations: {len(dest_zones)}")
    
    # Create POI coordinates from zone centroids (weighted by d_weight)
    poi_coords = []
    for _, zone in dest_zones.iterrows():
        # Add multiple POIs per zone based on weight (more weight = more POIs)
        num_pois = max(1, int(zone['d_weight'] * 10))  # Scale factor
        for _ in range(num_pois):
            poi_coords.append((zone['centroid_lon'], zone['centroid_lat']))
    print(f"Generated {len(poi_coords)} POI coordinates from zones")
    
    # Load network nodes
    print(f"\nLoading network: {NETWORK}")
    tree = ET.parse(NETWORK)
    nodes = []
    for node in tree.findall('.//node'):
        nid = node.get('id')
        lon = float(node.get('x'))
        lat = float(node.get('y'))
        if MIN_LON <= lon <= MAX_LON and MIN_LAT <= lat <= MAX_LAT:
            nodes.append((nid, lon, lat))
    print(f"Network nodes in bbox: {len(nodes)}")
    
    # Calculate node weights
    print("\nCalculating node weights...")
    print(f"Processing {len(nodes)} nodes against {len(poi_coords)} POI coordinates...")
    node_rows = []
    
    # Optimize: group POIs by zone for faster lookup
    poi_by_zone = {}
    for px, py in poi_coords:
        key = make_grid_key(px, py)
        zone_id = f"{key[0]}_{key[1]}"
        if zone_id not in poi_by_zone:
            poi_by_zone[zone_id] = []
        poi_by_zone[zone_id].append((px, py))
    
    print(f"POIs distributed across {len(poi_by_zone)} zones")
    
    for i, (nid, lon, lat) in enumerate(nodes):
        if (i + 1) % 5000 == 0:
            percent = (i + 1) / len(nodes) * 100
            print(f"  Processed {i + 1}/{len(nodes)} nodes ({percent:.1f}%)...")
        
        key = make_grid_key(lon, lat)
        zone_id = f"{key[0]}_{key[1]}"
        
        # Find minimum distance to any POI
        # First check POIs in same zone, then all POIs if needed
        if not poi_coords:
            dist = 9999.0
        else:
            # Check same zone first (faster)
            same_zone_pois = poi_by_zone.get(zone_id, [])
            if same_zone_pois:
                dist = min(haversine_m(lon, lat, px, py) for px, py in same_zone_pois)
            else:
                # Check all POIs (slower, but needed for nodes far from POIs)
                dist = min(haversine_m(lon, lat, px, py) for px, py in poi_coords)
        
        w_node = 1.0 / (1.0 + dist)
        node_rows.append({
            "node_id": nid,
            "zone_id": zone_id,
            "lon": lon,
            "lat": lat,
            "w_node": w_node,
        })
    
    # Write to CSV
    df_node = pd.DataFrame(node_rows)
    df_node.to_csv(OUT_NODE, index=False)
    print(f"\nWrote node weights: {OUT_NODE} ({len(df_node)} rows)")
    print("Done!")

if __name__ == "__main__":
    main()

