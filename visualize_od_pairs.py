#!/usr/bin/env python3
"""
Add OD pairs visualization layer to extended network map.
Shows origin points (blue circles) and destination points (black circles).
"""
import pandas as pd
import folium
from pathlib import Path
import webbrowser

ROOT = Path(__file__).resolve().parent

# Input files
OD_PAIRS_FILE = ROOT / "extended_od_pairs.csv"
MAP_FILE = ROOT / "extended_network_map.html"

def add_od_layer_to_map(map_file, od_pairs_file):
    """Add OD pairs layer to existing map."""
    print("=" * 60)
    print("Adding OD pairs layer to map")
    print("=" * 60)
    
    # Load OD pairs
    print(f"\nLoading OD pairs from: {od_pairs_file}")
    od_pairs = pd.read_csv(od_pairs_file)
    print(f"Loaded {len(od_pairs)} OD pairs")
    
    # Load existing map
    print(f"\nLoading existing map: {map_file}")
    with open(map_file, 'r', encoding='utf-8') as f:
        map_html = f.read()
    
    # Create new map (we'll recreate it with OD layer)
    # Calculate center from OD pairs
    all_lats = list(od_pairs['origin_lat']) + list(od_pairs['dest_lat'])
    all_lons = list(od_pairs['origin_lon']) + list(od_pairs['dest_lon'])
    
    center_lat = (min(all_lats) + max(all_lats)) / 2
    center_lon = (min(all_lons) + max(all_lons)) / 2
    
    print(f"Map center: {center_lat:.6f}, {center_lon:.6f}")
    
    # Create map
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles='OpenStreetMap'
    )
    
    # Add existing sections layer (we'll load it from the original visualization)
    # For now, just add OD pairs - user can combine with existing map manually
    
    # Count unique coordinates
    unique_origins = od_pairs[['origin_lon', 'origin_lat']].drop_duplicates()
    unique_dests = od_pairs[['dest_lon', 'dest_lat']].drop_duplicates()
    print(f"\nStatistics:")
    print(f"  Total OD pairs: {len(od_pairs)}")
    print(f"  Unique origin coordinates: {len(unique_origins)}")
    print(f"  Unique destination coordinates: {len(unique_dests)}")
    print(f"  Unique origin nodes: {od_pairs['origin_node_id'].nunique()}")
    print(f"  Unique destination nodes: {od_pairs['dest_node_id'].nunique()}")
    
    # Create origin layer (blue circles)
    print("\nAdding origin points (blue circles)...")
    origin_layer = folium.FeatureGroup(name='Origins (Blue)', show=True)
    
    origin_count = 0
    for idx, row in od_pairs.iterrows():
        folium.CircleMarker(
            location=[row['origin_lat'], row['origin_lon']],
            radius=3,
            popup=folium.Popup(f"Agent {row['agent_id']}<br>Origin<br>Type: {row.get('origin_type', 'unknown')}", max_width=200),
            color='blue',
            fill=True,
            fillColor='blue',
            fillOpacity=0.6,
            weight=1
        ).add_to(origin_layer)
        origin_count += 1
    
    origin_layer.add_to(m)
    print(f"Added {origin_count} origin points (should be {len(od_pairs)})")
    
    # Create destination layer (black circles)
    print("Adding destination points (black circles)...")
    dest_layer = folium.FeatureGroup(name='Destinations (Black)', show=True)
    
    dest_count = 0
    for idx, row in od_pairs.iterrows():
        folium.CircleMarker(
            location=[row['dest_lat'], row['dest_lon']],
            radius=3,
            popup=folium.Popup(f"Agent {row['agent_id']}<br>Destination<br>Type: {row.get('dest_type', 'unknown')}", max_width=200),
            color='black',
            fill=True,
            fillColor='black',
            fillOpacity=0.6,
            weight=1
        ).add_to(dest_layer)
        dest_count += 1
    
    dest_layer.add_to(m)
    print(f"Added {dest_count} destination points (should be {len(od_pairs)})")
    
    # Verify counts
    if origin_count != len(od_pairs) or dest_count != len(od_pairs):
        print(f"\n⚠️  WARNING: Count mismatch!")
        print(f"   Origins: {origin_count} vs expected {len(od_pairs)}")
        print(f"   Destinations: {dest_count} vs expected {len(od_pairs)}")
    else:
        print(f"\n✅ Verified: Both layers have exactly {len(od_pairs)} points")
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    # Add legend
    legend_html = '''
    <div style="position: fixed; 
                bottom: 50px; left: 50px; width: 200px; height: auto; 
                background-color: white; z-index:9999; font-size:14px;
                border:2px solid grey; border-radius:5px; padding: 10px">
    <h4>OD Pairs</h4>
    <p><i class="fa fa-circle" style="color:blue"></i> Origin (Blue)</p>
    <p><i class="fa fa-circle" style="color:black"></i> Destination (Black)</p>
    </div>
    '''
    m.get_root().html.add_child(folium.Element(legend_html))
    
    # Save map
    output_file = ROOT / "extended_network_map_with_od.html"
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
        if not OD_PAIRS_FILE.exists():
            print(f"ERROR: OD pairs file not found: {OD_PAIRS_FILE}")
            print("Please run ExtendedODGenerator first to generate OD pairs.")
            return
        
        add_od_layer_to_map(MAP_FILE, OD_PAIRS_FILE)
        
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

