#!/usr/bin/env python3
"""
Visualize Geovelo sections on an interactive map
Create an HTML map showing Paris bicycle infrastructure
"""

import pandas as pd
import folium
import re

def parse_linestring(linestring_str):
    """Parse LINESTRING from CSV to coordinates"""
    try:
        # Extract coordinates from LINESTRING (2.3415 48.8675, 2.3414 48.8675, ...)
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

def create_geovelo_map(csv_file='SectionGraphParis.csv', stats_file='SectionStatsParis2024Monthly.csv', output_html='paris_geovelo_map.html', max_sections=500, arrondissements=None):
    """Create interactive map of Geovelo sections with traffic data"""

    print(f"Loading geometry data from {csv_file}...")
    df_geom = pd.read_csv(csv_file)
    print(f"Loaded {len(df_geom)} geometry sections")

    print(f"Loading traffic data from {stats_file}...")
    df_stats = pd.read_csv(stats_file)
    print(f"Loaded {len(df_stats)} traffic records")

    # Aggregate monthly traffic data to yearly averages
    print("Aggregating traffic data...")
    traffic_agg = df_stats.groupby('section_id').agg({
        'onward_frequency': 'mean',
        'backward_frequency': 'mean'
    }).reset_index()

    # Calculate total traffic
    traffic_agg['total_frequency'] = traffic_agg['onward_frequency'] + traffic_agg['backward_frequency']
    print(f"Aggregated to {len(traffic_agg)} sections with traffic data")

    # Merge geometry and traffic data
    print("Merging geometry and traffic data...")
    df = pd.merge(df_geom, traffic_agg, left_on='id', right_on='section_id', how='left')
    print(f"After merge: {len(df)} sections ({df['total_frequency'].notna().sum()} with traffic data)")

    # Filter by arrondissements if specified
    if arrondissements:
        original_count = len(df)
        df = df[df['city_name'].isin(arrondissements)]
        print(f"Filtered to {len(df)} sections in {arrondissements} (from {original_count})")

    # Limit final count if specified
    if max_sections and len(df) > max_sections:
        df = df.head(max_sections)
        print(f"Limited to first {max_sections} sections")

    print(f"Final map will show {len(df)} sections")

    # Create map centered on Paris
    m = folium.Map(
        location=[48.8566, 2.3522],  # Center of Paris
        zoom_start=13,
        tiles='OpenStreetMap'
    )

    # Color mapping for cyclability
    def get_color(cyclability):
        if pd.isna(cyclability):
            return 'gray'     # Unknown/No data
        elif cyclability <= 2:
            return 'red'      # Poor infrastructure
        elif cyclability <= 3:
            return 'orange'   # Medium infrastructure
        else:
            return 'green'    # Good infrastructure

    # Weight mapping for traffic (line thickness) - More pronounced differences
    def get_weight(traffic):
        if pd.isna(traffic) or traffic <= 5:
            return 1   # Very low traffic (<5 cyclists)
        elif traffic <= 20:
            return 2   # Low traffic (5-20 cyclists)
        elif traffic <= 50:
            return 3   # Low-medium traffic (20-50 cyclists)
        elif traffic <= 100:
            return 4   # Medium traffic (50-100 cyclists)
        elif traffic <= 200:
            return 5   # Medium-high traffic (100-200 cyclists)
        elif traffic <= 500:
            return 6   # High traffic (200-500 cyclists)
        elif traffic <= 1000:
            return 8   # Very high traffic (500-1000 cyclists)
        else:
            return 10  # Extremely high traffic (>1000 cyclists)

    # Add sections to map
    added_count = 0
    for idx, row in df.iterrows():
        try:
            coords = parse_linestring(row['geometry'])

            if not coords:
                continue

            # Get infrastructure quality and traffic
            cyclability = row.get('cyclability_left', 3)  # Default to 3 if missing
            traffic = row.get('total_frequency', 0)  # Total daily traffic

            color = get_color(cyclability)
            weight = get_weight(traffic)

            # Create popup with info
            if not pd.isna(traffic):
                if traffic < 5:
                    traffic_level = "Very Low"
                elif traffic < 20:
                    traffic_level = "Low"
                elif traffic < 50:
                    traffic_level = "Low-Medium"
                elif traffic < 100:
                    traffic_level = "Medium"
                elif traffic < 200:
                    traffic_level = "Medium-High"
                elif traffic < 500:
                    traffic_level = "High"
                elif traffic < 1000:
                    traffic_level = "Very High"
                else:
                    traffic_level = "Extremely High"
                traffic_info = f"Total daily traffic: {traffic:.0f} cyclists ({traffic_level})"
            else:
                traffic_info = "No traffic data"
            popup_text = f"""
            <b>{row.get('way_name', 'Unknown Street')}</b><br>
            Arrondissement: {row.get('city_name', 'Unknown')}<br>
            <b>🚴 {traffic_info}</b><br>
            Infrastructure: {cyclability}/5<br>
            Length: {row.get('section_length', 0):.0f}m<br>
            Road Type: {row.get('road_type', 'unknown')}
            """

            # Add polyline to map (weight based on traffic volume)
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
                bottom: 50px; left: 50px; width: 250px; height: 140px;
                background-color: white; border:2px solid grey; z-index:9999;
                font-size:14px; padding: 10px">
    <p><b>Cycling Infrastructure</b></p>
    <p><span style="color:gray;">⬜ Gray:</span> Unknown/No data</p>
    <p><span style="color:red;">🔴 Red:</span> Poor (≤2/5)</p>
    <p><span style="color:orange;">🟠 Orange:</span> Medium (3/5)</p>
    <p><span style="color:green;">🟢 Green:</span> Good (≥4/5)</p>
    <br>
    <p><b>Traffic Volume (line thickness)</b></p>
    <p>Very thin: &lt;5 | Thin: 5-20 | Medium: 50-100 | Thick: 200-500 | Very thick: &gt;1000</p>
    </div>
    '''

    m.get_root().html.add_child(folium.Element(legend_html))

    # Save map
    m.save(output_html)
    print(f"\n✅ Map saved: {output_html}")
    print("📁 Open file in browser!")
    print("\n📊 Statistics:")
    print(f"   - Bike sections: {added_count}")
    if max_sections:
        print(f"   - Coverage: {(added_count/max_sections*100):.1f}% of sample")
    else:
        print(f"   - Showing all available data")

    # Show some statistics
    if len(df) > 0:
        print("\n🏙️  Arrondissement distribution:")
        arr_counts = df['city_name'].value_counts().head(5)
        for arr, count in arr_counts.items():
            print(f"   - {arr}: {count} sections")

        # Traffic statistics
        traffic_data = df['total_frequency'].dropna()
        if len(traffic_data) > 0:
            print("\n🚴 Traffic Statistics:")
            print(f"   - Average {traffic_data.mean():.0f} cyclists/section/day")
            print(f"   - Maximum {traffic_data.max():.0f} cyclists/section/day")
            print(f"   - {len(traffic_data)}/{len(df)} sections with traffic data")

if __name__ == '__main__':
    # Asenna tarvittaessa: pip install folium pandas

    # Luo kartta Le Marais -alueesta (1er, 2e, 3e, 4e arrondissementit)
    le_marias_arrondissements = [
        "1er Arrondissement",
        "2e Arrondissement",
        "3e Arrondissement",
        "4e Arrondissement"
    ]

    # Vaihtoehto 1: Kaikki Le Marais data (13437 sectionia - tekee kartasta suuren!)
    # create_geovelo_map(
    #     csv_file='SectionGraphParis.csv',
    #     output_html='paris_le_marias_full.html',
    #     max_sections=None,  # Ei rajoitusta
    #     arrondissements=le_marias_arrondissements
    # )

    # Option 1: All Le Marais data (13,437 sections) - CURRENT
    create_geovelo_map(
        csv_file='SectionGraphParis.csv',
        stats_file='SectionStatsParis2024Monthly.csv',
        output_html='paris_le_marias_full_traffic.html',
        max_sections=None,  # All sections
        arrondissements=le_marias_arrondissements
    )

    # Option 2: All Paris data (172,575 sections) - TOO BIG!
    # create_geovelo_map(
    #     csv_file='SectionGraphParis.csv',
    #     stats_file='SectionStatsParis2024Monthly.csv',
    #     output_html='paris_all_traffic.html',
    #     max_sections=None,
    #     arrondissements=None  # All arrondissements
    # )
