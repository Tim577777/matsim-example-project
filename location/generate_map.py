#!/usr/bin/env python3
"""
generate_map.py  (EPSG:2154 version)

Pipeline:
1. Build a Le Marais-only MATSim network.xml from SectionGraphParis.csv (in EPSG:2154)
2. Generate population_cyclists.xml from SectionGraphParis.csv + SectionStatsParis2024Monthly.csv (also EPSG:2154)
"""

import pandas as pd
import numpy as np
from shapely import wkt
from shapely.geometry import LineString
from pyproj import Transformer

# -----------------------------
# CONFIG
# -----------------------------

LE_MARAIS_ARR = [
    "1er Arrondissement",
    "2e Arrondissement",
    "3e Arrondissement",
    "4e Arrondissement",
]

# Network defaults (for bikes)
DEFAULT_FREESPEED = 5.0      # m/s ~ 18 km/h
DEFAULT_CAPACITY = 1000.0    # veh/hour
DEFAULT_LANES = 1.0
DEFAULT_MODES = "bike"

# CRS transformer: WGS84 (lon,lat in degrees) -> EPSG:2154 (x,y in meters)
TRANSFORMER = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)

# For OD generation
ORIGIN_ROAD_WEIGHTS = {
    "residential": 1.8,
    "living_street": 2.0,
    "pedestrian": 1.2,
    "service": 0.7,
    "primary": 0.4,
    "secondary": 0.6,
    "tertiary": 0.8,
}

DEST_ROAD_WEIGHTS = {
    "residential": 0.7,
    "living_street": 1.0,
    "pedestrian": 1.8,
    "service": 0.9,
    "primary": 1.2,
    "secondary": 1.0,
    "tertiary": 1.0,
}

# -----------------------------
# GEOMETRY HELPERS
# -----------------------------

def parse_linestring_coords(geom_wkt: str):
    """
    Parse WKT LINESTRING and return list of (lon, lat) tuples in WGS84 degrees.
    """
    if not isinstance(geom_wkt, str) or geom_wkt.strip() == "":
        return []
    try:
        geom = wkt.loads(geom_wkt)
        if not isinstance(geom, LineString):
            return []
        return [(float(x), float(y)) for x, y in geom.coords]
    except Exception:
        return []


def get_section_endpoints(geom_wkt: str):
    """
    Return (lon1, lat1, lon2, lat2) for the LINESTRING endpoints (WGS84 degrees).
    Returns None if invalid.
    """
    coords = parse_linestring_coords(geom_wkt)
    if len(coords) < 2:
        return None
    (lon1, lat1) = coords[0]
    (lon2, lat2) = coords[-1]
    return lon1, lat1, lon2, lat2


def project_lonlat_to_2154(lon, lat):
    """
    Project a single WGS84 (lon, lat) to EPSG:2154 (x, y) in meters.
    """
    x, y = TRANSFORMER.transform(lon, lat)
    return float(x), float(y)

# -----------------------------
# CYCLABILITY + OD HELPERS
# -----------------------------

def compute_cyclability_score(row):
    """
    Combine cyclability_left/right and bike facilities into a single score.
    Assumes cyclability_* in [1..3] (1=bad,3=good) or NaN.
    """
    left = row.get("cyclability_left", np.nan)
    right = row.get("cyclability_right", np.nan)

    scores = []
    if pd.notna(left):
        scores.append(left)
    if pd.notna(right):
        scores.append(right)

    if len(scores) == 0:
        base = 1.0  # neutral if unknown
    else:
        # Normalize 1..3 to ~0.5..1.5 (so medium ~1)
        base = (np.mean(scores) - 2.0) * 0.5 + 1.0

    facility_left = str(row.get("facility_left", "") or "").lower()
    facility_right = str(row.get("facility_right", "") or "").lower()

    facility_factor = 1.0
    for f in [facility_left, facility_right]:
        if f == "dsc":          # dedicated separated cycleway
            facility_factor *= 1.4
        elif f == "bicycle_no":
            facility_factor *= 0.4
        elif f in ("bus_lane", "cycle_lane"):
            facility_factor *= 1.2

    return max(0.05, base * facility_factor)


def road_weight(road_type: str, table: dict):
    if not isinstance(road_type, str):
        return 0.5
    return table.get(road_type.lower(), 0.6)

