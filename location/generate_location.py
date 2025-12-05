#!/usr/bin/env python3
"""
Generate MATSim cyclist population using street attributes + counters.

Inputs:
  - SEGMENTS_CSV:  geometry + attributes of sections (id, geometry, road_type, etc.)
  - STATS_CSV:     monthly counts (section_id, onward_frequency, backward_frequency, ...)

Output:
  - population_cyclists.xml.gz : MATSim population (activities: home -> visit, mode=bike)

This version:
  * Uses road_type, facilities, cyclability, section_length, flows
  * Classifies streets as good origins / destinations / through-routes
  * Generates:
      - pass-through trips across the polygon
      - origin→destination trips between plausible streets
      - short local trips
"""

import pandas as pd
import numpy as np
import random
import gzip
from shapely import wkt
from shapely.geometry import Polygon
from lxml import etree
from pyproj import Transformer

# ============================================================
# CONFIG
# ============================================================

# Input files
SEGMENTS_CSV = "../SectionGraphParis.csv"              # has id, geometry, road_type, etc.
STATS_CSV    = "../SectionStatsParis2024Monthly.csv" # has section_id, onward_frequency, ...

# Output MATSim population
OUTPUT_POP   = "population_cyclists.xml"

# Column names
SEGMENT_ID_COL = "id"
STATS_ID_COL   = "section_id"

# Demand scaling (0.1 = 10% sample)
DEMAND_SCALE = 0.10

# Time window for departures (in seconds)
DEP_START = 7 * 3600   # 07:00
DEP_END   = 10 * 3600  # 10:00

# Coordinate systems: input geometry is lon/lat, network is EPSG:2154 (Lambert-93)
TRANSFORMER = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)

# Optional polygon filter (your Les Halles / Le Marais patch)
USE_POLYGON_FILTER = True
polygon = Polygon([
    (2.3430, 48.8668),
    (2.3448, 48.8667),
    (2.3450, 48.8659),
    (2.3430, 48.8659),
])

# Random seed for reproducibility
RANDOM_SEED = 1234
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)

# ============================================================
# HELPER FUNCTIONS
# ============================================================

def project_coord(lon, lat):
    """Project lon/lat -> EPSG:2154 x,y."""
    x, y = TRANSFORMER.transform(lon, lat)
    return x, y

def classify_road_type(road_type: str) -> str:
    """
    Group detailed OSM road types into coarse classes.
    """
    if not isinstance(road_type, str):
        return "local"
    rt = road_type.lower()
    if rt in ["primary", "secondary", "tertiary", "trunk"]:
        return "major"
    if rt in ["residential", "living_street", "service"]:
        return "local"
    if rt in ["pedestrian", "footway", "steps", "path"]:
        return "pedestrian"
    return "local"

# Facilities we consider "good" for cycling
GOOD_FACILITIES = {"dsc", "cycleway", "bicycle_yes", "track", "lane"}
BAD_FACILITIES  = {"bicycle_no", "no_bike"}

def compute_bike_quality(row) -> float:
    """
    Score link quality for cycling using cyclability + facilities.
    Higher = better.
    """
    cl = row.get("cyclability_left", 3)
    cr = row.get("cyclability_right", 3)
    try:
        base = (float(cl) + float(cr)) / 2.0
    except Exception:
        base = 3.0

    fac_l = str(row.get("facility_left", "") or "").lower()
    fac_r = str(row.get("facility_right", "") or "").lower()

    bonus = 0.0
    if any(code in fac_l for code in GOOD_FACILITIES) or any(code in fac_r for code in GOOD_FACILITIES):
        bonus += 1.0
    if "bicycle_no" in fac_l or "bicycle_no" in fac_r:
        bonus -= 1.0

    # keep strictly positive to avoid zero weights
    return max(0.1, base + bonus)

def random_point_along_linestring(ls):
    """Pick a random point along a LineString (returns lon, lat)."""
    if ls.length == 0:
        # fallback: just use first coordinate
        x, y = ls.coords[0]
        return x, y
    d = random.uniform(0, ls.length)
    p = ls.interpolate(d)
    return p.x, p.y

def weighted_sample(df_sub, weight_col, exclude_id=None):
    """
    Sample one row from df_sub with probability proportional to weight_col.
    Optionally exclude a specific id. Returns a Series or None.
    """
    if df_sub.empty:
        return None

    if exclude_id is not None and SEGMENT_ID_COL in df_sub.columns:
        df_sub = df_sub[df_sub[SEGMENT_ID_COL] != exclude_id]
        if df_sub.empty:
            return None

    weights = df_sub[weight_col]
    return df_sub.sample(1, weights=weights).iloc[0]

