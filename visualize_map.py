#!/usr/bin/env python3
"""
Interactive map visualization comparing MATSim simulation and Geovelo data.
Opens in browser with two layers: MATSim agents and Geovelo reference.
"""
import pandas as pd
import folium
from folium import plugins
from pathlib import Path
import webbrowser
import tempfile
import os
import random
import math
import gzip
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent

# Input files
MATSIM_LINKS = ROOT / "output" / "output_links.csv.gz"
MATSIM_EVENTS = ROOT / "output" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_STATS = ROOT / "SectionStatsParis2024Monthly.csv"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
SECTION_MAPPING = ROOT / "network_sectiongraph_connected_section_mapping.csv"

# Target arrondissements
TARGET_ARR = {"1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"}

def get_green_color_for_volume(volume, max_volume):
    """Get color based on volume. Red if volume is 0, green scale otherwise.
    Vähän liikennettä = vahvin vihreä, paljon liikennettä = tosi tumma vihreä.
    Returns hex color code."""
    if volume == 0:
        # Punainen kun ei liikennettä
        return '#FF0000'  # Red
    
    if max_volume == 0:
        # Jos max_volume on 0 mutta volume > 0, käytetään vahvinta vihreää
        return '#00FF00'  # Bright green
    
    # Normalisoi volume 0-1 välille (käytetään logaritmista skaalaa jos volume vaihtelee paljon)
    # Käytetään logaritmista skaalaa paremman visualisoinnin vuoksi
    normalized = math.log1p(volume) / math.log1p(max_volume)
    
    # Vihreät värit: vähän liikennettä = vahvin vihreä, paljon = tosi tumma vihreä
    # Vihreät: #00FF00 (vahvin vihreä, vähän liikennettä) -> #004d00 (tosi tumma vihreä, paljon liikennettä)
    # RGB: (0, 255, 0) -> (0, 77, 0)
    # Välimallit:
    # - Vähän: #00FF00 (0, 255, 0)
    # - Välimalli 1: #00CC00 (0, 204, 0)
    # - Välimalli 2: #009900 (0, 153, 0)
    # - Paljon: #004d00 (0, 77, 0)
    
    # Käytetään neljää väriä: vähän, välimalli 1, välimalli 2, paljon
    if normalized < 0.33:
        # Vähän liikennettä: vahvin vihreä
        return '#00FF00'
    elif normalized < 0.66:
        # Välimalli 1: keskivihreä
        return '#00CC00'
    elif normalized < 1.0:
        # Välimalli 2: tummempi vihreä
        return '#009900'
    else:
        # Paljon liikennettä: tosi tumma vihreä
        return '#004d00'

def parse_osm_nodes(nodes_str):
    """Parse OSM node IDs from CSV format: {id1,id2,id3,...}"""
    if not nodes_str or nodes_str == 'nan' or pd.isna(nodes_str) or nodes_str == '{}':
        return []
    
    # Remove { and }
    cleaned = str(nodes_str).replace("{", "").replace("}", "").strip()
    if not cleaned:
        return []
    
    # Split by comma
    node_ids = [nid.strip() for nid in cleaned.split(",") if nid.strip()]
    return node_ids

