#!/usr/bin/env python3
"""
map_matsim.py

Visualize MATSim simulation results on a map.

Assumptions:
- network.xml is in EPSG:2154 (Lambert-93), consistent with generate_map.py
- population_cyclists.xml + config use coordinateSystem="EPSG:2154"
- MATSim produced output/output_links.csv.gz with link volumes (bike)

This script:
- loads SectionGraphParis.csv as a grey background (WGS84)
- loads network.xml (EPSG:2154) and output_links.csv.gz
- reconstructs each link geometry from its from/to nodes
- reprojects link endpoints back to WGS84
- draws links with green lines whose thickness reflects traffic volume
"""

import pandas as pd
import folium
import xml.etree.ElementTree as ET
from pyproj import Transformer

# -----------------------------
# CONFIG
# -----------------------------

SECTION_GRAPH_FILE = "SectionGraphParis.csv"
NETWORK_FILE = "./scenarios/paris_small/network.xml"
LINKS_STATS_FILE = "output/output_links.csv.gz"
OUTPUT_HTML = "simulation_map.html"

# Background: Le Marais only
LE_MARAIS_ARR = [
    "1er Arrondissement",
    "2e Arrondissement",
    "3e Arrondissement",
    "4e Arrondissement",
]

# CRS
CRS_NET = "EPSG:2154"   # network + population
CRS_MAP = "EPSG:4326"   # WGS84 for Folium

# 2154 → 4326
TRANSFORMER_TO_WGS84 = Transformer.from_crs(CRS_NET, CRS_MAP, always_xy=True)


# -----------------------------
# HELPERS
# -----------------------------

def parse_linestring_wkt(linestring_str):
    """
    Parse WKT LINESTRING like 'LINESTRING (2.34 48.86, 2.35 48.87, ...)'
    and return a list of [lat, lon] pairs for Folium (WGS84).

    Used only for the background (SectionGraphParis), which is in WGS84.
    """
    try:
        if not isinstance(linestring_str, str):
            return []
        s = (
            linestring_str
            .replace("LINESTRING (", "")
            .replace("LINESTRING(", "")
            .replace(")", "")
            .strip()
        )
        coords = []
        for pair in s.split(","):
            pair = pair.strip()
            if not pair:
                continue
            parts = pair.split()
            if len(parts) < 2:
                continue
            lon = float(parts[0])
            lat = float(parts[1])
            coords.append([lat, lon])  # Folium expects [lat, lon]
        return coords
    except Exception:
        return []


def load_background_sections(geom_file, arrondissements):
    """
    Load SectionGraphParis.csv and filter to selected arrondissements
    (Le Marais) – WGS84 geometries for a grey background.
    """
    print(f"Loading geometry data from {geom_file}...")
    df = pd.read_csv(geom_file)
    print(f"Loaded {len(df)} geometry sections total")

    df = df[df["city_name"].isin(arrondissements)].copy()
    print(f"Filtered to {len(df)} sections in {arrondissements}")

    return df


def load_network(network_file):
    """
    Parse MATSim network.xml (EPSG:2154).

    Returns:
      nodes: dict[node_id] = (x, y)  in EPSG:2154
      links: dict[link_id] = {
          "from": from_node_id,
          "to": to_node_id,
          "length": length (float)
      }
    """
    print(f"Loading MATSim network from {network_file}...")
    tree = ET.parse(network_file)
    root = tree.getroot()

    nodes = {}
    links = {}

    # The XML usually has <nodes> and <links> children
    for child in root:
        if child.tag == "nodes":
            for n in child.findall("node"):
                nid = n.get("id")
                x = float(n.get("x"))
                y = float(n.get("y"))
                nodes[nid] = (x, y)
        elif child.tag == "links":
            for l in child.findall("link"):
                lid = l.get("id")
                from_id = l.get("from")
                to_id = l.get("to")
                length = float(l.get("length", "1.0"))
                links[lid] = {
                    "from": from_id,
                    "to": to_id,
                    "length": length,
                }

    print(f"Loaded {len(nodes)} nodes and {len(links)} links from network")
    return nodes, links


def load_matsim_links_stats(links_file):
    """
    Load MATSim link statistics from output_links.csv.gz.

    Expects a semicolon-separated CSV with at least a link column:
      - 'link' or 'linkId'
    and some volume column:
      - 'vol_bike', 'vol', or 'volume_xxx'

    Returns a DataFrame with columns:
      - link_id
      - volume
    """
    print(f"Loading MATSim link statistics from {links_file}...")
    df = pd.read_csv(links_file, compression="gzip", sep=";", on_bad_lines="skip")

    # Identify link id column
    link_col = None
    for cand in ["link", "linkId", "link_id"]:
        if cand in df.columns:
            link_col = cand
            break
    if link_col is None:
        raise ValueError("No link id column ('link', 'linkId') found in link stats file.")

    # Identify volume column
    vol_col = None
    # Prefer bike volumes if present
    for cand in ["vol_bike", "volume_bike", "bikeVolume"]:
        if cand in df.columns:
            vol_col = cand
            break
    if vol_col is None:
        # Fall back to a generic 'vol' or anything starting with 'volume'
        for cand in ["vol", "volume", "totalVolume"]:
            if cand in df.columns:
                vol_col = cand
                break
    if vol_col is None:
        # Last resort: first numeric column after the link id
        numeric_cols = df.select_dtypes(include="number").columns.tolist()
        if numeric_cols:
            vol_col = numeric_cols[0]
        else:
            raise ValueError("No volume column found in link stats file.")

    print(f"Using link column '{link_col}' and volume column '{vol_col}'")

    out = df[[link_col, vol_col]].copy()
    out = out.rename(columns={link_col: "link_id", vol_col: "volume"})
    out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0)
    out = out[out["volume"] > 0]  # keep only links with positive volume

    print(f"Loaded {len(out)} links with traffic > 0")
    return out