# For pass-through trips: random point on polygon boundary
poly_bounds = polygon.bounds  # (minx, miny, maxx, maxy)
def random_point_on_boundary():
    x0, y0, x1, y1 = poly_bounds
    side = random.choice(["N", "S", "E", "W"])
    if side == "N":
        x = random.uniform(x0, x1); y = y1
    elif side == "S":
        x = random.uniform(x0, x1); y = y0
    elif side == "E":
        x = x1; y = random.uniform(y0, y1)
    else:
        x = x0; y = random.uniform(y0, y1)
    return (x, y)

# ============================================================
# 1. LOAD SEGMENTS (GEOMETRY + ATTRIBUTES)
# ============================================================

print("Loading segments from:", SEGMENTS_CSV)
segments = pd.read_csv(SEGMENTS_CSV)

if "geometry" not in segments.columns:
    raise ValueError("Segments CSV must contain a 'geometry' column with WKT LINESTRING.")

# Parse WKT geometry to shapely LineString
segments["geom"] = segments["geometry"].apply(wkt.loads)

# Filter by polygon if desired
if USE_POLYGON_FILTER:
    before = len(segments)
    segments = segments[segments["geom"].apply(lambda g: g.intersects(polygon))]
    print(f"Polygon filter: {before} -> {len(segments)} segments")

# Road type class + bike quality
segments["rt_class"]     = segments["road_type"].apply(classify_road_type)
segments["bike_quality"] = segments.apply(compute_bike_quality, axis=1)

# Ensure section length column exists
if "section_length" not in segments.columns:
    segments["section_length"] = 0.0

# ============================================================
# 2. LOAD COUNTERS (STATS)
# ============================================================

print("Loading stats from:", STATS_CSV)
stats = pd.read_csv(STATS_CSV)

if "month_date" in stats.columns:
    stats["month_date"] = pd.to_datetime(stats["month_date"])

# Aggregate over 2024: sum flows, distances; mean speed
stats_agg = (
    stats.groupby(STATS_ID_COL)
    .agg({
        "onward_frequency":         "sum",
        "backward_frequency":       "sum",
        "onward_distance":          "sum",
        "backward_distance":        "sum",
        "onward_average_speed":     "mean",
        "backward_average_speed":   "mean",
    })
    .reset_index()
)

print("Aggregated stats rows:", len(stats_agg))

# ============================================================
# 3. MERGE SEGMENTS + STATS
# ============================================================

df = segments.merge(
    stats_agg,
    left_on=SEGMENT_ID_COL,
    right_on=STATS_ID_COL,
    how="inner"
)

print("Merged rows (segments + stats):", len(df))

if df.empty:
    raise RuntimeError(
        "No matching IDs between segments and stats.\n"
        f"SEGMENT_ID_COL = {SEGMENT_ID_COL}, STATS_ID_COL = {STATS_ID_COL}"
    )

# Basic metrics
df["total_flow"] = df["onward_frequency"].fillna(0) + df["backward_frequency"].fillna(0)
df["total_flow"] = df["total_flow"].replace(0, 0.1)  # avoid zero weights
df["length_m"]   = df["section_length"].fillna(0.0).replace(0, 10.0)

# ============================================================
# 4. ROLE SCORES: ORIGIN / DESTINATION / THROUGH
# ============================================================

def origin_score(row):
    # Residential/smaller streets, good quality, with some flow
    class_factor = {
        "local":      1.0,
        "pedestrian": 0.7,
        "major":      0.4,
    }.get(row["rt_class"], 0.6)
    return class_factor * row["bike_quality"] * np.log1p(row["total_flow"])

def destination_score(row):
    # Pedestrian + local streets: shops, plazas, etc.
    class_factor = {
        "pedestrian": 1.2,
        "local":      1.0,
        "major":      0.5,
    }.get(row["rt_class"], 0.7)
    return class_factor * row["bike_quality"] * np.log1p(row["total_flow"])

def through_score(row):
    # Major, long, high-flow links = good pass-through routes
    class_factor = {
        "major":      1.3,
        "local":      0.7,
        "pedestrian": 0.2,
    }.get(row["rt_class"], 0.5)
    return class_factor * row["bike_quality"] * np.log1p(row["total_flow"]) * np.log1p(row["length_m"])

