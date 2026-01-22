#!/usr/bin/env python3
"""
Add MATSim simulation results layer to extended network map.
Shows section volumes from simulation in green color scale (same as comparison_map).
"""
import pandas as pd
import folium
from pathlib import Path
import webbrowser
import math
import gzip

ROOT = Path(__file__).resolve().parent

# Input files
MATSIM_LINKS = ROOT / "output_extended" / "output_links.csv.gz"
MATSIM_EVENTS = ROOT / "output_extended" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
SECTION_MAPPING = ROOT / "network_sectiongraph_extended_section_mapping.csv"
MAP_FILE = ROOT / "extended_network_map_with_od.html"

# Target arrondissements for extended network
TARGET_ARR = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement",
    "5e Arrondissement", "6e Arrondissement", "7e Arrondissement", "8e Arrondissement",
    "9e Arrondissement", "10e Arrondissement", "11e Arrondissement", "12e Arrondissement"
}

def get_green_color_for_volume(volume, max_volume):
    """Get color based on volume. Red if volume is 0 or very small, green scale otherwise."""
    # Treat very small volumes (< 0.01) as effectively zero
    if volume is None or pd.isna(volume) or volume < 0.01:
        return '#FF0000'  # Red
    
    if max_volume == 0:
        return '#00FF00'  # Bright green
    
    # Logarithmic normalization
    normalized = math.log1p(volume) / math.log1p(max_volume)
    
    # Green scale: light green (low) -> dark green (high)
    if normalized < 0.33:
        return '#00FF00'  # Bright green
    elif normalized < 0.66:
        return '#00CC00'  # Medium green
    elif normalized < 1.0:
        return '#009900'  # Dark green
    else:
        return '#004d00'  # Very dark green

def parse_linestring(geom_str):
    """Parse LINESTRING geometry to list of [lat, lon] tuples for Folium."""
    if not geom_str or geom_str == 'nan' or pd.isna(geom_str):
        return []
    coords_str = str(geom_str).replace("LINESTRING (", "").replace(")", "").strip()
    coords = []
    for pair in coords_str.split(","):
        pair = pair.strip()
        parts = pair.split()
        if len(parts) >= 2:
            try:
                lon = float(parts[0])
                lat = float(parts[1])
                coords.append([lat, lon])
            except (ValueError, IndexError):
                continue
    return coords

def count_trips_from_events(events_file, monthly=False):
    """Count actual trips from events file."""
    try:
        import xml.etree.ElementTree as ET
        trip_count = 0
        with gzip.open(events_file, 'rb') as f:
            context = ET.iterparse(f, events=('start', 'end'))
            for event, elem in context:
                if event == 'end' and elem.tag == 'event':
                    event_type = elem.get('type')
                    # Count ActivityEnd events at origin (start of trip)
                    if event_type == 'ActivityEnd':
                        act_type = elem.get('actType')
                        if act_type == 'origin':
                            trip_count += 1
                    elem.clear()
        
        if monthly:
            return trip_count * 30  # Convert daily to monthly
        return trip_count
    except Exception as e:
        print(f"Warning: Could not count trips from events: {e}")
        # Fallback: use number of agents (10,000) as trip count
        fallback = 10000
        if monthly:
            fallback *= 30
        return fallback

