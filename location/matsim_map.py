#!/usr/bin/env python3
"""
Visualize MATSim simulation results on map
Shows simulated bike traffic volumes from agent-based simulation
"""

import pandas as pd
import folium
import gzip
import csv
import xml.etree.ElementTree as ET

def parse_linestring(linestring_str):
    """Parse LINESTRING from CSV to coordinates"""
    try:
        coords_str = linestring_str.replace('LINESTRING (', '').replace(')', '').strip()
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
    """Load and process MATSim link statistics to get traffic per section"""

    print(f"Loading link-to-section mapping from {mapping_file}...")
    mapping_df = pd.read_csv(mapping_file)
    link_to_section = dict(zip(mapping_df['link_id'], mapping_df['section_id']))

    print(f"Processing MATSim link statistics from {links_file}...")

    # Load link statistics
    link_counts = {}
    
    try:
        # CSV uses semicolon delimiter and has all columns in one
        df_links = pd.read_csv(links_file, compression='gzip', sep=';', on_bad_lines='skip')
        
        # Use volume (number of vehicles) as traffic count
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
        # Try reading as single column and parsing manually
        try:
            with gzip.open(links_file, 'rt', encoding='utf-8') as f:
                header = f.readline().strip()
                if 'vol_bike' in header:
                    for line in f:
                        parts = line.strip().split(';')
                        if len(parts) >= 9:  # link;from;to;length;speed;cap;lanes;modes;vol_bike;...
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

    # Convert link counts to section counts
    section_counts = {}
    mapped_links = 0

    for link_id, count in link_counts.items():
        if link_id in link_to_section:
            section_id = link_to_section[link_id]
            section_counts[section_id] = section_counts.get(section_id, 0) + count
            mapped_links += 1

    print(f"Mapped {mapped_links}/{len(link_counts)} links to {len(section_counts)} sections")

    return section_counts

def create_matsim_map(geom_file='SectionGraphParis.csv', links_file='output/output_links.csv.gz',
                     mapping_file='network_section_mapping.csv',
                     output_html='simulation_map.html', max_sections=None,
                     arrondissements=None):
    """Create interactive map of MATSim simulation results"""

    print(f"Loading geometry data from {geom_file}...")
    df_geom = pd.read_csv(geom_file)
    print(f"Loaded {len(df_geom)} geometry sections")

    # Load MATSim traffic data
    section_traffic = load_matsim_traffic(links_file, mapping_file)

    # Add traffic data to geometry dataframe
    df_geom['simulated_traffic'] = df_geom['id'].map(section_traffic).fillna(0)

    # Filter by arrondissements if specified
    if arrondissements:
        original_count = len(df_geom)
        df_geom = df_geom[df_geom['city_name'].isin(arrondissements)]
        print(f"Filtered to {len(df_geom)} sections in {arrondissements} (from {original_count})")

    # Limit final count if specified
    if max_sections and len(df_geom) > max_sections:
        df_geom = df_geom.head(max_sections)
        print(f"Limited to first {max_sections} sections")

    print(f"Final map will show {len(df_geom)} sections")

    # Create map centered on Paris
    m = folium.Map(
        location=[48.8566, 2.3522],  # Center of Paris
        zoom_start=13,
        tiles='OpenStreetMap'
    )

    # Color mapping - all green to show simulated bike routes
    def get_color(cyclability):
        return 'green'    # All sections shown in green (simulated bike routes)

    # Weight mapping for simulated traffic - clear thickness differences
    def get_weight(traffic):
        if traffic < 5:
            return 1   # Very thin (<5 trips)
        elif traffic < 20:
            return 3   # Thin (5-20 trips)
        elif traffic < 50:
            return 5   # Medium (20-50 trips)
        elif traffic < 100:
            return 7   # Thick (50-100 trips)
        else:
            return 10  # Very thick (>100 trips)

    # Add sections to map
    added_count = 0
    for idx, row in df_geom.iterrows():
        try:
            coords = parse_linestring(row['geometry'])

            if not coords:
                continue

            # Get infrastructure quality and traffic
            cyclability = row.get('cyclability_left', 3)
            traffic = row.get('simulated_traffic', 0)

            color = get_color(cyclability)
            weight = get_weight(traffic)

            # Create popup with info
            traffic_info = f"Simulated traffic: {int(traffic)} trips" if traffic > 0 else "No simulated traffic"
            popup_text = f"""
            <b>{row.get('way_name', 'Unknown Street')}</b><br>
            Arrondissement: {row.get('city_name', 'Unknown')}<br>
            <b>🚴 {traffic_info}</b><br>
            Length: {row.get('section_length', 0):.0f}m<br>
            Section ID: {row.get('id', 'unknown')}
            """

            # Add polyline to map
            folium.PolyLine(
                coords,
                color=color,
                weight=weight,
                opacity=0.8,
                popup=folium.Popup(popup_text, max_width=300)
            ).add_to(m)

            added_count += 1

        except Exception as e:
            continue

    print(f"Added {added_count} sections to map")

    # Add legend
    legend_html = '''
    <div style="position: fixed;
                bottom: 50px; left: 50px; width: 300px; height: 140px;
                background-color: white; border:2px solid grey; z-index:9999;
                font-size:14px; padding: 10px">
    <p><b>MATSim Simulation Results</b></p>
    <p><span style="color:green;">🟢 Green:</span> All simulated bike routes</p>
    <br>
    <p><b>Traffic Volume (Line Thickness):</b></p>
    <p>Very thin: &lt;5 trips | Thin: 5-20 trips | Medium: 20-50 trips | Thick: 50-100 trips | Very thick: &gt;100 trips</p>
    <br>
    <p><b>Total bike trips: 11,529</b></p>
    </div>
    '''

    m.get_root().html.add_child(folium.Element(legend_html))

    # Save map
    m.save(output_html)
    print(f"\n✅ MATSim simulation map saved: {output_html}")
    print("📁 Open file in browser!")
    print("\n📊 Statistics:")
    print(f"   - Bike sections: {added_count}")
    print(f"   - Total simulated trips: {sum(section_traffic.values())}")
    print(f"   - Sections with traffic: {len([t for t in df_geom['simulated_traffic'] if t > 0])}")

    # Show some statistics
    if len(df_geom) > 0:
        print("\n🏙️  Arrondissement distribution:")
        arr_counts = df_geom['city_name'].value_counts().head(5)
        for arr, count in arr_counts.items():
            print(f"   - {arr}: {count} sections")

if __name__ == '__main__':
    # Create map for Le Marais area with MATSim simulation results
    le_marias_arrondissements = [
        "1er Arrondissement",
        "2e Arrondissement",
        "3e Arrondissement",
        "4e Arrondissement"
    ]

    create_matsim_map(
        geom_file='SectionGraphParis.csv',
        links_file='output/output_links.csv.gz',
        mapping_file='network_section_mapping.csv',
        output_html='simulation_map.html',
        max_sections=None,
        arrondissements=le_marias_arrondissements
    )