# -----------------------------
# SECTION TABLE FOR OD (EPSG:2154)
# -----------------------------

def build_section_table_for_od(
    sections_csv: str,
    counters_csv: str,
    le_marais_only: bool = True,
    min_length_m: float = 10.0,
):
    """
    Build a section table (for OD generation) with:
        - id
        - city_name
        - lon, lat (WGS84)
        - x, y (EPSG:2154, meters)
        - origin_prob / dest_prob
    """
    sections = pd.read_csv(sections_csv)
    counters = pd.read_csv(counters_csv)

    if le_marais_only:
        sections = sections[sections["city_name"].isin(LE_MARAIS_ARR)].copy()

    sections = sections[sections["section_length"] >= min_length_m].copy()

    # Centroids from WKT (lon, lat in degrees)
    centroids = sections["geometry"].apply(parse_linestring_coords)

    def centroid_lon(coords):
        return np.mean([c[0] for c in coords]) if coords else np.nan

    def centroid_lat(coords):
        return np.mean([c[1] for c in coords]) if coords else np.nan

    sections["lon"] = centroids.apply(centroid_lon)
    sections["lat"] = centroids.apply(centroid_lat)
    sections = sections.dropna(subset=["lon", "lat"])

    # Project centroids to EPSG:2154 (meters)
    xs = []
    ys = []
    for lon, lat in zip(sections["lon"].values, sections["lat"].values):
        x, y = project_lonlat_to_2154(lon, lat)
        xs.append(x)
        ys.append(y)
    sections["x"] = xs
    sections["y"] = ys

    # Counter data aggregated per section_id
    cnt = (
        counters.groupby("section_id", as_index=False)[
            ["onward_frequency", "backward_frequency"]
        ]
        .mean()
        .rename(
            columns={
                "onward_frequency": "mean_onward_freq",
                "backward_frequency": "mean_backward_freq",
            }
        )
    )

    sections = sections.merge(
        cnt, how="left", left_on="id", right_on="section_id"
    )

    sections["mean_onward_freq"] = sections["mean_onward_freq"].fillna(0.0)
    sections["mean_backward_freq"] = sections["mean_backward_freq"].fillna(0.0)
    sections["total_freq"] = sections["mean_onward_freq"] + sections["mean_backward_freq"]

    if (sections["total_freq"] > 0).any():
        sections["total_freq"] = sections["total_freq"] + 0.01
    else:
        sections["total_freq"] = 1.0

    sections["cyclability_score"] = sections.apply(compute_cyclability_score, axis=1)

    sections["origin_road_weight"] = sections["road_type"].apply(
        lambda rt: road_weight(rt, ORIGIN_ROAD_WEIGHTS)
    )
    sections["dest_road_weight"] = sections["road_type"].apply(
        lambda rt: road_weight(rt, DEST_ROAD_WEIGHTS)
    )

    sections["origin_weight"] = (
        sections["total_freq"]
        * sections["cyclability_score"]
        * sections["origin_road_weight"]
    )
    sections["dest_weight"] = (
        sections["total_freq"]
        * sections["cyclability_score"]
        * sections["dest_road_weight"]
    )

    def normalise(col):
        s = col.sum()
        if s <= 0:
            return np.ones(len(col)) / len(col)
        return col / s

    sections["origin_prob"] = normalise(sections["origin_weight"])
    sections["dest_prob"] = normalise(sections["dest_weight"])

    return sections

# -----------------------------
# OD GENERATION (EPSG:2154, meters)
# -----------------------------