def analyze_section_components(section_graph):
    """Analyze which sections are connected via shared OSM nodes."""
    # Build mapping: OSM node ID -> list of section IDs that use it
    osm_node_to_sections = {}
    section_to_osm_nodes = {}
    
    for _, row in section_graph.iterrows():
        section_id = str(row['id'])
        nodes_str = row.get('nodes', '')
        osm_nodes = parse_osm_nodes(nodes_str)
        
        section_to_osm_nodes[section_id] = set(osm_nodes)
        
        for osm_node in osm_nodes:
            if osm_node not in osm_node_to_sections:
                osm_node_to_sections[osm_node] = []
            osm_node_to_sections[osm_node].append(section_id)
    
    # Find connected components using union-find or BFS
    # Sections are connected if they share at least one OSM node
    visited = set()
    components = {}
    component_counter = 0
    
    def find_component(section_id, current_component_id):
        """BFS to find all sections connected to this one."""
        queue = [section_id]
        component = set()
        
        while queue:
            sid = queue.pop(0)
            if sid in visited:
                continue
            visited.add(sid)
            component.add(sid)
            
            # Find all sections that share OSM nodes with this section
            osm_nodes = section_to_osm_nodes.get(sid, set())
            for osm_node in osm_nodes:
                connected_sections = osm_node_to_sections.get(osm_node, [])
                for connected_section in connected_sections:
                    if connected_section not in visited:
                        queue.append(connected_section)
        
        return component
    
    # Find all components
    for section_id in section_to_osm_nodes.keys():
        if section_id not in visited:
            component = find_component(section_id, component_counter)
            if component:
                components[f"component_{component_counter}"] = list(component)
                component_counter += 1
    
    # Find largest component
    largest_component_size = max(len(comp) for comp in components.values()) if components else 0
    isolated_count = sum(1 for comp in components.values() if len(comp) == 1)
    
    return {
        'components': components,
        'largest_component_size': largest_component_size,
        'isolated_count': isolated_count
    }

def parse_linestring(geom_str):
    """Parse LINESTRING geometry to list of [lat, lon] tuples for Folium."""
    if not geom_str or geom_str == 'nan' or pd.isna(geom_str):
        return []
    # Remove LINESTRING ( and )
    coords_str = str(geom_str).replace("LINESTRING (", "").replace(")", "").strip()
    coords = []
    for pair in coords_str.split(","):
        pair = pair.strip()
        parts = pair.split()
        if len(parts) >= 2:
            try:
                lon = float(parts[0])
                lat = float(parts[1])
                # Folium expects [lat, lon] format
                coords.append([lat, lon])
            except (ValueError, IndexError):
                continue
    return coords

def count_trips_from_events(events_file, monthly=False):
    """Count actual trips from MATSim events file."""
    if not events_file.exists():
        return 0
    trips = 0
    try:
        with gzip.open(events_file, 'rb') as f:
            for event, elem in ET.iterparse(f, events=('end',)):
                if elem.tag == 'event' and elem.get('type') == 'departure':
                    if elem.get('legMode') == 'bike':
                        trips += 1
                elem.clear()
    except Exception:
        return 0
    if monthly:
        trips = trips * 30
    return trips

