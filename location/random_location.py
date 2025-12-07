import numpy as np
import pandas as pd
from shapely import wkt
from shapely.geometry import LineString


def pick_random_point_on_linestring(linestring: LineString):
    """
    Select a random point ALONG the section geometry.
    Returns (lon, lat).
    """
    if linestring.length == 0:
        # Degenerate linestring → return first coordinate
        x, y = linestring.coords[0]
        return x, y

    # Random distance along the line
    d = np.random.random() * linestring.length

    # Interpolate
    p = linestring.interpolate(d)
    return float(p.x), float(p.y)


def pick_closest_endpoint(linestring: LineString, px, py):
    """
    SNAP the random point to the nearest endpoint of the section.
    MATSim ONLY knows endpoints, so we must snap to preserve routing.
    """
    (x1, y1) = linestring.coords[0]
    (x2, y2) = linestring.coords[-1]

    # Euclidean distance in lon/lat space (OK for small distances)
    d1 = (px - x1)**2 + (py - y1)**2
    d2 = (px - x2)**2 + (py - y2)**2

    return (x1, y1) if d1 < d2 else (x2, y2)


def generate_random_activity_locs(sections_df, n_agents, seed=123):
    """
    Full pipeline:
    1. Weighted-randomly select sections
    2. Pick a random point along each selected section
    3. SNAP to nearest endpoint so MATSim will accept it
    """

    rng = np.random.default_rng(seed)

    # -------------------------
    # Step 1 — weighted selection of sections
    # -------------------------
    weights = sections_df["origin_weight"].to_numpy()
    probs = weights / weights.sum()

    chosen_index = rng.choice(len(sections_df), size=n_agents, p=probs)

    # -------------------------
    # Step 2 — extract Shapely geometries
    # -------------------------
    geoms = sections_df["geometry"].apply(wkt.loads).values
    ids = sections_df["id"].values
    arrs = sections_df["city_name"].values

    origins_lon = []
    origins_lat = []
    origin_section_ids = []
    origin_arrs = []

    # -------------------------
    # Step 3 — generate random points + snap to endpoints
    # -------------------------
    for idx in chosen_index:
        geom = geoms[idx]

        # random interior point
        px, py = pick_random_point_on_linestring(geom)

        # snap to endpoint
        sx, sy = pick_closest_endpoint(geom, px, py)

        origins_lon.append(sx)
        origins_lat.append(sy)
        origin_section_ids.append(ids[idx])
        origin_arrs.append(arrs[idx])

    # Return as DataFrame
    return pd.DataFrame({
        "section_id": origin_section_ids,
        "lon": origins_lon,
        "lat": origins_lat,
        "arrondissement": origin_arrs
    })


# --------------------------------
# USAGE EXAMPLE
# --------------------------------
if __name__ == "__main__":
    # Example: sections_table produced by your generator
    sections = pd.read_csv("sections_table.csv")  # OR build_section_table(...)

    df = generate_random_activity_locs(sections, n_agents=5000)
    print(df.head())
    df.to_csv("random_origin_locations.csv", index=False)