def generate_od_pairs(
    sections: pd.DataFrame,
    n_agents: int,
    min_separation_m: float = 80.0,
    seed: int = 42,
):
    """
    Use x,y (EPSG:2154) for distances and for MATSim coordinates.
    """
    rng = np.random.default_rng(seed)

    ids = sections["id"].values
    origin_probs = sections["origin_prob"].values
    dest_probs = sections["dest_prob"].values

    xs = sections["x"].values   # EPSG:2154
    ys = sections["y"].values   # EPSG:2154
    lons = sections["lon"].values  # for debugging if needed
    lats = sections["lat"].values
    arrs = sections["city_name"].values

    def dist_m(idx_o, idx_d):
        dx = xs[idx_o] - xs[idx_d]
        dy = ys[idx_o] - ys[idx_d]
        return float(np.sqrt(dx * dx + dy * dy))

    origin_idx = rng.choice(len(sections), size=n_agents, p=origin_probs)
    dest_idx = rng.choice(len(sections), size=n_agents, p=dest_probs)

    for i in range(n_agents):
        for _ in range(10):
            if origin_idx[i] == dest_idx[i] or dist_m(origin_idx[i], dest_idx[i]) < min_separation_m:
                dest_idx[i] = rng.choice(len(sections), p=dest_probs)
            else:
                break

    data = {
        "person_id": np.arange(1, n_agents + 1, dtype=int),

        "origin_section_id": ids[origin_idx],
        "origin_x": xs[origin_idx],
        "origin_y": ys[origin_idx],
        "origin_lon": lons[origin_idx],
        "origin_lat": lats[origin_idx],
        "origin_arrondissement": arrs[origin_idx],

        "dest_section_id": ids[dest_idx],
        "dest_x": xs[dest_idx],
        "dest_y": ys[dest_idx],
        "dest_lon": lons[dest_idx],
        "dest_lat": lats[dest_idx],
        "dest_arrondissement": arrs[dest_idx],
    }

    return pd.DataFrame(data)

# -----------------------------
# POPULATION XML WRITER (EPSG:2154)
# -----------------------------

