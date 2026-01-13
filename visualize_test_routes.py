#!/usr/bin/env python3
"""
Interactive map visualization for test routes (10 agents with long trips).
Shows agent routes in dark green to verify routing logic.
"""
import pandas as pd
import folium
from pathlib import Path
import webbrowser
import gzip
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent

# Input files
MATSIM_TEST_EVENTS = ROOT / "output_test" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"

# Target arrondissements
TARGET_ARR = {"1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"}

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

def extract_agent_routes(events_file, network_file):
    """Extract individual agent routes from MATSim events file.
    Returns a tuple: (agent_routes_dict, link_coords_dict)
    agent_routes_dict: agent_id -> list of (link_id, enter_time) tuples
    """
    print("Extracting agent routes from events file...")
    
    # Extract routes from events
    agent_routes = {}  # agent_id -> list of (link_id, enter_time) tuples
    
    if not events_file.exists():
        print(f"Warning: Events file not found: {events_file}")
        return {}, {}
    
    try:
        with gzip.open(events_file, 'rb') as f:
            for event, elem in ET.iterparse(f, events=('end',)):
                if elem.tag == 'event':
                    event_type = elem.get('type')
                    # MATSim uses 'entered link' (lowercase with space) and 'vehicle' attribute
                    if event_type == 'entered link' or event_type == 'enteredLink':
                        # Try vehicle first (for bike mode), then person
                        agent_id = elem.get('vehicle') or elem.get('person')
                        link_id = elem.get('link')
                        time = float(elem.get('time'))
                        
                        if agent_id and link_id:
                            # Extract person ID from vehicle ID (format: bike_agent_1)
                            if agent_id.startswith('bike_'):
                                agent_id = agent_id.replace('bike_', '')
                            
                            if agent_id not in agent_routes:
                                agent_routes[agent_id] = []
                            agent_routes[agent_id].append((link_id, time))
                elem.clear()
    except Exception as e:
        print(f"Warning: Could not fully process events file: {e}")
        return {}, {}
    
    # Sort routes by time for each agent
    for agent_id in agent_routes:
        agent_routes[agent_id].sort(key=lambda x: x[1])
    
    print(f"Extracted routes for {len(agent_routes)} agents")
    return agent_routes, {}

