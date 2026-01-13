#!/usr/bin/env python3
"""
Tool to check network connectivity and validate that the network is ready for simulation.

Checks:
- Number of components (should be 1 for fully connected network)
- Dead-end nodes
- Node and link statistics
- Bike mode coverage

Usage:
    python3 check_network_connectivity.py <network.xml>
"""

import xml.etree.ElementTree as ET
import sys


def check_network_connectivity(network_file):
    print("=== Network Connectivity Check ===")
    print(f"Loading network from: {network_file}\n")
    
    try:
        tree = ET.parse(network_file)
        root = tree.getroot()
        
        # Get all nodes and links
        nodes = {n.get('id'): n for n in root.findall('.//node')}
        links = root.findall('.//link')
        
        print(f"=== Network Statistics ===")
        print(f"Nodes: {len(nodes)}")
        print(f"Links: {len(links)}")
        
        # Check bike mode coverage - check 'modes' attribute (MATSim stores it as 'modes')
        links_with_bike = 0
        for link in links:
            # MATSim stores allowed modes in 'modes' attribute (comma-separated)
            modes_str = link.get('modes', '')
            if 'bike' in modes_str:
                links_with_bike += 1
                continue
            
            # Also check 'allowedModes' attribute (if present)
            allowed_modes_str = link.get('allowedModes', '')
            if 'bike' in allowed_modes_str:
                links_with_bike += 1
                continue
            
            # Check in attributes element
            attributes = link.find('attributes')
            if attributes is not None:
                for attr in attributes.findall('attribute'):
                    if attr.get('name') in ['allowedModes', 'modes']:
                        value = attr.text
                        if value and 'bike' in value:
                            links_with_bike += 1
                            break
        
        print(f"Links with bike mode: {links_with_bike} / {len(links)} ({100.0 * links_with_bike / len(links):.1f}%)")
        
        # Build adjacency map (undirected for component finding)
        adjacency = {}
        in_degree = {}
        out_degree = {}
        
        for link in links:
            from_node = link.get('from')
            to_node = link.get('to')
            
            if from_node not in adjacency:
                adjacency[from_node] = set()
            if to_node not in adjacency:
                adjacency[to_node] = set()
            
            adjacency[from_node].add(to_node)
            adjacency[to_node].add(from_node)
            
            out_degree[from_node] = out_degree.get(from_node, 0) + 1
            in_degree[to_node] = in_degree.get(to_node, 0) + 1
        
        # Find components using BFS
        visited = set()
        components = []
        
        def bfs_component(start, adj, visited_set, component_set):
            queue = [start]
            visited_set.add(start)
            component_set.add(start)
            
            while queue:
                current = queue.pop(0)
                neighbors = adj.get(current, set())
                for neighbor in neighbors:
                    if neighbor not in visited_set:
                        visited_set.add(neighbor)
                        component_set.add(neighbor)
                        queue.append(neighbor)
        
        for node_id in nodes.keys():
            if node_id not in visited:
                component = set()
                bfs_component(node_id, adjacency, visited, component)
                components.append(component)
        
        print(f"\n=== Connectivity Analysis ===")
        print(f"Number of components: {len(components)}")
        if len(components) == 1:
            print("✓ Network is fully connected!")
        else:
            print(f"✗ Network has {len(components)} disconnected components")
            print("  Component sizes:")
            for i, comp in enumerate(components[:10], 1):
                print(f"    Component {i}: {len(comp)} nodes")
            if len(components) > 10:
                print(f"    ... and {len(components) - 10} more components")
        
        # Find dead-end nodes
        dead_ends = []
        for node_id in nodes.keys():
            in_count = in_degree.get(node_id, 0)
            out_count = out_degree.get(node_id, 0)
            if (in_count == 0 and out_count > 0) or (out_count == 0 and in_count > 0):
                dead_ends.append(node_id)
        
        print(f"\nDead-end nodes: {len(dead_ends)} / {len(nodes)} ({100.0 * len(dead_ends) / len(nodes):.1f}%)")
        
        # Validation
        print(f"\n=== Validation Result ===")
        is_ready = True
        issues = []
        
        if len(components) > 1:
            is_ready = False
            issues.append(f"Network has {len(components)} disconnected components (should be 1)")
        
        if links_with_bike < len(links) * 0.9:
            is_ready = False
            issues.append("Less than 90% of links have bike mode")
        
        if len(links) == 0:
            is_ready = False
            issues.append("Network has no links")
        
        if len(nodes) == 0:
            is_ready = False
            issues.append("Network has no nodes")
        
        if is_ready:
            print("✓ Network is ready for simulation!")
            return 0
        else:
            print("✗ Network has issues:")
            for issue in issues:
                print(f"  - {issue}")
            return 1
    
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    network_file = sys.argv[1] if len(sys.argv) > 1 else "network_sectiongraph_connected.xml"
    sys.exit(check_network_connectivity(network_file))