def seconds_to_hhmmss(sec: int) -> str:
    sec = int(sec) % (24 * 3600)
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def write_population_xml(
    agents_df: pd.DataFrame,
    xml_path: str,
    mode: str = "bike",
    home_type: str = "home",
    dest_type: str = "visit",
    base_depart_time_sec: int = 8 * 3600,
    depart_time_jitter_sec: int = 3600,
    dest_duration_sec: int = 3600,
    seed: int = 42,
):
    """
    Writes MATSim population in EPSG:2154 coordinates (x,y in meters).
    """
    rng = np.random.default_rng(seed)

    with open(xml_path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">\n')
        f.write("<population>\n")

        for _, row in agents_df.iterrows():
            pid = str(row["person_id"])

            jitter = int(rng.integers(-depart_time_jitter_sec, depart_time_jitter_sec + 1))
            depart_time = base_depart_time_sec + jitter
            end_home1_time = seconds_to_hhmmss(depart_time)

            arrive_visit_time = depart_time + 15 * 60
            end_visit_time = arrive_visit_time + dest_duration_sec
            end_visit_time_str = seconds_to_hhmmss(end_visit_time)
            arrive_home2_time = end_visit_time + 15 * 60
            arrive_home2_time_str = seconds_to_hhmmss(arrive_home2_time)

            ox = row["origin_x"]  # EPSG:2154
            oy = row["origin_y"]
            dx = row["dest_x"]
            dy = row["dest_y"]

            f.write(f'  <person id="{pid}">\n')
            f.write('    <plan selected="yes">\n')

            f.write(
                f'      <activity type="{home_type}" x="{ox}" y="{oy}" end_time="{end_home1_time}"/>\n'
            )
            f.write(f'      <leg mode="{mode}"/>\n')

            f.write(
                f'      <activity type="{dest_type}" x="{dx}" y="{dy}" end_time="{end_visit_time_str}"/>\n'
            )
            f.write(f'      <leg mode="{mode}"/>\n')

            f.write(
                f'      <activity type="{home_type}" x="{ox}" y="{oy}" start_time="{arrive_home2_time_str}"/>\n'
            )

            f.write('    </plan>\n')
            f.write('  </person>\n')

        f.write("</population>\n")

    print(f"✅ MATSim population written to: {xml_path} (EPSG:2154)")

# -----------------------------
# NETWORK XML WRITER (EPSG:2154)
# -----------------------------

def write_network_xml_from_sections(
    sections_csv: str,
    xml_path: str,
    le_marais_only: bool = True,
    min_length_m: float = 10.0,
):
    """
    Build a simple bike network from SectionGraphParis.csv.

    - Reads geometry in WGS84.
    - Projects endpoints to EPSG:2154.
    - Nodes at section endpoints (deduplicated by projected coordinates).
    - Two directed links (both directions) per section.
    """
    df = pd.read_csv(sections_csv)

    if le_marais_only:
        df = df[df["city_name"].isin(LE_MARAIS_ARR)].copy()

    df = df[df["section_length"] >= min_length_m].copy()
    print(f"Building network from {len(df)} sections")

    # Node creation
    node_dict = {}  # (x_round, y_round) -> node_id
    node_list = []  # list of (node_id, x, y)
    next_node_id = 1

    def get_node_id(x, y):
        nonlocal next_node_id
        # round to 0.1 m to deduplicate
        key = (round(x, 1), round(y, 1))
        if key in node_dict:
            return node_dict[key]
        nid = str(next_node_id)
        next_node_id += 1
        node_dict[key] = nid
        node_list.append((nid, x, y))
        return nid

    # Links
    link_list = []
    next_link_id = 1

    for _, row in df.iterrows():
        endpoints = get_section_endpoints(row.get("geometry", ""))
        if endpoints is None:
            continue
        lon1, lat1, lon2, lat2 = endpoints

        x1, y1 = project_lonlat_to_2154(lon1, lat1)
        x2, y2 = project_lonlat_to_2154(lon2, lat2)

        n1 = get_node_id(x1, y1)
        n2 = get_node_id(x2, y2)

        length = float(row.get("section_length", 1.0)) or 1.0  # already in meters

        # Forward link
        link_id_fwd = str(next_link_id)
        next_link_id += 1
        link_list.append((link_id_fwd, n1, n2, length))

        # Backward link
        link_id_bwd = str(next_link_id)
        next_link_id += 1
        link_list.append((link_id_bwd, n2, n1, length))

    print(f"Created {len(node_list)} nodes and {len(link_list)} links")

    # Write MATSim network.xml
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<!DOCTYPE network SYSTEM "http://www.matsim.org/files/dtd/network_v2.dtd">\n')
        f.write('<network name="le_marais_bike_epsg2154">\n')

        f.write("  <nodes>\n")
        for nid, x, y in node_list:
            # x,y in EPSG:2154 (meters)
            f.write(f'    <node id="{nid}" x="{x}" y="{y}"/>\n')
        f.write("  </nodes>\n")

        f.write('  <links capperiod="01:00:00">\n')
        for lid, from_id, to_id, length in link_list:
            f.write(
                f'    <link id="{lid}" from="{from_id}" to="{to_id}" '
                f'length="{length:.1f}" freespeed="{DEFAULT_FREESPEED}" '
                f'capacity="{DEFAULT_CAPACITY}" permlanes="{DEFAULT_LANES}" '
                f'modes="{DEFAULT_MODES}"/>\n'
            )
        f.write("  </links>\n")

        f.write("</network>\n")

    print(f"✅ MATSim network written to: {xml_path} (EPSG:2154)")

# -----------------------------
# MAIN
# -----------------------------

if __name__ == "__main__":
    SECTIONS_CSV = "../SectionGraphParis.csv"
    COUNTERS_CSV = "../SectionStatsParis2024Monthly.csv"
    NETWORK_XML = "network.xml"
    POP_XML = "population_cyclists.xml"

    # 1) Build Le Marais bike network (EPSG:2154)
    write_network_xml_from_sections(
        sections_csv=SECTIONS_CSV,
        xml_path=NETWORK_XML,
        le_marais_only=True,
        min_length_m=15.0,
    )

    # 2) Build OD + population (EPSG:2154)
    sections_table = build_section_table_for_od(
        sections_csv=SECTIONS_CSV,
        counters_csv=COUNTERS_CSV,
        le_marais_only=True,
        min_length_m=15.0,
    )

    agents_df = generate_od_pairs(
        sections=sections_table,
        n_agents=5000,
        min_separation_m=120.0,
        seed=123,
    )

    agents_df.to_csv("generated_agents_locations.csv", index=False)
    print("Saved generated_agents_locations.csv")

    write_population_xml(
        agents_df=agents_df,
        xml_path=POP_XML,
        mode="bike",
        home_type="home",
        dest_type="visit",
        base_depart_time_sec=8 * 3600,
        depart_time_jitter_sec=3600,
        dest_duration_sec=3600,
        seed=42,
    )