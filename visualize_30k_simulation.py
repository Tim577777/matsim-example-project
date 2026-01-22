#!/usr/bin/env python3
"""
Visualize 30k agent simulation on a map.
Shows section volumes for the 30k simulation using same logic as 20k visualization.
"""
import pandas as pd
import numpy as np
import folium
from pathlib import Path
import webbrowser
import gzip
import xml.etree.ElementTree as ET
from collections import defaultdict

ROOT = Path(__file__).resolve().parent

# Input files
MATSIM_EVENTS_30K = ROOT / "output_extended_30k" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
SECTION_MAPPING = ROOT / "network_sectiongraph_extended_section_mapping.csv"
MAP_FILE = ROOT / "agents_30k_simulation.html"

# Target arrondissements for extended network
TARGET_ARR = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement",
    "5e Arrondissement", "6e Arrondissement", "7e Arrondissement", "8e Arrondissement",
    "9e Arrondissement", "10e Arrondissement", "11e Arrondissement", "12e Arrondissement"
}

def get_green_color_for_volume_percentile(volume, percentile_95, percentile_67, percentile_34):
    """
    Get color based on volume percentile ranking.
    Top 5% (>= p95) = Very dark green
    Top 33% (>= p67) = Dark green
    Top 66% (>= p34) = Medium green
    Top 100% (>= 0) = Light green
    No traffic (0) = Red
    """
    if volume is None or pd.isna(volume) or volume < 0.01:
        return '#FF0000'  # Red - no traffic
    
    # Determine color based on percentile thresholds
    if volume >= percentile_95:
        return '#004d00'  # Very dark green - top 5%
    elif volume >= percentile_67:
        return '#009900'  # Dark green - top 33%
    elif volume >= percentile_34:
        return '#00CC00'  # Medium green - top 66%
    else:
        return '#00FF00'  # Light green - bottom 34%

def parse_linestring(geom_str):
    """Parse LINESTRING geometry to list of [lat, lon] tuples for Folium."""
    if not geom_str or geom_str == 'nan' or pd.isna(geom_str):
        return []
    coords_str = str(geom_str).replace("LINESTRING (", "").replace(")", "").strip()
    if not coords_str:
        return []
    coords = []
    for coord_pair in coords_str.split(","):
        coord_pair = coord_pair.strip()
        parts = coord_pair.split()
        if len(parts) >= 2:
            try:
                lon = float(parts[0])
                lat = float(parts[1])
                coords.append([lat, lon])
            except ValueError:
                continue
    return coords

def calculate_section_volumes_from_events(events_file, section_mapping_file):
    """
    Calculate section volumes by counting unique agents per section from events file.
    
    Args:
        events_file: Path to MATSim events XML file
        section_mapping_file: Path to section mapping CSV (link_id -> section_id)
    
    Returns:
        Dictionary mapping section_id -> volume (number of unique agents)
    """
    print("  Calculating section volumes from events file...")
    
    # Load section mapping
    mapping = pd.read_csv(section_mapping_file)
    mapping['section_id'] = mapping['section_id'].astype(str)
    mapping['link_id'] = mapping['link_id'].astype(str)
    link_to_section = dict(zip(mapping['link_id'], mapping['section_id']))
    
    # Track unique agents per section
    section_agents = defaultdict(set)  # section_id -> set of agent_ids
    
    # Read events file
    event_count = 0
    link_enter_count = 0
    try:
        with gzip.open(events_file, 'rb') as f:
            for event, elem in ET.iterparse(f, events=('end',)):
                event_count += 1
                if event_count % 100000 == 0:
                    print(f"    Processed {event_count:,} events, found {link_enter_count:,} 'entered link' events...")
                
                if elem.tag == 'event' and elem.get('type') == 'entered link':
                    link_enter_count += 1
                    vehicle_id = elem.get('vehicle')
                    link_id = elem.get('link')
                    
                    # Extract person_id from vehicle_id (e.g., "agent_9999_bike" -> "agent_9999")
                    person_id = None
                    if vehicle_id:
                        # Remove "_bike" suffix if present
                        person_id = vehicle_id.replace('_bike', '')
                    
                    if person_id and link_id:
                        # Map link to section
                        if link_id in link_to_section:
                            section_id = link_to_section[link_id]
                            section_agents[section_id].add(person_id)
                
                elem.clear()
    except Exception as e:
        print(f"  Warning: Error reading events file: {e}")
        return {}
    
    print(f"  Processed {event_count:,} events, found {link_enter_count:,} 'entered link' events")
    
    # Calculate volumes: number of unique agents per section
    section_volumes = {
        section_id: len(agents) 
        for section_id, agents in section_agents.items()
    }
    
    print(f"  Found {len(section_volumes)} sections with traffic")
    print(f"  Total unique agent visits: {sum(section_volumes.values()):,}")
    
    return section_volumes

