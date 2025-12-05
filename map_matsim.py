#!/usr/bin/env python3
"""
Visualize MATSim bike simulation results on a map with:
- Cyclability / infrastructure quality layer
- Simulated traffic heatmap layer
"""

import pandas as pd
import folium
import gzip

def parse_linestring(linestring_str):
    """Parse LINESTRING from CSV to [lat, lon] coordinates for Folium."""
    try:
        coords_str = (
            linestring_str
            .replace('LINESTRING (', '')
            .replace('LINESTRING(', '')
            .replace(')', '')
            .strip()
        )
        coords = []
        for coord_pair in coords_str.split(','):
            coord_pair = coord_pair.strip()
            if coord_pair:
                parts = coord_pair.split()
                if len(parts) >= 2:
                    lon = float(parts[0])
                    lat = float(parts[1])
                    coords.append([lat, lon])  # Folium expects [lat, lon]
        return coords
    except Exception as e:
        print(f"Error parsing geometry: {e}")
        return []

def load_matsim_traffic(links_file, mapping_file):
    """
    Load MATSim link statistics and map them to section IDs.

    links_file: output_links.csv.gz from MATSim
    mapping_file: CSV with columns [link_id, section_id]
    """
    print(f"Loading link-to-section mapping from {mapping_file}...")
    mapping_df = pd.read_csv(mapping_file)
    link_to_section = dict(zip(mapping_df['link_id'], mapping_df['section_id']))

    print(f"Processing MATSim link statistics from {links_file}...")
    link_counts = {}

    try:
        # Most MATSim link stats use ';' as separator
        df_links = pd.read_csv(links_file, compression='gzip', sep=';', on_bad_lines='skip')

        # Prefer explicit bike column if present
        if 'vol_bike' in df_links.columns:
            for _, row in df_links.iterrows():
                link_id = str(row.get('link', ''))
                volume = row.get('vol_bike', 0)
                if link_id and pd.notna(volume) and volume > 0:
                    link_counts[link_id] = int(volume)
        elif 'vol' in df_links.columns:
            for _, row in df_links.iterrows():
                link_id = str(row.get('link', ''))
                volume = row.get('vol', 0)
                if link_id and pd.notna(volume) and volume > 0:
                    link_counts[link_id] = int(volume)

        print(f"Found {len(link_counts)} links with traffic")

    except Exception as e:
        print(f"Error loading link statistics: {e}")
        print("Trying alternative parsing...")
        try:
            with gzip.open(links_file, 'rt', encoding='utf-8') as f:
                header = f.readline().strip()
                if 'vol_bike' in header:
                    for line in f:
                        parts = line.strip().split(';')
                        if len(parts) >= 9:
                            link_id = parts[0]
                            try:
                                vol_bike = int(float(parts[8])) if parts[8] else 0
                                if vol_bike > 0:
                                    link_counts[link_id] = vol_bike
                            except (ValueError, IndexError):
                                continue
            print(f"Found {len(link_counts)} links with traffic (alternative parsing)")
        except Exception as e2:
            print(f"Alternative parsing also failed: {e2}")
            print("Using empty traffic data")

    # Aggregate link traffic into section traffic
    section_counts = {}
    mapped_links = 0

    for link_id, count in link_counts.items():
        if link_id in link_to_section:
            section_id = link_to_section[link_id]
            section_counts[section_id] = section_counts.get(section_id, 0) + count
            mapped_links += 1

    print(f"Mapped {mapped_links}/{len(link_counts)} links to {len(section_counts)} sections")
    return section_counts