df["origin_score"]      = df.apply(origin_score, axis=1)
df["destination_score"] = df.apply(destination_score, axis=1)
df["through_score"]     = df.apply(through_score, axis=1)

# keep only links with some role
df = df[
    (df["origin_score"] > 0) |
    (df["destination_score"] > 0) |
    (df["through_score"] > 0)
].copy()

df_origins      = df[df["origin_score"]      > 0].copy()
df_destinations = df[df["destination_score"] > 0].copy()
df_through      = df[df["through_score"]     > 0].copy()

print(f"Role sets: origin={len(df_origins)}, destination={len(df_destinations)}, through={len(df_through)}")

# ============================================================
# 5. BUILD MATSim POPULATION XML
# ============================================================

population = etree.Element("population")

def add_person(person_id, start_lonlat, end_lonlat, depart_time_sec):
    """
    Create one MATSim person with:
      home (start) -> leg (bike) -> visit (end)
    """
    sx, sy = project_coord(*start_lonlat)
    ex, ey = project_coord(*end_lonlat)

    p_el   = etree.SubElement(population, "person", id=str(person_id))
    plan   = etree.SubElement(p_el, "plan", selected="yes")

    etree.SubElement(
        plan,
        "activity",
        type="home",
        x=str(sx),
        y=str(sy),
        end_time=str(int(depart_time_sec)),
    )

    etree.SubElement(plan, "leg", mode="bike")

    etree.SubElement(
        plan,
        "activity",
        type="visit",
        x=str(ex),
        y=str(ey),
    )

# Trip generation
pid = 1
created_trips = 0

for _, row in df.iterrows():
    # target number of trips associated with this section (based on counts)
    base_flow = row["total_flow"] * DEMAND_SCALE
    n_trips   = int(round(base_flow))
    if n_trips <= 0:
        continue

    geom = row["geom"]
    if geom is None or geom.length <= 0:
        continue

    for _ in range(n_trips):
        depart = random.uniform(DEP_START, DEP_END)
        r = random.random()

        # Mix of behaviours:
        # 30% pass-through, 50% origin→destination, 20% short local
        if r < 0.30 and not df_through.empty:
            # PASS-THROUGH: enter + exit polygon
            origin = random_point_on_boundary()
            dest   = random_point_on_boundary()
            add_person(pid, origin, dest, depart)

        elif r < 0.80:
            # ORIGIN → DESTINATION (network-based)
            # Choose origin section
            if not df_origins.empty:
                o_row = weighted_sample(df_origins, "origin_score")
                if o_row is None:
                    o_row = row
            else:
                o_row = row
            ox, oy = random_point_along_linestring(o_row["geom"])

            # Choose destination section (different id if possible)
            if not df_destinations.empty:
                d_row = weighted_sample(df_destinations, "destination_score", exclude_id=o_row[SEGMENT_ID_COL])
                if d_row is None:
                    d_row = row
            else:
                d_row = row
            dx, dy = random_point_along_linestring(d_row["geom"])

            add_person(pid, (ox, oy), (dx, dy), depart)

        else:
            # LOCAL TRIP: short movement inside / near this section
            # origin either on this link or similar-class neighbour
            if random.random() < 0.7:
                ox, oy = random_point_along_linestring(geom)
            else:
                same_class = df[df["rt_class"] == row["rt_class"]]
                candidate = weighted_sample(same_class, "origin_score", exclude_id=row[SEGMENT_ID_COL])
                if candidate is None:
                    candidate = row
                ox, oy = random_point_along_linestring(candidate["geom"])

            # destination: same link or similar-type link
            if random.random() < 0.5:
                dx, dy = random_point_along_linestring(geom)
            else:
                same_class = df[df["rt_class"] == row["rt_class"]]
                candidate = weighted_sample(same_class, "destination_score", exclude_id=row[SEGMENT_ID_COL])
                if candidate is None:
                    candidate = row
                dx, dy = random_point_along_linestring(candidate["geom"])

            add_person(pid, (ox, oy), (dx, dy), depart)

        pid += 1
        created_trips += 1

print(f"Created cyclists (agents): {created_trips}")

# ============================================================
# 6. WRITE MATSim POPULATION (DTD v6)
# ============================================================

xml_body = etree.tostring(
    population,
    pretty_print=True,
    encoding="unicode",
)

header = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">\n'
)

with open(OUTPUT_POP, "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
    f.write('<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">\n')
    f.write(xml_body)     # xml_body is now a str

print("Written MATSim population to:", OUTPUT_POP)