def load_matsim_data_30k(matsim_events_file):
    """Load and process MATSim 30k simulation data."""
    print(f"Loading MATSim 30k data from events: {matsim_events_file}")
    
    # Calculate section volumes from events (unique agents per section)
    section_volumes = calculate_section_volumes_from_events(matsim_events_file, SECTION_MAPPING)
    
    # Convert to DataFrame
    if section_volumes:
        matsim_per_section = pd.DataFrame([
            {'section_id': str(sid), 'volume': vol}
            for sid, vol in section_volumes.items()
        ])
        
        # Convert daily volumes to monthly volumes (multiply by 30) to match Geovelo data
        matsim_per_section['volume'] = matsim_per_section['volume'] * 30.0
    else:
        # No events found, create empty DataFrame
        matsim_per_section = pd.DataFrame(columns=['section_id', 'volume'])
    
    # Load section mapping to get sections in network
    mapping = pd.read_csv(SECTION_MAPPING)
    mapping['section_id'] = mapping['section_id'].astype(str)
    sections_in_network = set(mapping['section_id'].astype(str))
    
    # Load section graph
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    
    # Filter to only sections in network
    filtered_sections_in_network = filtered_sections[
        filtered_sections['id'].astype(str).isin(sections_in_network)
    ].copy()
    
    # Merge with sections
    matsim_with_geom = filtered_sections_in_network[['id', 'geometry']].merge(
        matsim_per_section[['section_id', 'volume']], 
        left_on='id', 
        right_on='section_id', 
        how='left'
    )
    
    # Fill missing volumes with 0
    matsim_with_geom['volume'] = matsim_with_geom['volume'].fillna(0)
    
    print(f"  Sections with traffic: {(matsim_with_geom['volume'] > 0).sum()}")
    print(f"  Total trips (monthly): {matsim_with_geom['volume'].sum():,.0f}")
    
    return matsim_with_geom.rename(columns={'id': 'section_id'})

def create_map():
    """Create interactive map with 30k simulation data."""
    print("=" * 60)
    print("Creating 30k agent simulation map")
    print("=" * 60)
    
    # Load MATSim 30k data
    print("\nLoading MATSim 30k simulation data...")
    matsim_data_30k = load_matsim_data_30k(MATSIM_EVENTS_30K)
    
    if len(matsim_data_30k) == 0:
        print("ERROR: No MATSim data found!")
        return None
    
    # Calculate center from data
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
    
    all_lats = []
    all_lons = []
    for geom in filtered_sections['geometry'].dropna():
        coords = parse_linestring(geom)
        for lat, lon in coords:
            all_lats.append(lat)
            all_lons.append(lon)
    
    center_lat = np.mean(all_lats) if all_lats else 48.8566
    center_lon = np.mean(all_lons) if all_lons else 2.3522
    
    print(f"Calculated center: {center_lat:.6f}, {center_lon:.6f}")
    
    # Create map
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=12,
        tiles='OpenStreetMap'
    )
    
    # Calculate percentile thresholds for color scaling
    def calculate_percentiles(volumes):
        """Calculate p95, p67, p34 percentiles for volume-based coloring."""
        if len(volumes) == 0 or volumes.sum() == 0:
            return 1.0, 1.0, 1.0
        volumes_sorted = np.sort(volumes[volumes > 0])
        if len(volumes_sorted) == 0:
            return 1.0, 1.0, 1.0
        p95 = np.percentile(volumes_sorted, 95)
        p67 = np.percentile(volumes_sorted, 67)  # Top 33% = above 67th percentile
        p34 = np.percentile(volumes_sorted, 34)  # Top 66% = above 34th percentile
        return p95, p67, p34
    
    # Calculate percentiles for 30k simulation
    p95_30k, p67_30k, p34_30k = calculate_percentiles(matsim_data_30k['volume'].values if len(matsim_data_30k) > 0 else np.array([]))
    
    print(f"  Using percentile-based color scaling for 30k:")
    print(f"    p95={p95_30k:.1f}, p67={p67_30k:.1f}, p34={p34_30k:.1f}")
    
    # Add 30k simulation layer
    print("\nAdding 30k simulation layer...")
    matsim_layer_30k = folium.FeatureGroup(name='Agents 30k Simulation', show=True)
    
    for idx, row in matsim_data_30k.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume_percentile(volume, p95_30k, p67_30k, p34_30k)
            volume_str = f"{volume:.1f}" if volume >= 1.0 else f"{volume:.2f}" if volume > 0 else "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>30k Volume: {volume_str}", max_width=200)
            ).add_to(matsim_layer_30k)
    
    matsim_layer_30k.add_to(m)
    print(f"  Added 30k simulation layer")
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    return m

def main():
    try:
        m = create_map()
        if m is None:
            print("Failed to create map")
            return
        
        print(f"\nSaving map...")
        m.save(str(MAP_FILE))
        print(f"Map saved to: {MAP_FILE}")
        
        # Open in browser
        url = f"file://{MAP_FILE.absolute()}"
        print(f"Opening map in browser: {url}")
        webbrowser.open(url)
        print("\nMap opened in browser!")
        print("30k simulation routes are shown with green colors based on volume percentiles.")
        print("Top 5% = Very dark green, Top 33% = Dark green, Top 66% = Medium green, Bottom 34% = Light green, No traffic = Red")
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