def create_test_routes_map(test_routes_data):
    """Create interactive map showing test routes."""
    print("Creating test routes map...")
    
    # Load section graph for center calculation
    section_graph = pd.read_csv(SECTION_GRAPH)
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
    
    # Add JavaScript to dynamically adjust line weight based on zoom level
    zoom_script = """
    <script>
    (function() {
        var map = null;
        
        function adjustLineWeights() {
            if (!map) {
                // Wait for map to be available
                setTimeout(adjustLineWeights, 100);
                return;
            }
            
            var zoom = map.getZoom();
            var weight = 8; // Base weight
            
            // Increase weight with zoom level
            if (zoom >= 16) {
                weight = 12;
            } else if (zoom >= 15) {
                weight = 10;
            } else if (zoom >= 14) {
                weight = 8;
            } else {
                weight = 6;
            }
            
            // Update all polylines in the test routes layer
            map.eachLayer(function(layer) {
                if (layer instanceof L.Polyline && layer.options.color) {
                    // Check if it's a test route (has dark colors)
                    var colors = ['#004d00', '#4d0000', '#00004d', '#4d004d', '#004d4d', 
                                  '#4d4d00', '#800000', '#000080', '#800080', '#008080'];
                    if (colors.includes(layer.options.color)) {
                        layer.setStyle({weight: weight});
                    }
                }
            });
        }
        
        // Wait for map to be initialized
        window.addEventListener('load', function() {
            setTimeout(function() {
                // Find the map instance
                var mapDiv = document.querySelector('.leaflet-container');
                if (mapDiv && mapDiv._leaflet_id) {
                    map = window[mapDiv._leaflet_id];
                    if (map) {
                        map.on('zoomend', adjustLineWeights);
                        adjustLineWeights();
                    }
                }
            }, 1000);
        });
    })();
    </script>
"""
    
    # Create feature group for test routes
    test_routes_layer = folium.FeatureGroup(name='Test Routes (10 Agents)', show=True)
    
    # Add test routes layer (10 agents with long trips)
    if test_routes_data is not None and len(test_routes_data[0]) > 0:
        print("Adding test routes layer (10 agents)...")
        agent_routes, link_coords = test_routes_data
        
        # Load network XML to get link coordinates
        try:
            import xml.etree.ElementTree as ET_net
            network_tree = ET_net.parse(ROOT / "network_sectiongraph_connected.xml")
            network_root = network_tree.getroot()
            
            # Build link -> from/to node IDs mapping
            link_nodes = {}
            for link_elem in network_root.findall('.//link'):
                link_id = link_elem.get('id')
                from_node_id = link_elem.get('from')
                to_node_id = link_elem.get('to')
                link_nodes[link_id] = (from_node_id, to_node_id)
            
            # Build node -> coordinates mapping
            node_coords = {}
            for node_elem in network_root.findall('.//node'):
                node_id = node_elem.get('id')
                x = float(node_elem.get('x'))
                y = float(node_elem.get('y'))
                node_coords[node_id] = (x, y)
            
            # Define dark colors for each agent (10 different dark colors)
            dark_colors = [
                '#004d00',  # Dark green
                '#4d0000',  # Dark red
                '#00004d',  # Dark blue
                '#4d004d',  # Dark purple
                '#004d4d',  # Dark cyan
                '#4d4d00',  # Dark yellow/olive
                '#800000',  # Maroon
                '#000080',  # Navy
                '#800080',  # Purple
                '#008080'   # Teal
            ]
            
            # Count how many agents use each link
            link_usage_count = {}
            for agent_id, route_links in agent_routes.items():
                for link_id, _ in route_links:
                    link_usage_count[link_id] = link_usage_count.get(link_id, 0) + 1
            
            # For each link, track which agents use it and their position in the offset
            link_to_agents = {}
            agent_list = list(agent_routes.items())
            for agent_idx, (agent_id, route_links) in enumerate(agent_list):
                for link_id, _ in route_links:
                    if link_id not in link_to_agents:
                        link_to_agents[link_id] = []
                    link_to_agents[link_id].append((agent_id, agent_idx))
            
            # Draw routes for each agent with offset for overlapping links
            routes_added = 0
            for agent_idx, (agent_id, route_links) in enumerate(agent_list):
                if not route_links:
                    continue
                
                # Assign color based on agent index
                agent_color = dark_colors[agent_idx % len(dark_colors)]
                
                # Build coordinates for this route with offset
                route_coords = []
                prev_to_coord = None
                for link_id, _ in route_links:
                    if link_id in link_nodes:
                        from_node_id, to_node_id = link_nodes[link_id]
                        if from_node_id in node_coords and to_node_id in node_coords:
                            from_coord = node_coords[from_node_id]
                            to_coord = node_coords[to_node_id]
                            
                            # Calculate offset for this link if multiple agents use it
                            offset_distance = 0.0  # in degrees (approximately meters)
                            if link_id in link_to_agents:
                                agents_on_link = link_to_agents[link_id]
                                # Find this agent's position in the list
                                agent_position = next((i for i, (aid, _) in enumerate(agents_on_link) if aid == agent_id), 0)
                                total_agents_on_link = len(agents_on_link)
                                
                                # Calculate offset: center around 0, spread agents evenly
                                # Offset in meters, convert to approximate degrees (1 degree ≈ 111km)
                                offset_meters = (agent_position - (total_agents_on_link - 1) / 2.0) * 3.0  # 3 meters per agent
                                offset_distance = offset_meters / 111000.0  # Convert to degrees
                            
                            # Calculate perpendicular vector for offset
                            dx = to_coord[0] - from_coord[0]
                            dy = to_coord[1] - from_coord[1]
                            length = (dx**2 + dy**2)**0.5
                            
                            if length > 0:
                                # Perpendicular vector (rotate 90 degrees)
                                perp_x = -dy / length
                                perp_y = dx / length
                                
                                # Apply offset
                                from_coord_offset = (from_coord[0] + perp_x * offset_distance, from_coord[1] + perp_y * offset_distance)
                                to_coord_offset = (to_coord[0] + perp_x * offset_distance, to_coord[1] + perp_y * offset_distance)
                            else:
                                from_coord_offset = from_coord
                                to_coord_offset = to_coord
                            
                            # Convert to [lat, lon] for Folium (y=lat, x=lon)
                            from_latlon = [from_coord_offset[1], from_coord_offset[0]]
                            to_latlon = [to_coord_offset[1], to_coord_offset[0]]
                            
                            # Add from coordinate if it's the first link or different from previous to
                            if prev_to_coord is None or from_latlon != prev_to_coord:
                                route_coords.append(from_latlon)
                            
                            # Always add to coordinate
                            route_coords.append(to_latlon)
                            prev_to_coord = to_latlon
                
                # Draw route with agent-specific color and thicker line
                if len(route_coords) >= 2:
                    folium.PolyLine(
                        locations=route_coords,
                        color=agent_color,
                        weight=8,  # Increased from 4 to 8 for better visibility
                        opacity=0.9,
                        popup=folium.Popup(f"Agent {agent_id}<br>Route length: {len(route_links)} links<br>Color: {agent_color}", max_width=200)
                    ).add_to(test_routes_layer)
                    routes_added += 1
            
            print(f"Added {routes_added} agent routes to test routes layer")
        except Exception as e:
            print(f"Warning: Could not add test routes: {e}")
            import traceback
            traceback.print_exc()
    
    # Add test_routes_layer to map
    test_routes_layer.add_to(m)
    
    # Add layer control
    folium.LayerControl().add_to(m)
    
    return m