def load_matsim_data():
    """Load MATSim link volumes, convert to trip volumes, and map to sections.
    Returns all sections in target arrondissements with volume data (0 if no data)."""
    print("Loading MATSim data...")
    
    # Load section graph for geometry and filtering
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements - TÄMÄ ON NYT PERUSTA, EI VÄLIVAIHE
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    keep_section_ids = set(filtered_sections['id'].astype(str))
    
    # Load MATSim link volumes (uses comma separator)
    matsim = pd.read_csv(MATSIM_LINKS, sep=',')
    # Find volume column (same logic as metrics_dashboard.py)
    vol_col = next((c for c in ["vol_bike", "vol", "volume", "count"] if c in matsim.columns), None)
    if vol_col is None:
        raise RuntimeError(f"No volume column in {MATSIM_LINKS}")
    matsim = matsim.rename(columns={vol_col: 'volume'})
    # Ensure volume is numeric
    matsim['volume'] = pd.to_numeric(matsim['volume'], errors='coerce').fillna(0.0)
    
    # Get actual trips count from events file (same as dashboard)
    trips_per_day = count_trips_from_events(MATSIM_EVENTS, monthly=False)
    trips_per_month = count_trips_from_events(MATSIM_EVENTS, monthly=True)
    
    # Calculate average links per trip (from total link volumes / actual trips)
    total_link_volumes = matsim['volume'].sum()
    avg_links_per_trip = total_link_volumes / trips_per_day if trips_per_day > 0 else 43.6
    
    print(f"  Actual trips (daily): {trips_per_day:,}")
    print(f"  Actual trips (monthly): {trips_per_month:,}")
    print(f"  Average links per trip: {avg_links_per_trip:.2f}")
    
    # Load mapping
    mapping = pd.read_csv(SECTION_MAPPING)
    mapping = mapping.rename(columns={'link_id': 'link', 'section_id': 'section_id'})
    mapping['section_id'] = mapping['section_id'].astype(str)
    
    # Get list of sections that are in the network (from mapping)
    sections_in_network = set(mapping['section_id'].astype(str))
    
    # Filter sections to only include those that are in the network
    filtered_sections_in_network = filtered_sections[
        filtered_sections['id'].astype(str).isin(sections_in_network)
    ].copy()
    
    # Merge and aggregate by section (link volumes)
    matsim_with_sections = matsim.merge(mapping, on='link', how='inner')
    matsim_per_section = matsim_with_sections.groupby('section_id')['volume'].sum().reset_index()
    matsim_per_section['section_id'] = matsim_per_section['section_id'].astype(str)
    
    # Convert link volumes to trip volumes (divide by average links per trip)
    # Then convert daily to monthly (multiply by 30)
    matsim_per_section['volume'] = (matsim_per_section['volume'] / avg_links_per_trip) * 30.0
    
    # Scale volumes so that total matches actual trips from events file
    # This ensures fair comparison with Geovelo (which shows actual total trips)
    aggregated_total = matsim_per_section['volume'].sum()
    if aggregated_total > 0 and trips_per_month > 0:
        scale_factor = trips_per_month / aggregated_total
        matsim_per_section['volume'] = matsim_per_section['volume'] * scale_factor
        print(f"  Scaled section volumes by factor {scale_factor:.4f} to match actual trips ({trips_per_month:,})")
    
    # Merge with sections that are in the network (only these should be shown)
    matsim_with_geom = filtered_sections_in_network[['id', 'geometry']].merge(
        matsim_per_section[['section_id', 'volume']], 
        left_on='id', 
        right_on='section_id', 
        how='left'  # Keep all sections in network, fill missing volumes with 0
    )
    
    # Fill missing volumes with 0 (sections in network but with no traffic)
    matsim_with_geom['volume'] = matsim_with_geom['volume'].fillna(0)
    
    return matsim_with_geom.rename(columns={'id': 'section_id'})

def load_geovelo_data():
    """Load Geovelo data and filter to target arrondissements.
    Returns all sections in target arrondissements with volume data (0 if no data)."""
    print("Loading Geovelo data...")
    
    # Load section graph for geometry and filtering
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    
    # Filter to target arrondissements - TÄMÄ ON NYT PERUSTA, EI VÄLIVAIHE
    filtered_sections = section_graph[section_graph[arr_col].isin(TARGET_ARR)].copy()
    filtered_sections['id'] = filtered_sections['id'].astype(str)
    keep_section_ids = set(filtered_sections['id'].astype(str))
    
    # Load stats
    stats = pd.read_csv(SECTION_STATS)
    stats['freq_sum'] = stats['onward_frequency'] + stats['backward_frequency']
    stats['section_id'] = stats['section_id'].astype(str)
    
    # Filter and aggregate - keep as monthly average (not daily)
    stats_filtered = stats[stats['section_id'].isin(keep_section_ids)]
    geovelo_per_section = stats_filtered.groupby('section_id')['freq_sum'].mean().reset_index()
    # Keep as monthly average (do NOT divide by 30)
    
    # Merge with geometry - ALOITA KAIKISTA SECTIONEISTA, LISÄÄ VOLUME DATA
    geovelo_with_geom = filtered_sections[['id', 'geometry']].merge(
        geovelo_per_section[['section_id', 'freq_sum']], 
        left_on='id', 
        right_on='section_id', 
        how='left'  # Keep all sections, even without volume data
    )
    
    # Fill missing volumes with 0
    geovelo_with_geom['freq_sum'] = geovelo_with_geom['freq_sum'].fillna(0)
    
    return geovelo_with_geom.rename(columns={'freq_sum': 'volume'})

