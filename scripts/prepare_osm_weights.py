#!/usr/bin/env python3
"""
Prepare O/D weights from OSM for extended Paris network (arr. 1-12).

Outputs two CSVs in project root:
  - osm_zone_weights.csv
  - osm_node_weights.csv

Weights:
  O (origin)  = residential building footprint area + hotels per grid cell
    - 70% residential buildings
    - 30% hotels
  D (dest)    = POI count per grid cell (restaurants + tourism + offices)
    - 40% restaurants/cafes
    - 30% tourism attractions
    - 30% offices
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
NETWORK = ROOT / "network_sectiongraph_extended.xml"  # Extended network
OUT_ZONE = ROOT / "osm_zone_weights_extended.csv"
OUT_NODE = ROOT / "osm_node_weights_extended.csv"
OSM_CACHE_FILE = ROOT / ".osm_data_cache.json"  # Cache for downloaded OSM data

# Bounding box covering arrondissements 1-12 (extended network)
# Approximate bounds for arrondissements 1-12 in Paris
MIN_LAT, MAX_LAT = 48.83, 48.90
MIN_LON, MAX_LON = 2.28, 2.42

# Grid size in degrees (~220 m)
GRID_DEG = 0.002

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Transformer for area/distance (WebMercator)
to_m = Transformer.from_crs("epsg:4326", "epsg:3857", always_xy=True).transform


def fetch_overpass(query: str, max_retries: int = 5, description: str = "data") -> dict:
    """Fetch data from Overpass API with retry logic and progress tracking."""
    import time
    for attempt in range(max_retries):
        try:
            print(f"  Attempt {attempt + 1}/{max_retries}...")
            print(f"  Downloading {description} (this may take several minutes for large queries)...")
            start_time = time.time()
            # Increase timeout for large queries
            resp = requests.post(OVERPASS_URL, data={"data": query}, timeout=600, stream=False)
            resp.raise_for_status()
            
            # Parse response
            print(f"  Parsing response...")
            data = resp.json()
            elapsed = time.time() - start_time
            
            # Count elements
            element_count = 0
            if 'elements' in data:
                element_count = len(data['elements'])
            
            print(f"  ✓ Downloaded {element_count:,} elements in {elapsed:.1f} seconds")
            return data
        except requests.exceptions.Timeout:
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 15  # Shorter waits: 15, 30, 45, 60 seconds
                print(f"  ⚠ Timeout after {time.time() - start_time:.1f} seconds, waiting {wait_time} seconds before retry...")
                time.sleep(wait_time)
            else:
                print(f"  ✗ Timeout after {max_retries} attempts")
                raise
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 504 and attempt < max_retries - 1:
                wait_time = (attempt + 1) * 15  # Shorter waits: 15, 30, 45, 60 seconds
                elapsed = time.time() - start_time if 'start_time' in locals() else 0
                print(f"  ⚠ Gateway timeout (504) after {elapsed:.1f} seconds, waiting {wait_time} seconds before retry...")
                time.sleep(wait_time)
            else:
                print(f"  ✗ HTTP error: {e}")
                raise
    raise Exception("Failed to fetch data after all retries")


def download_residential_buildings():
    """Download residential buildings for origin weights (70% of origins)."""
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:300];
    (
      way["building"]["building"!~"industrial|commercial|retail|warehouse|farm|roof|garage|hotel"]({bbox});
      relation["building"]["building"!~"industrial|commercial|retail|warehouse|farm|roof|garage|hotel"]({bbox});
    );
    out geom;
    """
    return fetch_overpass(q, description="residential buildings")["elements"]


def download_hotels():
    """Download hotels for origin weights (30% of origins)."""
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:300];
    (
      way["building"="hotel"]({bbox});
      way["tourism"="hotel"]({bbox});
      way["tourism"="hostel"]({bbox});
      relation["building"="hotel"]({bbox});
      relation["tourism"="hotel"]({bbox});
      relation["tourism"="hostel"]({bbox});
      node["tourism"="hotel"]({bbox});
      node["tourism"="hostel"]({bbox});
    );
    out geom;
    """
    return fetch_overpass(q, description="hotels")["elements"]


def download_restaurants():
    """Download restaurants/cafes for destination weights (40% of destinations)."""
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:300];
    (
      node["amenity"~"restaurant|cafe|bar|fast_food"]({bbox});
      way["amenity"~"restaurant|cafe|bar|fast_food"]({bbox});
    );
    out center;
    """
    return fetch_overpass(q, description="restaurants/cafes")["elements"]


