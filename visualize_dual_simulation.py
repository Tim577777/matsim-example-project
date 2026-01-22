#!/usr/bin/env python3
"""
Visualize 20k agent simulation on a map.
Shows OD pairs and section volumes for the 20k simulation.
"""
import pandas as pd
import numpy as np
import folium
from pathlib import Path
import webbrowser
import math
import gzip
import xml.etree.ElementTree as ET
from collections import defaultdict

ROOT = Path(__file__).resolve().parent

# Input files
MATSIM_LINKS_20K = ROOT / "output_extended_20k" / "output_links.csv.gz"
MATSIM_EVENTS_20K = ROOT / "output_extended_20k" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
SECTION_STATS = ROOT / "SectionStatsParis2024Monthly.csv"
SECTION_MAPPING = ROOT / "network_sectiongraph_extended_section_mapping.csv"
OD_PAIRS_20K = ROOT / "extended_od_pairs_20k.csv"
MAP_FILE = ROOT / "extended_network_map_dual_simulation.html"

# Pre-calculated max volumes for color scaling (to avoid runtime calculation)
# Max volumes are now calculated per dataset at runtime for %-based color scaling

# Target arrondissements for extended network
TARGET_ARR = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement",
    "5e Arrondissement", "6e Arrondissement", "7e Arrondissement", "8e Arrondissement",
    "9e Arrondissement", "10e Arrondissement", "11e Arrondissement", "12e Arrondissement"
}

# Target arrondissements for 1-4 only
TARGET_ARR_1_4 = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"
}

# Base speed constants for different road types (in m/s)
BASE_SPEED_PRIMARY = 5.0  # 18 km/h - primary/secondary/tertiary roads
BASE_SPEED_RESIDENTIAL = 3.89  # 14 km/h - residential streets
BASE_SPEED_SERVICE = 3.89  # 14 km/h - service roads
BASE_SPEED_LIVING_STREET = 3.33  # 12 km/h - living streets
BASE_SPEED_PEDESTRIAN = 2.78  # 10 km/h - pedestrian streets
BASE_SPEED_CYCLEWAY = 5.56  # 20 km/h - cycleway
BASE_SPEED_DEFAULT = 4.17  # 15 km/h - unclassified/default

# Facility bonuses/penalties (in m/s)
BONUS_DSC = 0.56  # +2 km/h for dedicated cycle path
PENALTY_BICYCLE_NO = -0.28  # -1 km/h for no bicycle facility

# Cyclability bonuses/penalties (in m/s)
BONUS_CYCLABILITY_3 = 0.28  # +1 km/h for good infrastructure
PENALTY_CYCLABILITY_1 = -0.28  # -1 km/h for poor infrastructure

# Speed limits
MIN_SPEED = 2.78  # 10 km/h minimum
MAX_SPEED = 5.56  # 20 km/h maximum
DEFAULT_BICYCLE_SPEED = BASE_SPEED_DEFAULT  # Default speed for missing data