def create_map(matsim_data, geovelo_data, section_graph):
    """Create interactive map with both datasets."""
    print("Creating map...")
    
    # Calculate center from all sections in target arrondissements
    arr_col = 'city_name' if 'city_name' in section_graph.columns else 'arrondissement'
    section_graph_filtered = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
    
    # Calculate bounding box from all geometries
    all_lats = []
    all_lons = []
    
    for _, row in section_graph_filtered.iterrows():
        geom = row['geometry']
        coords = parse_linestring(geom)
        if coords:
            for coord in coords:
                all_lats.append(coord[0])  # lat is first in [lat, lon]
                all_lons.append(coord[1])  # lon is second
    
    if all_lats and all_lons:
        center_lat = (min(all_lats) + max(all_lats)) / 2
        center_lon = (min(all_lons) + max(all_lons)) / 2
        print(f"Calculated center: {center_lat:.6f}, {center_lon:.6f}")
    else:
        # Fallback to Paris arrondissements 1-4 center
        center_lat, center_lon = 48.8600, 2.3500
        print(f"Using fallback center: {center_lat}, {center_lon}")
    
    # Create base map centered on Paris arrondissements 1-4
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=14,
        tiles='OpenStreetMap'
    )
    
    # Create feature groups for layers
    matsim_layer = folium.FeatureGroup(name='MATSim Agents Simulation', show=True)
    geovelo_layer = folium.FeatureGroup(name='Geovelo Reference', show=True)
    sections_layer = folium.FeatureGroup(name='All Sections (1-4)', show=False)
    connected_components_layer = folium.FeatureGroup(name='Section Components (OSM-based)', show=False)
    largest_component_geovelo_layer = folium.FeatureGroup(name='Largest Component + Geovelo', show=False)
    
    # Add MATSim data - kaikki sectionit vihreällä väriskaalalla (sama kuin Geovelo)
    print("Adding MATSim data to map...")
    matsim_count = 0
    total_matsim = len(matsim_data)
    
    # Laske maksimivolyymi väriskaalaa varten
    max_volume = matsim_data['volume'].max() if not matsim_data.empty else 1
    
    for idx, row in matsim_data.iterrows():
        if idx % 1000 == 0:
            print(f"  Processing MATSim: {idx}/{total_matsim} ({idx/total_matsim*100:.1f}%)")
        
        volume = row['volume']
        geom = row['geometry']
        coords = parse_linestring(geom)
        if coords and len(coords) >= 2:
            # Vihreä väriskaala: tummempi = enemmän liikennettä, vaaleampi = vähemmän
            # Punainen kun ei liikennettä
            color = get_green_color_for_volume(volume, max_volume)
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,  # Sama paksuus kaikille
                opacity=1.0,  # Ei transparencyä
                popup=folium.Popup(f"Section {row['section_id']}<br>MATSim Volume: {volume:.0f}", max_width=200)
            ).add_to(matsim_layer)
            matsim_count += 1
    
    print(f"Added {matsim_count} MATSim sections (all sections with green color scale)")
    
    # Add Geovelo data - kaikki sectionit vihreällä väriskaalalla
    print("Adding Geovelo data to map...")
    geovelo_count = 0
    total_geovelo = len(geovelo_data)
    
    # Laske maksimivolyymi väriskaalaa varten
    max_volume = geovelo_data['volume'].max() if not geovelo_data.empty else 1
    
    for idx, row in geovelo_data.iterrows():
        if idx % 1000 == 0:
            print(f"  Processing Geovelo: {idx}/{total_geovelo} ({idx/total_geovelo*100:.1f}%)")
        
        volume = row['volume']
        geom = row['geometry']
        coords = parse_linestring(geom)
        if coords and len(coords) >= 2:
            # Vihreä väriskaala: tummempi = enemmän liikennettä, vaaleampi = vähemmän
            color = get_green_color_for_volume(volume, max_volume)
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,  # Sama paksuus kaikille
                opacity=1.0,  # Ei transparencyä
                popup=folium.Popup(f"Geovelo Volume: {volume:.0f}", max_width=200)
            ).add_to(geovelo_layer)
            geovelo_count += 1
    
    print(f"Added {geovelo_count} Geovelo sections (all sections with green color scale)")
    
    # Add all sections layer (without volumes, just geometry)
    print("Adding all sections layer...")
    sections_count = 0
    # Generate 20 vibrant, strong colors
    colors = [
        '#FF0000', '#00FF00', '#0000FF', '#FF00FF', '#00FFFF',
        '#FF8000', '#8000FF', '#FF0080', '#80FF00', '#0080FF',
        '#FF4000', '#4000FF', '#FF0040', '#40FF00', '#0040FF',
        '#CC0000', '#00CC00', '#0000CC', '#CC00CC', '#00CCCC'
    ]
    
    # Create a random color for each section (but consistent per section)
    section_colors = {}
    random.seed(42)  # For reproducibility
    
    total_sections = len(section_graph_filtered)
    for section_idx, (idx, row) in enumerate(section_graph_filtered.iterrows(), 1):
        if section_idx % 1000 == 0:
            print(f"  Processing sections: {section_idx}/{total_sections} ({section_idx/total_sections*100:.1f}%)")
        
        section_id = str(row['id'])
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            # Assign a random color to each section (consistent per section)
            if section_id not in section_colors:
                section_colors[section_id] = random.choice(colors)
            
            color = section_colors[section_id]
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=4,
                opacity=0.8,
                popup=folium.Popup(f"Section ID: {section_id}", max_width=200)
            ).add_to(sections_layer)
            sections_count += 1
    
    print(f"Added {sections_count} sections to all sections layer")
    
    # Add section components layer (OSM-based connectivity)
    print("Analyzing section connectivity based on OSM nodes...")
    component_data = analyze_section_components(section_graph_filtered)
    
    print(f"Found {len(component_data['components'])} connected components")
    print(f"  Largest component: {component_data['largest_component_size']} sections")
    print(f"  Isolated sections: {component_data['isolated_count']} sections")
    
    # Järjestä komponentit koon mukaan (suurimmasta pienimpään)
    sorted_components = sorted(
        component_data['components'].items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    )
    
    # Colors: jokainen komponentti saa oman värinsä
    component_colors = [
        '#FF0000', '#00FF00', '#0000FF', '#FF00FF', '#00FFFF',
        '#FF8000', '#8000FF', '#FF0080', '#80FF00', '#0080FF',
        '#FF4000', '#4000FF', '#FF0040', '#40FF00', '#0040FF',
        '#CC0000', '#00CC00', '#0000CC', '#CC00CC', '#00CCCC'
    ]
    
    components_added = 0
    for comp_idx, (component_id, section_ids) in enumerate(sorted_components):
        if comp_idx == 0:
            # Suurin komponentti aina punainen
            color = '#FF0000'
        else:
            # Muut komponentit saavat värit listasta (alkaen toisesta väristä)
            # comp_idx - 1 koska ensimmäinen väri (punainen) on varattu suurimmalle
            # Käytetään modulo-operaatiota, mutta hypätään ensimmäinen väri yli
            other_colors = component_colors[1:]  # Kaikki värit paitsi punainen
            color = other_colors[(comp_idx - 1) % len(other_colors)]
        
        for section_id in section_ids:
            section_row = section_graph_filtered[section_graph_filtered['id'].astype(str) == str(section_id)]
            if not section_row.empty:
                row = section_row.iloc[0]
                geom = row['geometry']
                coords = parse_linestring(geom)
                if coords and len(coords) >= 2:
                    folium.PolyLine(
                        locations=coords,
                        color=color,
                        weight=4,
                        opacity=0.8,
                        popup=folium.Popup(f"Section {section_id}<br>Component {component_id}<br>Sections: {len(section_ids)}", max_width=200)
                    ).add_to(connected_components_layer)
                    components_added += 1
    
    print(f"Added {components_added} sections to components layer")
    
    # Add largest component only layer
    print("Adding largest component only layer...")
    largest_component_layer = folium.FeatureGroup(name='Largest Component Only', show=False)
    
    if sorted_components:
        largest_component_id, largest_section_ids = sorted_components[0]  # Suurin komponentti on ensimmäinen
        largest_color = '#FF0000'  # Punainen
        
        largest_added = 0
        for section_id in largest_section_ids:
            section_row = section_graph_filtered[section_graph_filtered['id'].astype(str) == str(section_id)]
            if not section_row.empty:
                row = section_row.iloc[0]
                geom = row['geometry']
                coords = parse_linestring(geom)
                if coords and len(coords) >= 2:
                    folium.PolyLine(
                        locations=coords,
                        color=largest_color,
                        weight=4,
                        opacity=0.8,
                        popup=folium.Popup(f"Section {section_id}<br>Largest Component<br>Total sections: {len(largest_section_ids)}", max_width=200)
                    ).add_to(largest_component_layer)
                    largest_added += 1
        
        print(f"Added {largest_added} sections to largest component layer")
    
    # Add layers to map
    matsim_layer.add_to(m)
    geovelo_layer.add_to(m)
    sections_layer.add_to(m)
    connected_components_layer.add_to(m)
    largest_component_layer.add_to(m)
    
    # Add largest component + Geovelo layer
    # Shows only sections from largest component, colored by Geovelo volume
    print("Adding largest component + Geovelo layer...")
    component_data = analyze_section_components(section_graph_filtered)
    sorted_components = sorted(
        component_data['components'].items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    )
    
    if sorted_components:
        largest_component_id, largest_section_ids = sorted_components[0]
        largest_section_ids_set = set(str(sid) for sid in largest_section_ids)
        
        # Get all sections from largest component (from section_graph, not just those with Geovelo data)
        # Then merge with Geovelo data to get volumes
        largest_component_sections = section_graph_filtered[
            section_graph_filtered['id'].astype(str).isin(largest_section_ids_set)
        ].copy()
        
        # Ensure both are strings for merging
        largest_component_sections['id'] = largest_component_sections['id'].astype(str)
        geovelo_data_for_merge = geovelo_data[['section_id', 'volume']].copy()
        geovelo_data_for_merge['section_id'] = geovelo_data_for_merge['section_id'].astype(str)
        
        # Merge with Geovelo data to get volumes
        largest_with_geovelo = largest_component_sections[['id', 'geometry']].merge(
            geovelo_data_for_merge,
            left_on='id',
            right_on='section_id',
            how='left'
        )
        
        # Fill missing volumes with 0 (sections in largest component but no Geovelo data)
        largest_with_geovelo['volume'] = largest_with_geovelo['volume'].fillna(0)
        
        # Calculate max volume for color scale (only from sections with volume > 0)
        volumes_positive = largest_with_geovelo[largest_with_geovelo['volume'] > 0]['volume']
        max_geovelo_volume = volumes_positive.max() if not volumes_positive.empty else 1
        
        largest_geovelo_count = 0
        for idx, row in largest_with_geovelo.iterrows():
            volume = row['volume']
            section_id = str(row['id'])
            geom = row['geometry']
            coords = parse_linestring(geom)
            
            if coords and len(coords) >= 2:
                # Green for sections with traffic, red for zero traffic
                if volume > 0:
                    color = get_green_color_for_volume(volume, max_geovelo_volume)
                else:
                    color = '#FF0000'  # Red for zero traffic
                
                folium.PolyLine(
                    locations=coords,
                    color=color,
                    weight=3,
                    opacity=1.0,
                    popup=folium.Popup(f"Section {section_id}<br>Largest Component<br>Geovelo Volume: {volume:.0f}", max_width=200)
                ).add_to(largest_component_geovelo_layer)
                largest_geovelo_count += 1
        
        print(f"Added {largest_geovelo_count} sections to largest component + Geovelo layer")
        print(f"  Sections with traffic (green): {len(largest_with_geovelo[largest_with_geovelo['volume'] > 0])}")
        print(f"  Sections without traffic (red): {len(largest_with_geovelo[largest_with_geovelo['volume'] == 0])}")
    
    largest_component_geovelo_layer.add_to(m)
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    return m