def load_matsim_data():
    """Load MATSim link volumes, convert to trip volumes, and map to sections."""
    print("Loading MATSim simulation data...")
    
    # Load section graph for geometry
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    
    # Load MATSim link volumes
    print(f"  Loading link volumes from: {MATSIM_LINKS}")
    matsim = pd.read_csv(MATSIM_LINKS, sep=',')
    vol_col = next((c for c in ["vol_bike", "vol", "volume", "count"] if c in matsim.columns), None)
    if vol_col is None:
        raise RuntimeError(f"No volume column in {MATSIM_LINKS}")
    matsim = matsim.rename(columns={vol_col: 'volume'})
    matsim['volume'] = pd.to_numeric(matsim['volume'], errors='coerce').fillna(0.0)
    
    # Count actual trips from events
    print(f"  Counting trips from events: {MATSIM_EVENTS}")
    trips_per_day = count_trips_from_events(MATSIM_EVENTS, monthly=False)
    trips_per_month = count_trips_from_events(MATSIM_EVENTS, monthly=True)
    
    # Calculate average links per trip
    total_link_volumes = matsim['volume'].sum()
    avg_links_per_trip = total_link_volumes / trips_per_day if trips_per_day > 0 else 43.6
    
    print(f"  Actual trips (daily): {trips_per_day:,}")
    print(f"  Actual trips (monthly): {trips_per_month:,}")
    print(f"  Average links per trip: {avg_links_per_trip:.2f}")
    
    # Load section mapping
    print(f"  Loading section mapping: {SECTION_MAPPING}")
    mapping = pd.read_csv(SECTION_MAPPING)
    mapping = mapping.rename(columns={'link_id': 'link', 'section_id': 'section_id'})
    mapping['section_id'] = mapping['section_id'].astype(str)
    mapping['link'] = mapping['link'].astype(str)
    
    print(f"  Mapping contains {len(mapping)} link-section pairs")
    print(f"  Unique links in mapping: {mapping['link'].nunique()}")
    print(f"  Unique sections in mapping: {mapping['section_id'].nunique()}")
    
    # Get sections in network
    sections_in_network = set(mapping['section_id'].astype(str))
    
    # Filter sections to only those in network
    filtered_sections_in_network = filtered_sections[
        filtered_sections['id'].astype(str).isin(sections_in_network)
    ].copy()
    
    # Diagnose: Check which links have traffic but are not in mapping
    matsim['link'] = matsim['link'].astype(str)
    links_with_traffic = set(matsim[matsim['volume'] > 0]['link'])
    links_in_mapping = set(mapping['link'])
    links_with_traffic_not_in_mapping = links_with_traffic - links_in_mapping
    
    print(f"\n  DIAGNOSTICS:")
    print(f"    Links with traffic: {len(links_with_traffic)}")
    print(f"    Links in mapping: {len(links_in_mapping)}")
    print(f"    Links with traffic NOT in mapping: {len(links_with_traffic_not_in_mapping)}")
    if len(links_with_traffic_not_in_mapping) > 0:
        print(f"    Example links not in mapping: {list(links_with_traffic_not_in_mapping)[:5]}")
        # Calculate total volume lost
        lost_volume = matsim[matsim['link'].isin(links_with_traffic_not_in_mapping)]['volume'].sum()
        print(f"    Total volume lost (links not in mapping): {lost_volume:,.0f}")
    
    # Merge and aggregate by section
    # Use SUM and divide by count of links WITH TRAFFIC (volume > 0) to get correct volume per section
    # This handles cases where sections have multiple links (forward + reverse, or multiple segments)
    # but only some links are actually used
    matsim_with_sections = matsim.merge(mapping, on='link', how='inner')
    
    # Sum volumes per section
    matsim_per_section = matsim_with_sections.groupby('section_id')['volume'].sum().reset_index()
    matsim_per_section['section_id'] = matsim_per_section['section_id'].astype(str)
    
    # Count how many links each section has WITH TRAFFIC (volume > 0)
    # This is the correct count to use for division, as we only want to divide by links that are actually used
    links_with_traffic_per_section = matsim_with_sections[matsim_with_sections['volume'] > 0].groupby('section_id')['link'].count().reset_index()
    links_with_traffic_per_section.columns = ['section_id', 'link_count_with_traffic']
    links_with_traffic_per_section['section_id'] = links_with_traffic_per_section['section_id'].astype(str)
    
    # Merge and divide by link count (only links with traffic)
    matsim_per_section = matsim_per_section.merge(links_with_traffic_per_section, on='section_id', how='left')
    matsim_per_section['link_count_with_traffic'] = matsim_per_section['link_count_with_traffic'].fillna(1)  # Fallback if no traffic
    matsim_per_section['volume'] = matsim_per_section['volume'] / matsim_per_section['link_count_with_traffic']
    
    # Drop link_count column (no longer needed)
    matsim_per_section = matsim_per_section[['section_id', 'volume']]
    
    # Also count total links per section for diagnostics
    links_per_section = mapping.groupby('section_id')['link'].count().reset_index()
    links_per_section.columns = ['section_id', 'link_count_total']
    links_per_section['section_id'] = links_per_section['section_id'].astype(str)
    
    print(f"    Links successfully mapped to sections: {len(matsim_with_sections)}")
    print(f"    Sections with traffic after mapping: {len(matsim_per_section[matsim_per_section['volume'] > 0])}")
    if len(links_per_section) > 0:
        print(f"    Average total links per section: {links_per_section['link_count_total'].mean():.2f}")
        print(f"    Max total links per section: {links_per_section['link_count_total'].max()}")
    if len(links_with_traffic_per_section) > 0:
        print(f"    Average links with traffic per section: {links_with_traffic_per_section['link_count_with_traffic'].mean():.2f}")
        print(f"    Max links with traffic per section: {links_with_traffic_per_section['link_count_with_traffic'].max()}")
    
    # Use sum() / link_count_with_traffic - this gives correct volume per section
    # Keep as daily data (no multiplication by 30)
    # No scaling needed - volumes are already correct (trips per section per day)
    print(f"  Note: Using SUM / link_count_with_traffic to get correct volume per section")
    print(f"  Note: Volumes are in daily trips per section (not monthly)")
    
    # Merge with sections
    matsim_with_geom = filtered_sections_in_network[['id', 'geometry']].merge(
        matsim_per_section[['section_id', 'volume']], 
        left_on='id', 
        right_on='section_id', 
        how='left'
    )
    
    # Fill missing volumes with 0
    matsim_with_geom['volume'] = matsim_with_geom['volume'].fillna(0)
    
    # Diagnose: Check destination nodes
    od_pairs_file = ROOT / "extended_od_pairs.csv"
    if od_pairs_file.exists():
        try:
            od_pairs = pd.read_csv(od_pairs_file)
            dest_nodes = set(od_pairs['dest_node_id'].astype(str))
            
            print(f"\n  DESTINATION DIAGNOSTICS:")
            print(f"    Total destinations: {len(dest_nodes)}")
            
            # Note: To check if destination nodes are in mapped links, we'd need network
            # This is just a placeholder for now
        except Exception as e:
            print(f"    Could not analyze destinations: {e}")
    
    print(f"\n  FINAL STATISTICS:")
    print(f"    MATSim data loaded: {len(matsim_with_geom)} sections")
    print(f"    Sections with traffic: {(matsim_with_geom['volume'] > 0).sum()}")
    print(f"    Sections without traffic: {(matsim_with_geom['volume'] == 0).sum()}")
    print(f"    Total trips: {matsim_with_geom['volume'].sum():,.0f}")
    
    return matsim_with_geom.rename(columns={'id': 'section_id'})