def calculate_bicycle_speed(facility_left, facility_right, road_type, cyclability_left, cyclability_right):
    """
    Calculate bicycle speed based on section properties.
    New logic: road_type sets base speed, facility and cyclability add bonuses/penalties.
    Same logic as ParisNetworkConverter.java
    """
    # Step 1: Determine base speed from road_type
    base_speed = BASE_SPEED_DEFAULT  # default 15 km/h
    
    if road_type and str(road_type).strip():
        road_type_lower = str(road_type).lower().strip()
        if road_type_lower in ["primary", "secondary", "tertiary"]:
            base_speed = BASE_SPEED_PRIMARY  # 18 km/h
        elif road_type_lower == "residential":
            base_speed = BASE_SPEED_RESIDENTIAL  # 14 km/h
        elif road_type_lower == "service":
            base_speed = BASE_SPEED_SERVICE  # 14 km/h
        elif road_type_lower == "living_street":
            base_speed = BASE_SPEED_LIVING_STREET  # 12 km/h
        elif road_type_lower == "pedestrian":
            base_speed = BASE_SPEED_PEDESTRIAN  # 10 km/h
        elif road_type_lower == "cycleway":
            base_speed = BASE_SPEED_CYCLEWAY  # 20 km/h
        else:  # unclassified or other
            base_speed = BASE_SPEED_DEFAULT  # 15 km/h
    
    # Step 2: Apply facility bonus/penalty
    facility_bonus = 0.0
    if facility_left == "DSC" or facility_right == "DSC":
        facility_bonus = BONUS_DSC  # +2 km/h
    elif facility_left == "bicycle_no" or facility_right == "bicycle_no":
        facility_bonus = PENALTY_BICYCLE_NO  # -1 km/h
    
    # Step 3: Apply cyclability bonus/penalty
    cyclability_bonus = 0.0
    try:
        cyclability = 2  # default
        if cyclability_left and str(cyclability_left).strip():
            cyclability = max(cyclability, int(str(cyclability_left).strip()))
        if cyclability_right and str(cyclability_right).strip():
            cyclability = max(cyclability, int(str(cyclability_right).strip()))
        
        if cyclability == 3:
            cyclability_bonus = BONUS_CYCLABILITY_3  # +1 km/h
        elif cyclability == 1:
            cyclability_bonus = PENALTY_CYCLABILITY_1  # -1 km/h
    except (ValueError, TypeError):
        # Ignore parsing errors
        pass
    
    # Step 4: Calculate final speed and clamp to limits
    final_speed = base_speed + facility_bonus + cyclability_bonus
    final_speed = max(MIN_SPEED, min(MAX_SPEED, final_speed))
    
    return final_speed