# -----------------------------
# MAP CREATION
# -----------------------------

def create_matsim_map(
    geom_file=SECTION_GRAPH_FILE,
    network_file=NETWORK_FILE,
    links_file=LINKS_STATS_FILE,
    output_html=OUTPUT_HTML,
    arrondissements=LE_MARAIS_ARR,
):
    """
    Create interactive map of MATSim simulation results.
    """

    # 1) Background: SectionGraphParis (Le Marais, WGS84)
    df_geom = load_background_sections(geom_file, arrondissements)

    # 2) MATSim network (EPSG:2154) and link stats
    nodes, links = load_network(network_file)
    df_links_stats = load_matsim_links_stats(links_file)

    # 3) Create Folium map centered on Paris
    m = folium.Map(
        location=[48.8566, 2.3522],  # Center of Paris
        zoom_start=13,
        tiles="OpenStreetMap",
    )

    # ---- Background layer: streets ----
    print("Adding background street segments (grey)...")
    bg_count = 0
    for _, row in df_geom.iterrows():
        coords = parse_linestring_wkt(row.get("geometry", ""))
        if not coords:
            continue

        folium.PolyLine(
            coords,
            color="#cccccc",  # light grey
            weight=1,
            opacity=0.4,
        ).add_to(m)
        bg_count += 1

    print(f"Added {bg_count} background segments")

    # ---- Traffic layer: MATSim links ----
    print("Adding MATSim traffic links (green)...")

    def get_weight(volume):
        if volume < 5:
            return 1
        elif volume < 20:
            return 3
        elif volume < 50:
            return 5
        elif volume < 100:
            return 7
        else:
            return 10

    traffic_count = 0
    total_trips = 0

    for _, row in df_links_stats.iterrows():
        link_id = str(row["link_id"])
        vol = float(row["volume"])

        if link_id not in links:
            # stats for links outside our Le Marais network subset
            continue

        link_info = links[link_id]
        from_id = link_info["from"]
        to_id = link_info["to"]

        if from_id not in nodes or to_id not in nodes:
            continue

        x1, y1 = nodes[from_id]  # EPSG:2154
        x2, y2 = nodes[to_id]    # EPSG:2154

        # Project back to WGS84 for Folium
        lon1, lat1 = TRANSFORMER_TO_WGS84.transform(x1, y1)
        lon2, lat2 = TRANSFORMER_TO_WGS84.transform(x2, y2)

        coords = [[lat1, lon1], [lat2, lon2]]
        weight = get_weight(vol)

        popup_text = f"""
        <b>Link ID:</b> {link_id}<br>
        <b>🚴 Simulated traffic:</b> {int(vol)} trips<br>
        Length: {link_info.get('length', 0):.0f} m
        """

        folium.PolyLine(
            coords,
            color="green",
            weight=weight,
            opacity=0.9,
            popup=folium.Popup(popup_text, max_width=250),
        ).add_to(m)

        traffic_count += 1
        total_trips += vol

    print(f"Added {traffic_count} traffic links to map")

    # ---- Legend ----
    legend_html = f'''
    <div style="position: fixed;
                bottom: 50px; left: 50px; width: 340px; height: 170px;
                background-color: white; border:2px solid grey; z-index:9999;
                font-size:14px; padding: 10px">
    <p><b>MATSim Simulation Results – Le Marais</b></p>
    <p><span style="color:green;">🟢 Green lines:</span> MATSim bike links with traffic</p>
    <p><span style="color:#cccccc;">⚪ Grey lines:</span> Street background (SectionGraphParis)</p>
    <br>
    <p><b>Traffic Volume (Line Thickness):</b></p>
    <p>Very thin: &lt;5 | Thin: 5–20 | Medium: 20–50 | Thick: 50–100 | Very thick: &gt;100 trips</p>
    <br>
    <p><b>Total bike trips (sum over links): {int(total_trips):,}</b></p>
    </div>
    '''
    m.get_root().html.add_child(folium.Element(legend_html))

    # 4) Save map
    m.save(output_html)
    print(f"\n✅ Map saved to: {output_html}")
    print("📁 Open it in your browser to explore.")

    # 5) Console stats
    print("\n📊 Statistics:")
    print(f"   - Background sections (Le Marais): {bg_count}")
    print(f"   - Traffic links drawn: {traffic_count}")
    print(f"   - Total simulated trips (sum(volume)): {int(total_trips)}")

    if len(df_geom) > 0:
        print("\n🏙️ Arrondissement distribution (background):")
        arr_counts = df_geom["city_name"].value_counts()
        for arr, count in arr_counts.items():
            print(f"   - {arr}: {count} sections")


# -----------------------------
# MAIN
# -----------------------------

if __name__ == "__main__":
    create_matsim_map()