def main():
    try:
        print("=" * 60)
        print("Creating interactive map visualization")
        print("=" * 60)
        
        # Load data
        matsim_data = load_matsim_data()
        print(f"MATSim data loaded: {len(matsim_data)} sections")
        
        # Calculate total trips for comparison
        matsim_total_trips = matsim_data['volume'].sum()
        print(f"MATSim total trips (sum of sections): {matsim_total_trips:,.0f}")
        
        geovelo_data = load_geovelo_data()
        print(f"Geovelo data loaded: {len(geovelo_data)} sections")
        geovelo_total_trips = geovelo_data['volume'].sum()
        print(f"Geovelo total trips (sum of sections): {geovelo_total_trips:,.0f}")
        
        section_graph = pd.read_csv(SECTION_GRAPH)
        print(f"Section graph loaded: {len(section_graph)} sections")
        
        # Create map
        m = create_map(matsim_data, geovelo_data, section_graph)
        
        # Save to temporary file and open
        print("\nSaving map...")
        output_file = ROOT / "comparison_map.html"
        m.save(str(output_file))
        print(f"Map saved to: {output_file}")
        
        # Convert overlay checkboxes to radio buttons for exclusive layer selection
        print("Converting layer controls to radio buttons...")
        with open(output_file, 'r', encoding='utf-8') as f:
            html_content = f.read()
        
        # Add JavaScript to convert overlay checkboxes to radio buttons
        # This makes only one layer selectable at a time (radio button behavior)
        radio_conversion_script = """
    <script>
    (function() {
        function convertOverlayCheckboxesToRadio() {
            // Find all overlay checkboxes and convert to radio buttons
            const overlaySection = document.querySelector('.leaflet-control-layers-overlays');
            if (overlaySection) {
                const checkboxes = overlaySection.querySelectorAll('input[type="checkbox"]');
                checkboxes.forEach(function(checkbox) {
                    checkbox.type = 'radio';
                    checkbox.name = 'layer_group';
                });
            }
        }
        
        // Run after map is loaded (with retry mechanism)
        function tryConvert() {
            const overlaySection = document.querySelector('.leaflet-control-layers-overlays');
            if (overlaySection && overlaySection.querySelectorAll('input[type="checkbox"]').length > 0) {
                convertOverlayCheckboxesToRadio();
            } else {
                // Retry after a short delay if not ready yet
                setTimeout(tryConvert, 200);
            }
        }
        
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', function() {
                setTimeout(tryConvert, 500);
            });
        } else {
            setTimeout(tryConvert, 500);
        }
    })();
    </script>
"""
        
        # Insert script before closing body tag
        if '</body>' in html_content:
            html_content = html_content.replace('</body>', radio_conversion_script + '\n</body>')
        else:
            html_content += radio_conversion_script
        
        # Write back to file
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        # Verify file was created
        if output_file.exists() and output_file.stat().st_size > 0:
            # Open in browser
            file_url = f"file://{output_file.resolve()}"
            print(f"Opening map in browser: {file_url}")
            try:
                webbrowser.open(file_url)
                print("\nMap opened in browser!")
            except Exception as e:
                print(f"\nCould not open browser automatically: {e}")
                print(f"Please open manually: {output_file.resolve()}")
            
            print("You can toggle between MATSim and Geovelo layers using the layer control.")
        else:
            print(f"ERROR: Map file was not created properly!")
            print(f"File exists: {output_file.exists()}")
            if output_file.exists():
                print(f"File size: {output_file.stat().st_size} bytes")
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