def download_tourism():
    """Download tourism attractions for destination weights (30% of destinations)."""
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:300];
    (
      node["tourism"~"attraction|museum|monument|artwork|gallery"]({bbox});
      way["tourism"~"attraction|museum|monument|artwork|gallery"]({bbox});
      relation["tourism"~"attraction|museum|monument|artwork|gallery"]({bbox});
    );
    out center;
    """
    return fetch_overpass(q, description="tourism attractions")["elements"]


def download_offices():
    """Download offices for destination weights (30% of destinations)."""
    bbox = f"{MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON}"
    q = f"""
    [out:json][timeout:300];
    (
      node["office"]({bbox});
      way["office"]({bbox});
    );
    out center;
    """
    return fetch_overpass(q, description="offices")["elements"]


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
    print("=" * 60)
    print("Preparing OSM weights for extended network (arr. 1-12)")
    print("=" * 60)
    
    # Check if OSM data is already cached
    residential = None
    hotels = None
    restaurants = None
    tourism = None
    offices = None
    
    if OSM_CACHE_FILE.exists():
        try:
            print("\nLoading OSM data from cache...")
            with open(OSM_CACHE_FILE, 'r') as f:
                cache_data = json.load(f)
            residential = cache_data.get('residential', [])
            hotels = cache_data.get('hotels', [])
            restaurants = cache_data.get('restaurants', [])
            tourism = cache_data.get('tourism', [])
            offices = cache_data.get('offices', [])
            print(f"  ✓ Loaded from cache:")
            print(f"    Residential buildings: {len(residential)}")
            print(f"    Hotels: {len(hotels)}")
            print(f"    Restaurants/cafes: {len(restaurants)}")
            print(f"    Tourism attractions: {len(tourism)}")
            print(f"    Offices: {len(offices)}")
        except Exception as e:
            print(f"  ⚠ Could not load cache: {e}")
            print("  Will download from Overpass API...")
            residential = None
    
    # Download OSM data if not cached
    if residential is None:
        print("\n" + "=" * 60)
        print("Downloading OSM data from Overpass API")
        print("=" * 60)
        print("(This may take several minutes due to API rate limits)")
        
        print("\nDownloading residential buildings (70% of origins)...")
        residential = download_residential_buildings()
        print(f"Residential buildings: {len(residential)}")

        print("\nDownloading hotels (30% of origins)...")
        hotels = download_hotels()
        print(f"Hotels: {len(hotels)}")

        print("\nDownloading restaurants/cafes (40% of destinations)...")
        restaurants = download_restaurants()
        print(f"Restaurants/cafes: {len(restaurants)}")

        print("\nDownloading tourism attractions (30% of destinations)...")
        tourism = download_tourism()
        print(f"Tourism attractions: {len(tourism)}")

        print("\nDownloading offices (30% of destinations)...")
        offices = download_offices()
        print(f"Offices: {len(offices)}")
        
        # Save to cache
        print("\nSaving OSM data to cache...")
        cache_data = {
            'residential': residential,
            'hotels': hotels,
            'restaurants': restaurants,
            'tourism': tourism,
            'offices': offices
        }
        with open(OSM_CACHE_FILE, 'w') as f:
            json.dump(cache_data, f)
        print(f"  ✓ Saved to {OSM_CACHE_FILE}")

    # Build destination POI list (lon,lat) - combine all destination types
    poi_coords = []
    for e in restaurants + tourism + offices:
        if "center" in e:
            lon = e["center"]["lon"]
            lat = e["center"]["lat"]
        elif "lon" in e and "lat" in e:
            lon = e["lon"]
            lat = e["lat"]
        else:
            continue
        poi_coords.append((lon, lat))
    print(f"\nTotal destination POIs: {len(poi_coords)}")

    # Grid weights
    o_weight = {}  # Origin: residential (70%) + hotels (30%)
    d_weight = {}  # Destination: restaurants (40%) + tourism (30%) + offices (30%)

    # Process residential buildings (70% weight)
    print("\nProcessing residential buildings...")
    for b in residential:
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
        # Residential gets 0.7 weight
        o_weight[key] = o_weight.get(key, 0.0) + area * 0.7

    # Process hotels (30% weight)
    print("Processing hotels...")
    for b in hotels:
        if "geometry" in b:
            coords = [(p["lon"], p["lat"]) for p in b["geometry"]]
            if len(coords) >= 3:
                poly = Polygon(coords)
                if not poly.is_valid:
                    poly = poly.buffer(0)
                if not poly.is_empty:
                    area = transform(to_m, poly).area
                    lon, lat = poly.centroid.x, poly.centroid.y
                    key = make_grid_key(lon, lat)
                    # Hotels get 0.3 weight
                    o_weight[key] = o_weight.get(key, 0.0) + area * 0.3
        elif "lon" in b and "lat" in b:
            # Point hotel
            lon, lat = b["lon"], b["lat"]
            key = make_grid_key(lon, lat)
            # Hotels get 0.3 weight (use fixed area for points)
            o_weight[key] = o_weight.get(key, 0.0) + 100.0 * 0.3

    # Process destinations with weights
    print("Processing destination POIs...")
    for e in restaurants:
        if "center" in e:
            lon, lat = e["center"]["lon"], e["center"]["lat"]
        elif "lon" in e and "lat" in e:
            lon, lat = e["lon"], e["lat"]
        else:
            continue
        key = make_grid_key(lon, lat)
        # Restaurants get 0.4 weight
        d_weight[key] = d_weight.get(key, 0.0) + 0.4

    for e in tourism:
        if "center" in e:
            lon, lat = e["center"]["lon"], e["center"]["lat"]
        elif "lon" in e and "lat" in e:
            lon, lat = e["lon"], e["lat"]
        else:
            continue
        key = make_grid_key(lon, lat)
        # Tourism gets 0.3 weight
        d_weight[key] = d_weight.get(key, 0.0) + 0.3

    for e in offices:
        if "center" in e:
            lon, lat = e["center"]["lon"], e["center"]["lat"]
        elif "lon" in e and "lat" in e:
            lon, lat = e["lon"], e["lat"]
        else:
            continue
        key = make_grid_key(lon, lat)
        # Offices get 0.3 weight
        d_weight[key] = d_weight.get(key, 0.0) + 0.3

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
                "d_weight": d_weight.get((ix, iy), 0.0),
            }
        )

    df_zone = pd.DataFrame(records)
    df_zone.to_csv(OUT_ZONE, index=False)
    print(f"Wrote zones: {OUT_ZONE} ({len(df_zone)} rows)")

    # Node weights - simplified: use network nodes and calculate distance to nearest POI
    print("\nGenerating node weights from network...")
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

    # OPTIMIZATION: Build spatial index for POIs (group by grid zones)
    print("Building spatial index for POIs...")
    poi_by_zone = {}  # grid_key -> list of (lon, lat) tuples
    for px, py in poi_coords:
        key = make_grid_key(px, py)
        if key not in poi_by_zone:
            poi_by_zone[key] = []
        poi_by_zone[key].append((px, py))
    print(f"  POIs grouped into {len(poi_by_zone)} grid zones")

    def find_nearest_poi(lon, lat, max_search_zones=3):
        """Find nearest POI using grid-based spatial search."""
        if not poi_coords:
            return 9999.0
        
        # Start with same zone, then expand to neighboring zones
        start_key = make_grid_key(lon, lat)
        min_dist = float('inf')
        
        # Search zones: same zone, then neighbors (expanding outward)
        zones_to_check = [start_key]
        checked_zones = set()
        
        for search_radius in range(max_search_zones + 1):
            current_zones = []
            for key in zones_to_check:
                if key in checked_zones:
                    continue
                checked_zones.add(key)
                
                # Check all POIs in this zone
                if key in poi_by_zone:
                    for px, py in poi_by_zone[key]:
                        dist = haversine_m(lon, lat, px, py)
                        if dist < min_dist:
                            min_dist = dist
                
                # Add neighboring zones for next iteration
                if search_radius < max_search_zones:
                    ix, iy = key
                    for dx in [-1, 0, 1]:
                        for dy in [-1, 0, 1]:
                            if dx == 0 and dy == 0:
                                continue
                            neighbor_key = (ix + dx, iy + dy)
                            if neighbor_key not in checked_zones:
                                current_zones.append(neighbor_key)
            
            zones_to_check = current_zones
            # Early exit if we found a close POI (within 500m)
            if min_dist < 500:
                break
        
        # If no POI found in nearby zones, check all POIs (fallback)
        if min_dist == float('inf'):
            # Use a reasonable default distance
            min_dist = 5000.0
        
        return min_dist

    print("Calculating node weights (distance to nearest POI)...")
    node_rows = []
    processed = 0
    for nid, lon, lat in nodes:
        if processed % 1000 == 0 and processed > 0:
            print(f"  Processed {processed}/{len(nodes)} nodes...")
        key = make_grid_key(lon, lat)
        
        # Use optimized spatial search
        dist = find_nearest_poi(lon, lat)
        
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
        processed += 1

    df_node = pd.DataFrame(node_rows)
    df_node.to_csv(OUT_NODE, index=False)
    print(f"Wrote node weights: {OUT_NODE} ({len(df_node)} rows)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