def get_purple_color_for_speed(speed, min_speed, max_speed):
    """Get purple color based on speed. Lighter purple = slower, darker purple = faster."""
    if speed is None or pd.isna(speed) or max_speed == min_speed:
        return '#CC99FF'  # Medium purple
    
    # Normalize speed (0.0 = min_speed, 1.0 = max_speed)
    normalized = (speed - min_speed) / (max_speed - min_speed)
    normalized = max(0.0, min(1.0, normalized))  # Clamp to [0, 1]
    
    # Purple scale: light purple (slow) -> dark purple (fast)
    if normalized < 0.25:
        return '#FFCCFF'  # Very light purple
    elif normalized < 0.5:
        return '#E6B3FF'  # Light purple
    elif normalized < 0.75:
        return '#CC99FF'  # Medium purple
    else:
        return '#9933CC'  # Dark purple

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
        Dictionary mapping section_id to volume (number of unique agents)
    """
    print(f"  Reading events from: {events_file}")
    
    # Load section mapping: link_id -> section_id
    mapping = pd.read_csv(section_mapping_file)
    # Handle both 'link_id' and 'link' column names
    if 'link_id' in mapping.columns:
        mapping = mapping.rename(columns={'link_id': 'link'})
    mapping['section_id'] = mapping['section_id'].astype(str)
    mapping['link'] = mapping['link'].astype(str)
    link_to_section = dict(zip(mapping['link'], mapping['section_id']))
    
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

def load_matsim_data(matsim_links_file, matsim_events_file, target_arrondissements=None):
    """Load and process MATSim simulation data.
    
    Args:
        matsim_links_file: Path to MATSim link volumes CSV (not used anymore, kept for compatibility)
        matsim_events_file: Path to MATSim events file (used to calculate section volumes)
        target_arrondissements: Set of arrondissements to filter by (default: TARGET_ARR)
    """
    if target_arrondissements is None:
        target_arrondissements = TARGET_ARR
    
    print(f"Loading MATSim data from events: {matsim_events_file}")
    if target_arrondissements != TARGET_ARR:
        print(f"  Filtering to arrondissements: {target_arrondissements}")
    
    # Calculate section volumes from events (unique agents per section)
    section_volumes = calculate_section_volumes_from_events(matsim_events_file, SECTION_MAPPING)
    
    # Convert to DataFrame
    if section_volumes:
        matsim_per_section = pd.DataFrame([
            {'section_id': str(sid), 'volume': vol}
            for sid, vol in section_volumes.items()
        ])
        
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
    filtered_sections = section_graph[section_graph[arr_col].isin(target_arrondissements)].copy()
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
    print(f"  Total trips: {matsim_with_geom['volume'].sum():,.0f}")
    
    return matsim_with_geom.rename(columns={'id': 'section_id'})

def load_section_speeds():
    """Load section speeds based on facility, road_type, and cyclability.
    Uses same logic as ParisNetworkConverter.java"""
    print("Loading section speeds...")
    
    # Load section mapping to get sections in largest component
    mapping = pd.read_csv(SECTION_MAPPING)
    mapping['section_id'] = mapping['section_id'].astype(str)
    sections_in_largest_component = set(mapping['section_id'].astype(str))
    print(f"  Sections in largest component: {len(sections_in_largest_component)}")
    
    # Load section graph
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements (1-12)
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    
    # Filter to only sections in largest component
    filtered_sections = filtered_sections[
        filtered_sections['id'].astype(str).isin(sections_in_largest_component)
    ].copy()
    print(f"  Sections in arrondissements 1-12 and largest component: {len(filtered_sections)}")
    
    # Calculate speeds for each section
    speeds = []
    for idx, row in filtered_sections.iterrows():
        section_id = str(row['id'])
        facility_left = str(row.get('facility_left', '')).strip() if pd.notna(row.get('facility_left')) else ''
        facility_right = str(row.get('facility_right', '')).strip() if pd.notna(row.get('facility_right')) else ''
        road_type = str(row.get('road_type', '')).strip() if pd.notna(row.get('road_type')) else ''
        cyclability_left = str(row.get('cyclability_left', '')).strip() if pd.notna(row.get('cyclability_left')) else ''
        cyclability_right = str(row.get('cyclability_right', '')).strip() if pd.notna(row.get('cyclability_right')) else ''
        
        speed = calculate_bicycle_speed(facility_left, facility_right, road_type, 
                                        cyclability_left, cyclability_right)
        speeds.append({
            'section_id': section_id,
            'speed': speed,
            'geometry': row['geometry']
        })
    
    speeds_df = pd.DataFrame(speeds)
    print(f"  Calculated speeds for {len(speeds_df)} sections")
    print(f"  Speed range: {speeds_df['speed'].min():.2f} - {speeds_df['speed'].max():.2f} m/s ({speeds_df['speed'].min()*3.6:.1f} - {speeds_df['speed'].max()*3.6:.1f} km/h)")
    
    return speeds_df

def load_geovelo_data_largest_component():
    """Load Geovelo data for arrondissements 1-12, filtered to largest component sections only."""
    print("Loading Geovelo data (arrondissements 1-12, largest component only)...")
    
    # Load section mapping to get sections in largest component
    mapping = pd.read_csv(SECTION_MAPPING)
    mapping['section_id'] = mapping['section_id'].astype(str)
    sections_in_largest_component = set(mapping['section_id'].astype(str))
    print(f"  Sections in largest component: {len(sections_in_largest_component)}")
    
    # Load section graph for geometry
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements (1-12)
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    
    # Filter to only sections in largest component
    filtered_sections = filtered_sections[
        filtered_sections['id'].astype(str).isin(sections_in_largest_component)
    ].copy()
    print(f"  Sections in arrondissements 1-12 and largest component: {len(filtered_sections)}")
    
    # Load stats
    stats = pd.read_csv(SECTION_STATS)
    stats['freq_sum'] = stats['onward_frequency'] + stats['backward_frequency']
    stats['section_id'] = stats['section_id'].astype(str)
    
    # Filter stats to sections in largest component and arrondissements 1-12
    keep_section_ids = set(filtered_sections['id'].astype(str))
    stats_filtered = stats[stats['section_id'].isin(keep_section_ids)]
    geovelo_per_section = stats_filtered.groupby('section_id')['freq_sum'].mean().reset_index()
    # Keep as monthly average (do NOT divide by 30)
    
    # Merge with geometry
    geovelo_with_geom = filtered_sections[['id', 'geometry']].merge(
        geovelo_per_section[['section_id', 'freq_sum']], 
        left_on='id', 
        right_on='section_id', 
        how='left'  # Keep all sections, even without volume data
    )
    
    # Fill missing volumes with 0
    geovelo_with_geom['freq_sum'] = geovelo_with_geom['freq_sum'].fillna(0)
    
    print(f"  Sections with Geovelo data: {(geovelo_with_geom['freq_sum'] > 0).sum()}")
    print(f"  Total Geovelo trips: {geovelo_with_geom['freq_sum'].sum():,.0f}")
    
    return geovelo_with_geom.rename(columns={'freq_sum': 'volume', 'id': 'section_id'})


def load_geovelo_data_all_sections():
    """Load Geovelo data for arrondissements 1-12, all sections (no largest component filter)."""
    print("Loading Geovelo data (arrondissements 1-12, all sections)...")
    
    # Load section graph for geometry
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements (1-12) - ALL sections, not just largest component
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    print(f"  Sections in arrondissements 1-12: {len(filtered_sections)}")
    
    # Load stats
    stats = pd.read_csv(SECTION_STATS)
    stats['freq_sum'] = stats['onward_frequency'] + stats['backward_frequency']
    stats['section_id'] = stats['section_id'].astype(str)
    
    # Filter stats to sections in arrondissements 1-12
    keep_section_ids = set(filtered_sections['id'].astype(str))
    stats_filtered = stats[stats['section_id'].isin(keep_section_ids)]
    geovelo_per_section = stats_filtered.groupby('section_id')['freq_sum'].mean().reset_index()
    # Keep as monthly average (do NOT divide by 30)
    
    # Merge with geometry
    geovelo_with_geom = filtered_sections[['id', 'geometry']].merge(
        geovelo_per_section[['section_id', 'freq_sum']], 
        left_on='id', 
        right_on='section_id', 
        how='left'  # Keep all sections, even without volume data
    )
    
    # Fill missing volumes with 0
    geovelo_with_geom['freq_sum'] = geovelo_with_geom['freq_sum'].fillna(0)
    
    print(f"  Sections with Geovelo data: {(geovelo_with_geom['freq_sum'] > 0).sum()}")
    print(f"  Total Geovelo trips: {geovelo_with_geom['freq_sum'].sum():,.0f}")
    
    return geovelo_with_geom.rename(columns={'freq_sum': 'volume', 'id': 'section_id'})

def main():
    print("=" * 60)
    print("Loading 20k agent simulation data")
    print("=" * 60)
    
    # Load 20k simulation
    matsim_data_20k = load_matsim_data(MATSIM_LINKS_20K, MATSIM_EVENTS_20K)
    
    # Load 20k simulation filtered to arrondissements 1-4 only
    print()
    matsim_data_20k_1_4 = load_matsim_data(MATSIM_LINKS_20K, MATSIM_EVENTS_20K, target_arrondissements=TARGET_ARR_1_4)
    
    # Load OD pairs
    od_pairs_20k = None
    if OD_PAIRS_20K.exists():
        try:
            od_pairs_20k = pd.read_csv(OD_PAIRS_20K)
            print(f"Loaded {len(od_pairs_20k)} OD pairs for 20k simulation")
        except Exception as e:
            print(f"Warning: Could not load 20k OD pairs: {e}")
    
    # Calculate center from 20k data
    all_lats = []
    all_lons = []
    for _, row in matsim_data_20k.iterrows():
        coords = parse_linestring(row.get('geometry', ''))
        if coords:
            for coord in coords:
                all_lats.append(coord[0])
                all_lons.append(coord[1])
    
    if all_lats and all_lons:
        center_lat = (min(all_lats) + max(all_lats)) / 2
        center_lon = (min(all_lons) + max(all_lons)) / 2
    else:
        center_lat, center_lon = 48.857073, 2.367382
    
    # Create map
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles='OpenStreetMap'
    )
    
    # Add OD pairs for 20k
    if od_pairs_20k is not None and len(od_pairs_20k) > 0:
        print("Adding OD pairs for 20k simulation...")
        origin_layer_20k = folium.FeatureGroup(name='Origins 20k (Blue)', show=False)
        dest_layer_20k = folium.FeatureGroup(name='Destinations 20k (Black)', show=False)
        
        for idx, row in od_pairs_20k.iterrows():
            folium.CircleMarker(
                location=[row['origin_lat'], row['origin_lon']],
                radius=2,
                popup=folium.Popup(f"Agent {row['agent_id']}<br>Origin (20k)", max_width=200),
                color='blue',
                fill=True,
                fillColor='blue',
                fillOpacity=0.5,
                weight=1
            ).add_to(origin_layer_20k)
            
            folium.CircleMarker(
                location=[row['dest_lat'], row['dest_lon']],
                radius=2,
                popup=folium.Popup(f"Agent {row['agent_id']}<br>Destination (20k)", max_width=200),
                color='black',
                fill=True,
                fillColor='black',
                fillOpacity=0.5,
                weight=1
            ).add_to(dest_layer_20k)
        
        origin_layer_20k.add_to(m)
        dest_layer_20k.add_to(m)
    
    # Load Geovelo datasets for visualization
    print("\nLoading Geovelo data...")
    geovelo_data = load_geovelo_data_largest_component()
    geovelo_data_all = load_geovelo_data_all_sections()
    
    # Calculate percentile thresholds for each dataset for %-based color scaling
    # This ensures that top 5% of sections in each dataset get the same color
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
    
    # Calculate percentiles for each dataset
    p95_geovelo_largest, p67_geovelo_largest, p34_geovelo_largest = calculate_percentiles(geovelo_data['volume'].values if len(geovelo_data) > 0 else np.array([]))
    p95_geovelo_all, p67_geovelo_all, p34_geovelo_all = calculate_percentiles(geovelo_data_all['volume'].values if len(geovelo_data_all) > 0 else np.array([]))
    p95_matsim_20k, p67_matsim_20k, p34_matsim_20k = calculate_percentiles(matsim_data_20k['volume'].values if len(matsim_data_20k) > 0 else np.array([]))
    p95_matsim_20k_1_4, p67_matsim_20k_1_4, p34_matsim_20k_1_4 = calculate_percentiles(matsim_data_20k_1_4['volume'].values if len(matsim_data_20k_1_4) > 0 else np.array([]))
    
    print(f"  Using percentile-based color scaling:")
    print(f"    Geovelo largest component: p95={p95_geovelo_largest:.1f}, p67={p67_geovelo_largest:.1f}, p34={p34_geovelo_largest:.1f}")
    print(f"    Geovelo all sections: p95={p95_geovelo_all:.1f}, p67={p67_geovelo_all:.1f}, p34={p34_geovelo_all:.1f}")
    print(f"    MATSim 20k: p95={p95_matsim_20k:.1f}, p67={p67_matsim_20k:.1f}, p34={p34_matsim_20k:.1f}")
    
    # Add MATSim simulation layers
    print("\nAdding MATSim simulation layers...")
    
    # 20k simulation (use dataset-specific max_volume for %-based color scaling)
    matsim_layer_20k = folium.FeatureGroup(name='MATSim 20k Agents', show=False)
    
    for idx, row in matsim_data_20k.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume_percentile(volume, p95_matsim_20k, p67_matsim_20k, p34_matsim_20k)
            volume_str = f"{volume:.1f}" if volume >= 1.0 else f"{volume:.2f}" if volume > 0 else "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>20k Volume: {volume_str}", max_width=200)
            ).add_to(matsim_layer_20k)
    
    matsim_layer_20k.add_to(m)
    print(f"  Added 20k simulation layer")
    
    # 20k simulation filtered to arrondissements 1-4 only (use dataset-specific max_volume)
    matsim_layer_20k_1_4 = folium.FeatureGroup(name='MATSim 20k Agents (Arr 1-4 only)', show=False)
    
    for idx, row in matsim_data_20k_1_4.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume_percentile(volume, p95_matsim_20k_1_4, p67_matsim_20k_1_4, p34_matsim_20k_1_4)
            volume_str = f"{volume:.1f}" if volume >= 1.0 else f"{volume:.2f}" if volume > 0 else "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>20k Volume (Arr 1-4): {volume_str}", max_width=200)
            ).add_to(matsim_layer_20k_1_4)
    
    matsim_layer_20k_1_4.add_to(m)
    print(f"  Added 20k simulation layer (Arr 1-4 only)")
    
    # Add Geovelo data layer (arrondissements 1-12, largest component only)
    # Use dataset-specific max_volume for %-based color scaling
    print("\nAdding Geovelo data layer (arrondissements 1-12, largest component only)...")
    geovelo_layer = folium.FeatureGroup(name='Geovelo Data (Arr 1-12, Largest Component)', show=False)
    
    for idx, row in geovelo_data.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume_percentile(volume, p95_geovelo_largest, p67_geovelo_largest, p34_geovelo_largest)
            volume_str = f"{volume:.1f}" if volume >= 1.0 else f"{volume:.2f}" if volume > 0 else "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>Geovelo Volume: {volume_str}", max_width=200)
            ).add_to(geovelo_layer)
    
    geovelo_layer.add_to(m)
    print(f"  Added Geovelo layer (using dataset-specific max volume for %-based color scaling)")
    
    # Add Geovelo data layer (arrondissements 1-12, all sections - no largest component filter)
    print("\nAdding Geovelo data layer (arrondissements 1-12, all sections)...")
    geovelo_layer_all = folium.FeatureGroup(name='Geovelo Data (Arr 1-12, All Sections)', show=False)
    
    for idx, row in geovelo_data_all.iterrows():
        section_id = row['section_id']
        volume = float(row['volume']) if pd.notna(row['volume']) else 0.0
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_green_color_for_volume_percentile(volume, p95_geovelo_all, p67_geovelo_all, p34_geovelo_all)
            volume_str = f"{volume:.1f}" if volume >= 1.0 else f"{volume:.2f}" if volume > 0 else "0"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>Geovelo Volume: {volume_str}", max_width=200)
            ).add_to(geovelo_layer_all)
    
    geovelo_layer_all.add_to(m)
    print(f"  Added Geovelo layer (all sections, using dataset-specific max volume for %-based color scaling)")
    
    # Add section speeds layer
    print("\nAdding section speeds layer...")
    speeds_data = load_section_speeds()
    
    min_speed = speeds_data['speed'].min()
    max_speed = speeds_data['speed'].max()
    speeds_layer = folium.FeatureGroup(name='Section Speeds (Purple)', show=False)
    
    for idx, row in speeds_data.iterrows():
        section_id = row['section_id']
        speed = float(row['speed']) if pd.notna(row['speed']) else DEFAULT_BICYCLE_SPEED
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            color = get_purple_color_for_speed(speed, min_speed, max_speed)
            speed_kmh = speed * 3.6  # Convert m/s to km/h
            speed_str = f"{speed_kmh:.1f} km/h ({speed:.2f} m/s)"
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section {section_id}<br>Speed: {speed_str}", max_width=200)
            ).add_to(speeds_layer)
    
    speeds_layer.add_to(m)
    print(f"  Added section speeds layer (range: {min_speed*3.6:.1f} - {max_speed*3.6:.1f} km/h)")
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    # Save map
    print(f"\nSaving map to: {MAP_FILE}")
    m.save(str(MAP_FILE))

if __name__ == "__main__":
    main()