def add_simulation_layer_to_map(map_file, matsim_data):
    """Add MATSim simulation layer to existing map with OD pairs."""
    print("=" * 60)
    print("Adding MATSim simulation layer to map with OD pairs")
    print("=" * 60)
    
    # Load existing OD pairs if available
    od_pairs_file = ROOT / "extended_od_pairs.csv"
    od_pairs = None
    if od_pairs_file.exists():
        try:
            od_pairs = pd.read_csv(od_pairs_file)
            print(f"Loaded {len(od_pairs)} OD pairs for visualization")
        except Exception as e:
            print(f"Warning: Could not load OD pairs: {e}")
    
    # Calculate center from MATSim data
    all_lats = []
    all_lons = []
    for _, row in matsim_data.iterrows():
        coords = parse_linestring(row['geometry'])
        if coords:
            for coord in coords:
                all_lats.append(coord[0])
                all_lons.append(coord[1])
    
    if all_lats and all_lons:
        center_lat = (min(all_lats) + max(all_lats)) / 2
        center_lon = (min(all_lons) + max(all_lons)) / 2
    else:
        center_lat, center_lon = 48.857073, 2.367382
    
    # Create new map
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles='OpenStreetMap'
    )
    
    # Add OD pairs if available
    if od_pairs is not None and len(od_pairs) > 0:
        print("\nAdding OD pairs...")
        origin_layer = folium.FeatureGroup(name='Origins (Blue)', show=False)
        dest_layer = folium.FeatureGroup(name='Destinations (Black)', show=False)
        
        for idx, row in od_pairs.iterrows():
            folium.CircleMarker(
                location=[row['origin_lat'], row['origin_lon']],
                radius=3,
                popup=folium.Popup(f"Agent {row['agent_id']}<br>Origin", max_width=200),
                color='blue',
                fill=True,
                fillColor='blue',
                fillOpacity=0.6,
                weight=1
            ).add_to(origin_layer)
            
            folium.CircleMarker(
                location=[row['dest_lat'], row['dest_lon']],
                radius=3,
                popup=folium.Popup(f"Agent {row['agent_id']}<br>Destination", max_width=200),
                color='black',
                fill=True,
                fillColor='black',
                fillOpacity=0.6,
                weight=1
            ).add_to(dest_layer)
        
        origin_layer.add_to(m)
        dest_layer.add_to(m)
        print(f"  Added {len(od_pairs)} origin and destination points")
    
    # Add MATSim simulation layer
    print("\nAdding MATSim simulation layer (green scale)...")
    matsim_layer = folium.FeatureGroup(name='MATSim Simulation Results', show=True)
    
    max_volume = matsim_data['volume'].max() if len(matsim_data) > 0 else 1.0
    print(f"  Max volume: {max_volume:,.0f}")
    
    sections_added = 0
    for idx, row in matsim_data.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume(volume, max_volume)
            
            # Format volume for popup: show decimals if < 1, otherwise show as integer
            if volume < 1.0 and volume > 0:
                volume_str = f"{volume:.2f}"
            elif volume >= 1.0:
                volume_str = f"{volume:.1f}"
            else:
                volume_str = "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>MATSim Volume: {volume_str}", max_width=200)
            ).add_to(matsim_layer)
            sections_added += 1
    
    matsim_layer.add_to(m)
    print(f"  Added {sections_added} sections to MATSim layer")
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    # Add legend
    legend_html = '''
    <div style="position: fixed; 
                bottom: 50px; left: 50px; width: 200px; height: auto; 
                background-color: white; z-index:9999; font-size:14px;
                border:2px solid grey; border-radius:5px; padding: 10px">
    <h4>MATSim Simulation</h4>
    <p><i class="fa fa-square" style="color:#FF0000"></i> No traffic</p>
    <p><i class="fa fa-square" style="color:#00FF00"></i> Low traffic</p>
    <p><i class="fa fa-square" style="color:#00CC00"></i> Medium traffic</p>
    <p><i class="fa fa-square" style="color:#009900"></i> High traffic</p>
    <p><i class="fa fa-square" style="color:#004d00"></i> Very high traffic</p>
    </div>
    '''
    m.get_root().html.add_child(folium.Element(legend_html))
    
    # Save map
    output_file = ROOT / "extended_network_map_with_simulation.html"
    print(f"\nSaving map to: {output_file}")
    m.save(str(output_file))
    
    # Open in browser
    file_url = f"file://{output_file.resolve()}"
    print(f"Opening map in browser: {file_url}")
    try:
        webbrowser.open(file_url)
        print("\nMap opened in browser!")
    except Exception as e:
        print(f"\nCould not open browser automatically: {e}")
        print(f"Please open manually: {output_file.resolve()}")
    
    return output_file

def main():
    try:
        # Load MATSim data
        matsim_data = load_matsim_data()
        
        # Add layer to map
        add_simulation_layer_to_map(MAP_FILE, matsim_data)
        
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

