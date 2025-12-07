import pandas as pd
import numpy as np
from shapely import wkt
from shapely.geometry import LineString

# -----------------------------
# CONFIG
# -----------------------------

LE_MARAIS_ARR = [
    "1er Arrondissement",
    "2e Arrondissement",
    "3e Arrondissement",
    "4e Arrondissement",
]

# Road-type base weights for origins and destinations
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
    "pedestrian": 1.8,   # shopping / central streets
    "service": 0.9,
    "primary": 1.2,
    "secondary": 1.0,
    "tertiary": 1.0,
}

# -----------------------------
# HELPER FUNCTIONS
# -----------------------------

def parse_geometry_centroid(geom_wkt: str):
    """
    Parse LINESTRING WKT and return centroid (lon, lat).
    Returns (None, None) if parsing fails.
    """
    if not isinstance(geom_wkt, str) or geom_wkt.strip() == "":
        return None, None
    try:
        geom = wkt.loads(geom_wkt)
        if isinstance(geom, LineString):
            c = geom.centroid
            return float(c.x), float(c.y)
        else:
            c = geom.centroid
            return float(c.x), float(c.y)
    except Exception:
        return None, None


def compute_cyclability_score(row):
    """
    Combine cyclability_left/right and bike facilities into a single score.
    Assumes cyclability_* in [1..3] (1=bad,3=good) or NaN.
    Facilities examples:
        - 'DSC': dedicated/separated cycle lane (good)
        - 'bicycle_no': explicitly no cycling (bad)
        - empty / NaN: neutral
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
    """
    Convert road_type string to a base weight using a lookup table.
    Unknown types get a small neutral weight.
    """
    if not isinstance(road_type, str):
        return 0.5
    rt = road_type.lower()
    return table.get(rt, 0.6)


def build_section_table(
    sections_csv: str,
    counters_csv: str,
    le_marais_only: bool = True,
    allowed_section_ids=None,
    min_length_m: float = 10.0,
):
    """
    Build a section table with:
        - id
        - arrondissement
        - centroid lon/lat
        - origin_weight
        - dest_weight
    """
    # Load data
    sections = pd.read_csv(sections_csv)
    counters = pd.read_csv(counters_csv)

    # Optionally filter to Le Marais
    if le_marais_only:
        sections = sections[sections["city_name"].isin(LE_MARAIS_ARR)].copy()

    # Optionally filter to shrunk network
    if allowed_section_ids is not None:
        sections = sections[sections["id"].isin(allowed_section_ids)].copy()

    # Filter out very short sections (artefacts)
    sections = sections[sections["section_length"] >= min_length_m].copy()

    # Parse centroids
    centroids = sections["geometry"].apply(parse_geometry_centroid)
    sections["lon"] = centroids.apply(lambda p: p[0])
    sections["lat"] = centroids.apply(lambda p: p[1])
    sections = sections.dropna(subset=["lon", "lat"])

    # Aggregate counter data per section_id (mean monthly freq)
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

    # Join counters onto sections → assumes 'id' in map == 'section_id' in counters
    sections = sections.merge(
        cnt, how="left", left_on="id", right_on="section_id"
    )

    sections["mean_onward_freq"] = sections["mean_onward_freq"].fillna(0.0)
    sections["mean_backward_freq"] = sections["mean_backward_freq"].fillna(0.0)
    sections["total_freq"] = (
        sections["mean_onward_freq"] + sections["mean_backward_freq"]
    )

    # Avoid everything being exactly zero if some sections have no counters at all
    if (sections["total_freq"] > 0).any():
        sections["total_freq"] = sections["total_freq"] + 0.01
    else:
        sections["total_freq"] = 1.0

    # Cyclability score
    sections["cyclability_score"] = sections.apply(
        compute_cyclability_score, axis=1
    )

    # Road-type weights
    sections["origin_road_weight"] = sections["road_type"].apply(
        lambda rt: road_weight(rt, ORIGIN_ROAD_WEIGHTS)
    )
    sections["dest_road_weight"] = sections["road_type"].apply(
        lambda rt: road_weight(rt, DEST_ROAD_WEIGHTS)
    )

    # Final weights: demand * cyclability * road-type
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

    # Normalise to probabilities (avoid division by zero)
    def normalise(col):
        s = col.sum()
        if s <= 0:
            return np.ones(len(col)) / len(col)
        return col / s

    sections["origin_prob"] = normalise(sections["origin_weight"])
    sections["dest_prob"] = normalise(sections["dest_weight"])

    return sections


def generate_od_pairs(
    sections: pd.DataFrame,
    n_agents: int,
    min_separation_m: float = 80.0,
    seed: int = 42,
):
    """
    Generate origin/destination pairs based on precomputed section probabilities.

    Returns a DataFrame with columns:
        - person_id
        - origin_section_id, origin_lon, origin_lat
        - dest_section_id, dest_lon, dest_lat
        - origin_arrondissement, dest_arrondissement
    """
    rng = np.random.default_rng(seed)

    ids = sections["id"].values
    origin_probs = sections["origin_prob"].values
    dest_probs = sections["dest_prob"].values

    lons = sections["lon"].values
    lats = sections["lat"].values
    arrs = sections["city_name"].values

    # Simple approximate distance (no projection; OK for small area in Paris)
    def approx_dist_m(idx_o, idx_d):
        # rough conversion: 1 degree lat ≈ 111 km, 1 deg lon ≈ 75 km near Paris
        dx = (lons[idx_o] - lons[idx_d]) * 75000.0
        dy = (lats[idx_o] - lats[idx_d]) * 111000.0
        return np.sqrt(dx * dx + dy * dy)

    origin_idx = rng.choice(len(sections), size=n_agents, p=origin_probs)
    dest_idx = rng.choice(len(sections), size=n_agents, p=dest_probs)

    # Enforce minimal separation and avoid O == D when possible
    for i in range(n_agents):
        for _ in range(10):
            if origin_idx[i] == dest_idx[i] or approx_dist_m(
                origin_idx[i], dest_idx[i]
            ) < min_separation_m:
                dest_idx[i] = rng.choice(len(sections), p=dest_probs)
            else:
                break

    data = {
        "person_id": np.arange(1, n_agents + 1, dtype=int),
        "origin_section_id": ids[origin_idx],
        "origin_lon": lons[origin_idx],
        "origin_lat": lats[origin_idx],
        "origin_arrondissement": arrs[origin_idx],
        "dest_section_id": ids[dest_idx],
        "dest_lon": lons[dest_idx],
        "dest_lat": lats[dest_idx],
        "dest_arrondissement": arrs[dest_idx],
    }

    return pd.DataFrame(data)


# -----------------------------
# XML WRITER FOR MATSim PLANS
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
    dest_type: str = "visit",      # matches your config scoring
    base_depart_time_sec: int = 8 * 3600,  # 08:00
    depart_time_jitter_sec: int = 3600,    # ±1h
    dest_duration_sec: int = 3600,         # 1h "visit"
    seed: int = 42,
):
    """
    Write MATSim population XML directly from the agents DataFrame.
    Creates a simple home–leg–visit–leg–home day.
    Coordinates are in WGS84 (lon/lat) to match config global.coordinateSystem=WGS84.
    """
    rng = np.random.default_rng(seed)

    with open(xml_path, "w", encoding="utf-8") as f:
        # Header + DOCTYPE + root
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">\n')
        f.write("<population>\n")

        for _, row in agents_df.iterrows():
            pid = str(row["person_id"])

            # Departure time with jitter
            jitter = int(rng.integers(-depart_time_jitter_sec, depart_time_jitter_sec + 1))
            depart_time = base_depart_time_sec + jitter
            end_home1_time = seconds_to_hhmmss(depart_time)

            # Approx schedule:
            # home1 (end at depart_time) -> leg -> visit (stay dest_duration) -> leg -> home2
            arrive_visit_time = depart_time + 15 * 60          # assume 15min travel (rough)
            end_visit_time = arrive_visit_time + dest_duration_sec
            end_visit_time_str = seconds_to_hhmmss(end_visit_time)
            arrive_home2_time = end_visit_time + 15 * 60
            arrive_home2_time_str = seconds_to_hhmmss(arrive_home2_time)

            ox = row["origin_lon"]
            oy = row["origin_lat"]
            dx = row["dest_lon"]
            dy = row["dest_lat"]

            # All coordinates are WGS84; your config uses WGS84 as coordinateSystem
            f.write(f'  <person id="{pid}">\n')
            f.write('    <plan selected="yes">\n')

            # home (origin)
            f.write(
                f'      <activity type="{home_type}" x="{ox}" y="{oy}" end_time="{end_home1_time}"/>\n'
            )
            f.write(f'      <leg mode="{mode}"/>\n')

            # visit (destination)
            f.write(
                f'      <activity type="{dest_type}" x="{dx}" y="{dy}" end_time="{end_visit_time_str}"/>\n'
            )
            f.write(f'      <leg mode="{mode}"/>\n')

            # home again (back to origin, stays there)
            f.write(
                f'      <activity type="{home_type}" x="{ox}" y="{oy}" start_time="{arrive_home2_time_str}"/>\n'
            )

            f.write('    </plan>\n')
            f.write('  </person>\n')

        f.write("</population>\n")

    print(f"✅ MATSim population written to: {xml_path}")


# -----------------------------
# EXAMPLE USAGE (MAIN)
# -----------------------------
if __name__ == "__main__":
    # Paths to your CSVs
    SECTIONS_CSV = "../SectionGraphParis.csv"
    COUNTERS_CSV = "../SectionStatsParis2024Monthly.csv"

    # OPTIONAL: restrict to shrunk network via mapping if needed
    # mapping_df = pd.read_csv("network_section_mapping.csv")
    # allowed_section_ids = set(mapping_df["section_id"].unique())
    allowed_section_ids = None

    print("Building section table...")
    sections_table = build_section_table(
        sections_csv=SECTIONS_CSV,
        counters_csv=COUNTERS_CSV,
        le_marais_only=True,     # Focus on 1er–4e
        allowed_section_ids=allowed_section_ids,
        min_length_m=15.0,
    )

    print("Generating OD pairs...")
    agents_df = generate_od_pairs(
        sections=sections_table,
        n_agents=5000,           # number of MATSim agents
        min_separation_m=120.0,
        seed=123,
    )

    # Optional: save CSV for inspection
    agents_df.to_csv("generated_agents_locations.csv", index=False)
    print("Saved generated_agents_locations.csv")

    # Write MATSim population XML (config points to population_cyclists.xml)
    XML_PATH = "population_cyclists.xml"
    write_population_xml(
        agents_df=agents_df,
        xml_path=XML_PATH,
        mode="bike",
        home_type="home",
        dest_type="visit",       # matches <activityType value="visit" /> in your config
        base_depart_time_sec=8 * 3600,
        depart_time_jitter_sec=3600,
        dest_duration_sec=3600,
        seed=42,
    )