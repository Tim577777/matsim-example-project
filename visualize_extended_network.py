#!/usr/bin/env python3
"""
Interactive map visualization for extended network (arrondissements 1,2,3,4,5,6,8,9,10,11,12).
Shows all sections in the extended area.
"""
import pandas as pd
import folium
from pathlib import Path
import webbrowser

ROOT = Path(__file__).resolve().parent

# Input files
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
SECTION_MAPPING = ROOT / "network_sectiongraph_extended_section_mapping.csv"

# Target arrondissements for extended network
TARGET_ARR = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement",
    "5e Arrondissement", "6e Arrondissement", "7e Arrondissement", "8e Arrondissement",
    "9e Arrondissement", "10e Arrondissement", "11e Arrondissement", "12e Arrondissement"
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

def create_map(section_graph, sections_in_network):
    """Create interactive map with sections in the network (largest component only)."""
    print("Creating map...")
    
    # Filter to target arrondissements
    arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
    section_graph_filtered = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
    
    # Filter to only sections that are in the network (largest component)
    section_graph_filtered = section_graph_filtered[
        section_graph_filtered['id'].astype(str).isin(sections_in_network)
    ].copy()
    print(f"Filtered to sections in network (largest component): {len(section_graph_filtered)} sections")
    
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
        # Fallback to Paris center
        center_lat, center_lon = 48.8600, 2.3500
        print(f"Using fallback center: {center_lat}, {center_lon}")
    
    # Create base map
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles='OpenStreetMap'
    )
    
    # Create feature group for all sections
    sections_layer = folium.FeatureGroup(name='All Sections in Network (Largest Component)', show=True)
    
    # Generate colors for different arrondissements
    arrondissement_colors = {
        "1er Arrondissement": '#FF0000',  # Red
        "2e Arrondissement": '#00FF00',   # Green
        "3e Arrondissement": '#0000FF',   # Blue
        "4e Arrondissement": '#FF00FF',   # Magenta
        "5e Arrondissement": '#00FFFF',   # Cyan
        "6e Arrondissement": '#FFFF00',   # Yellow
        "7e Arrondissement": '#FFA500',   # Orange
        "8e Arrondissement": '#FF8000',   # Dark Orange
        "9e Arrondissement": '#8000FF',   # Purple
        "10e Arrondissement": '#FF0080',  # Pink
        "11e Arrondissement": '#80FF00',  # Lime
        "12e Arrondissement": '#0080FF',  # Light Blue
    }
    
    print("Adding sections to map...")
    sections_count = 0
    total_sections = len(section_graph_filtered)
    
    for idx, (_, row) in enumerate(section_graph_filtered.iterrows(), 1):
        if idx % 1000 == 0:
            print(f"  Processing sections: {idx}/{total_sections} ({idx/total_sections*100:.1f}%)")
        
        section_id = str(row['id'])
        arrondissement = row[arr_col]
        geom = row['geometry']
        coords = parse_linestring(geom)
        
        if coords and len(coords) >= 2:
            # Get color for this arrondissement
            color = arrondissement_colors.get(arrondissement, '#808080')  # Gray as default
            
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3,
                opacity=0.8,
                popup=folium.Popup(f"Section ID: {section_id}<br>Arrondissement: {arrondissement}", max_width=200)
            ).add_to(sections_layer)
            sections_count += 1
    
    print(f"Added {sections_count} sections to map")
    
    # Add layer to map
    sections_layer.add_to(m)
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    # Add legend
    legend_html = '''
    <div style="position: fixed; 
                bottom: 50px; left: 50px; width: 200px; height: auto; 
                background-color: white; z-index:9999; font-size:14px;
                border:2px solid grey; border-radius:5px; padding: 10px">
    <h4>Arrondissements</h4>
    '''
    for arr, color in arrondissement_colors.items():
        legend_html += f'<p><i class="fa fa-square" style="color:{color}"></i> {arr}</p>'
    legend_html += '</div>'
    m.get_root().html.add_child(folium.Element(legend_html))
    
    return m

def main():
    try:
        print("=" * 60)
        print("Creating extended network visualization")
        print("=" * 60)
        
        # Load section graph
        section_graph = pd.read_csv(SECTION_GRAPH)
        print(f"Section graph loaded: {len(section_graph)} sections")
        
        # Load section mapping to get sections that are in the network
        print("Loading section mapping...")
        mapping = pd.read_csv(SECTION_MAPPING)
        mapping['section_id'] = mapping['section_id'].astype(str)
        sections_in_network = set(mapping['section_id'].astype(str))
        print(f"Sections in network (largest component): {len(sections_in_network)}")
        
        # Filter to target arrondissements
        arr_col = 'arrondissement' if 'arrondissement' in section_graph.columns else 'city_name'
        section_graph_all = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
        print(f"All sections in extended area: {len(section_graph_all)} sections")
        
        # Filter to only sections in network
        section_graph_in_network = section_graph_all[
            section_graph_all['id'].astype(str).isin(sections_in_network)
        ].copy()
        print(f"Sections in network (largest component): {len(section_graph_in_network)} sections")
        
        # Count sections per arrondissement (only in network)
        print("\nSections per arrondissement (in network):")
        for arr in sorted(TARGET_ARR):
            count = len(section_graph_in_network[section_graph_in_network[arr_col] == arr])
            print(f"  {arr}: {count} sections")
        
        # Create map
        m = create_map(section_graph, sections_in_network)
        
        # Save to file
        print("\nSaving map...")
        output_file = ROOT / "extended_network_map.html"
        m.save(str(output_file))
        print(f"Map saved to: {output_file}")
        
        # Open in browser
        file_url = f"file://{output_file.resolve()}"
        print(f"Opening map in browser: {file_url}")
        try:
            webbrowser.open(file_url)
            print("\nMap opened in browser!")
        except Exception as e:
            print(f"\nCould not open browser automatically: {e}")
            print(f"Please open manually: {output_file.resolve()}")
        
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