def main():
    try:
        print("=" * 60)
        print("Creating test routes map visualization")
        print("=" * 60)
        
        # Load test routes if available
        test_routes_data = None
        if MATSIM_TEST_EVENTS.exists():
            try:
                print("Loading test routes from events file...")
                test_routes_data = extract_agent_routes(MATSIM_TEST_EVENTS, ROOT / "network_sectiongraph_connected.xml")
                if test_routes_data and len(test_routes_data[0]) > 0:
                    print(f"Loaded routes for {len(test_routes_data[0])} agents")
                else:
                    print("No routes found in test events file")
                    test_routes_data = None
            except Exception as e:
                print(f"Warning: Could not load test routes: {e}")
                import traceback
                traceback.print_exc()
                test_routes_data = None
        else:
            print(f"Test events file not found: {MATSIM_TEST_EVENTS}")
            return
        
        if test_routes_data is None or len(test_routes_data[0]) == 0:
            print("ERROR: No test routes data available!")
            return
        
        # Create map
        m = create_test_routes_map(test_routes_data)
        
        # Save to file and open
        print("\nSaving map...")
        output_file = ROOT / "test_routes_map.html"
        m.save(str(output_file))
        print(f"Map saved to: {output_file}")
        
        # Add zoom-based weight adjustment script to HTML
        if output_file.exists():
            with open(output_file, 'r', encoding='utf-8') as f:
                html_content = f.read()
            
            # Add zoom script before closing body tag
            zoom_script = """
    <script>
    (function() {
        function adjustLineWeights() {
            // Find map instance - try multiple methods
            var map = null;
            
            // Method 1: Try to find map from window object
            for (var key in window) {
                if (window[key] instanceof L.Map) {
                    map = window[key];
                    break;
                }
            }
            
            // Method 2: Try from container
            if (!map) {
                var mapContainer = document.querySelector('.leaflet-container');
                if (mapContainer && mapContainer._leaflet_id) {
                    var mapId = mapContainer._leaflet_id;
                    if (window[mapId] instanceof L.Map) {
                        map = window[mapId];
                    }
                }
            }
            
            if (!map) {
                setTimeout(adjustLineWeights, 100);
                return;
            }
            
            var zoom = map.getZoom();
            var weight = 8; // Base weight
            
            // Increase weight with zoom level
            if (zoom >= 16) {
                weight = 14;
            } else if (zoom >= 15) {
                weight = 12;
            } else if (zoom >= 14) {
                weight = 10;
            } else if (zoom >= 13) {
                weight = 8;
            } else {
                weight = 6;
            }
            
            // Update all polylines in test routes (dark colors)
            var darkColors = ['#004d00', '#4d0000', '#00004d', '#4d004d', '#004d4d', 
                             '#4d4d00', '#800000', '#000080', '#800080', '#008080'];
            
            map.eachLayer(function(layer) {
                if (layer instanceof L.Polyline && layer.options && layer.options.color) {
                    if (darkColors.includes(layer.options.color)) {
                        layer.setStyle({weight: weight});
                    }
                }
            });
        }
        
        // Wait for map to load
        window.addEventListener('load', function() {
            setTimeout(function() {
                // Find map instance
                var map = null;
                for (var key in window) {
                    if (window[key] instanceof L.Map) {
                        map = window[key];
                        break;
                    }
                }
                
                if (map) {
                    map.on('zoomend', adjustLineWeights);
                    map.on('zoom', adjustLineWeights);
                    adjustLineWeights();
                } else {
                    // Retry after delay
                    setTimeout(function() {
                        adjustLineWeights();
                        var mapContainer = document.querySelector('.leaflet-container');
                        if (mapContainer) {
                            var mapId = Object.keys(window).find(function(key) {
                                return window[key] instanceof L.Map;
                            });
                            if (mapId) {
                                var map = window[mapId];
                                map.on('zoomend', adjustLineWeights);
                                map.on('zoom', adjustLineWeights);
                                adjustLineWeights();
                            }
                        }
                    }, 500);
                }
            }, 1000);
        });
    })();
    </script>
"""
            
            if '</body>' in html_content:
                html_content = html_content.replace('</body>', zoom_script + '\n</body>')
            else:
                html_content += zoom_script
            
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
            
            print("Test routes are shown with different dark colors for each agent.")
            print("Lines are thicker (weight=8) and adjust based on zoom level (6-14).")
            print("Overlapping routes are offset to show side-by-side (3m per agent).")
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