def create_matsim_map(
    geom_file='SectionGraphParis.csv',
    links_file='output/output_links.csv.gz',
    mapping_file='network_section_mapping.csv',
    output_html='simulation_map.html',
    max_sections=None,
    arrondissements=None
):
    """
    Create interactive map with:
      - Layer 1: cyclability / infrastructure quality
      - Layer 2: simulated traffic heatmap
    """

    print(f"Loading geometry data from {geom_file}...")
    df_geom = pd.read_csv(geom_file)
    print(f"Loaded {len(df_geom)} geometry sections")

    # Load simulated traffic
    section_traffic = load_matsim_traffic(links_file, mapping_file)

    # Attach traffic to geometry rows
    df_geom['simulated_traffic'] = df_geom['id'].map(section_traffic).fillna(0)

    # Optional filter by arrondissements
    if arrondissements:
        original_count = len(df_geom)
        df_geom = df_geom[df_geom['city_name'].isin(arrondissements)]
        print(f"Filtered to {len(df_geom)} sections in {arrondissements} (from {original_count})")

    # Optional limit
    if max_sections and len(df_geom) > max_sections:
        df_geom = df_geom.head(max_sections)
        print(f"Limited to first {max_sections} sections")

    print(f"Final map will show {len(df_geom)} sections")

    # Base map
    m = folium.Map(
        location=[48.8566, 2.3522],  # Paris
        zoom_start=13,
        tiles='OpenStreetMap'
    )

    # === Layer 1: Cyclability / Infrastructure quality ===
    fg_quality = folium.FeatureGroup(
        name="Cyclability / Infrastructure quality",
        show=True
    )

    # Assume cyclability scale: 1=very bad, 5=very good
    def get_quality_color(cyclability):
        try:
            c = float(cyclability)
        except Exception:
            c = 3.0
        if c <= 1.5:
            return 'red'         # very poor
        elif c <= 2.5:
            return 'orange'      # poor
        elif c <= 3.5:
            return 'yellow'      # medium
        elif c <= 4.5:
            return 'lightgreen'  # good
        else:
            return 'green'       # very good

    # === Layer 2: Simulated traffic heatmap ===
    fg_traffic = folium.FeatureGroup(
        name="Simulated bike traffic (heatmap)",
        show=True
    )

    def get_traffic_color(traffic):
        """
        Simple traffic heatmap:
          0       -> lightgray
          1–10    -> lightblue
          10–50   -> blue
          50–100  -> orange
          >100    -> red
        """
        t = float(traffic)
        if t <= 0:
            return 'lightgray'
        elif t <= 10:
            return 'lightblue'
        elif t <= 50:
            return 'blue'
        elif t <= 100:
            return 'orange'
        else:
            return 'red'

    def get_traffic_weight(traffic):
        t = float(traffic)
        if t <= 0:
            return 1
        elif t < 5:
            return 2
        elif t < 20:
            return 4
        elif t < 50:
            return 6
        elif t < 100:
            return 8
        else:
            return 10

    added_quality = 0
    added_traffic = 0

    for _, row in df_geom.iterrows():
        try:
            coords = parse_linestring(row['geometry'])
            if not coords:
                continue

            # Cyclability: use left/right if available, else default 3
            c_left = row.get('cyclability_left', None)
            c_right = row.get('cyclability_right', None)
            vals = [v for v in [c_left, c_right] if pd.notna(v)]
            cyclability = sum(vals) / len(vals) if vals else 3.0

            traffic = row.get('simulated_traffic', 0.0)

            # Shared popup info
            traffic_info = (
                f"Simulated traffic: {int(traffic)} trips"
                if traffic > 0
                else "No simulated traffic"
            )
            popup_html = f"""
            <b>{row.get('way_name', 'Unknown Street')}</b><br>
            Arrondissement: {row.get('city_name', 'Unknown')}<br>
            Length: {row.get('section_length', 0):.0f} m<br>
            Section ID: {row.get('id', 'unknown')}<br>
            Cyclability (L/R): {c_left} / {c_right}<br>
            <b>🚴 {traffic_info}</b>
            """

            # --- Layer 1: draw quality line (thin, colored by cyclability) ---
            folium.PolyLine(
                coords,
                color=get_quality_color(cyclability),
                weight=3,
                opacity=0.7,
                popup=folium.Popup(popup_html, max_width=300),
            ).add_to(fg_quality)
            added_quality += 1

            # --- Layer 2: draw traffic line (thicker, colored by traffic) ---
            folium.PolyLine(
                coords,
                color=get_traffic_color(traffic),
                weight=get_traffic_weight(traffic),
                opacity=0.8,
                popup=folium.Popup(popup_html, max_width=300),
            ).add_to(fg_traffic)
            added_traffic += 1

        except Exception:
            # Skip silently if anything weird in this row
            continue

    print(f"Added {added_quality} segments to quality layer")
    print(f"Added {added_traffic} segments to traffic layer")

    # Add layers to the map
    fg_quality.add_to(m)
    fg_traffic.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)

    # Legend for both layers
    total_trips = int(sum(section_traffic.values())) if section_traffic else 0

    legend_html = f'''
    <div style="position: fixed;
                bottom: 50px; left: 50px; width: 340px;
                background-color: white; border:2px solid grey; z-index:9999;
                font-size:13px; padding: 10px">
      <p><b>MATSim Bike Simulation – Les Halles / Paris</b></p>

      <p><b>Layer: Cyclability (quality)</b><br>
      <span style="color:red;">■</span> very poor &nbsp;
      <span style="color:orange;">■</span> poor &nbsp;
      <span style="color:yellow;">■</span> medium &nbsp;
      <span style="color:lightgreen;">■</span> good &nbsp;
      <span style="color:green;">■</span> very good
      </p>

      <p><b>Layer: Simulated traffic (heatmap)</b><br>
      <span style="color:lightgray;">■</span> 0 trips &nbsp;
      <span style="color:lightblue;">■</span> 1–10 &nbsp;
      <span style="color:blue;">■</span> 10–50 &nbsp;
      <span style="color:orange;">■</span> 50–100 &nbsp;
      <span style="color:red;">■</span> &gt;100
      </p>

      <p><b>Total simulated trips (all sections):</b> {total_trips}</p>
    </div>
    '''
    m.get_root().html.add_child(folium.Element(legend_html))

    # Save map
    m.save(output_html)
    print(f"\n✅ Map saved to: {output_html}")
    print("📁 Open it in your browser to explore the layers.")

    # Some basic stats
    if len(df_geom) > 0:
        print("\n🏙️ Arrondissement distribution (in final map):")
        arr_counts = df_geom['city_name'].value_counts().head(5)
        for arr, count in arr_counts.items():
            print(f"   - {arr}: {count} sections")

if __name__ == '__main__':
    # Typical Le Marais / central Paris arrondissements
    le_marais_arr = [
        "1er Arrondissement",
        "2e Arrondissement",
        "3e Arrondissement",
        "4e Arrondissement",
    ]

    create_matsim_map(
        geom_file='SectionGraphParis.csv',
        links_file='output/output_links.csv.gz',
        mapping_file='network_section_mapping.csv',
        output_html='simulation_map.html',
        max_sections=None,
        arrondissements=le_marais_arr
    )