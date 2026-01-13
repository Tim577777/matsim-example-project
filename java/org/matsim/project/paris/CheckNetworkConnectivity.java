package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.Node;
import org.matsim.core.network.io.MatsimNetworkReader;

import java.util.*;

/**
 * Tool to check network connectivity and validate that the network is ready for simulation.
 * 
 * Checks:
 * - Number of components (should be 1 for fully connected network)
 * - Dead-end nodes
 * - Node and link statistics
 * - Bike mode coverage
 * 
 * Usage:
 *   java org.matsim.project.paris.CheckNetworkConnectivity <network.xml>
 */
public class CheckNetworkConnectivity {

    public static void main(String[] args) {
        if (args.length < 1) {
            System.err.println("Usage: java ...CheckNetworkConnectivity <network.xml>");
            System.err.println("Example: java ...CheckNetworkConnectivity network_sectiongraph_connected.xml");
            System.exit(1);
        }

        String networkPath = args[0];
        System.out.println("=== Network Connectivity Check ===");
        System.out.println("Loading network from: " + networkPath);
        
        // Load network directly (no config needed)
        Network network = org.matsim.core.network.NetworkUtils.createNetwork();
        new MatsimNetworkReader(network).readFile(networkPath);
        
        System.out.println("\n=== Network Statistics ===");
        System.out.println("Nodes: " + network.getNodes().size());
        System.out.println("Links: " + network.getLinks().size());
        
        // Check bike mode coverage
        int linksWithBike = 0;
        for (Link link : network.getLinks().values()) {
            if (link.getAllowedModes().contains("bike")) {
                linksWithBike++;
            }
        }
        System.out.println("Links with bike mode: " + linksWithBike + " / " + network.getLinks().size() + 
                         " (" + (100.0 * linksWithBike / network.getLinks().size()) + "%)");
        
        // Analyze connectivity
        System.out.println("\n=== Connectivity Analysis ===");
        
        // Build connectivity map
        Map<Id<Node>, Set<Id<Node>>> adjacency = new HashMap<>();
        Map<Id<Node>, Integer> inDegree = new HashMap<>();
        Map<Id<Node>, Integer> outDegree = new HashMap<>();
        
        for (Link link : network.getLinks().values()) {
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            
            // Build adjacency for undirected graph (for component finding)
            adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
            adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
            
            // Count degrees
            outDegree.put(from, outDegree.getOrDefault(from, 0) + 1);
            inDegree.put(to, inDegree.getOrDefault(to, 0) + 1);
        }
        
        // Find components using BFS
        Set<Id<Node>> visited = new HashSet<>();
        List<Set<Id<Node>>> components = new ArrayList<>();
        
        for (Node node : network.getNodes().values()) {
            Id<Node> nodeId = node.getId();
            if (!visited.contains(nodeId)) {
                Set<Id<Node>> component = new HashSet<>();
                bfsComponent(nodeId, adjacency, visited, component);
                components.add(component);
            }
        }
        
        System.out.println("Number of components: " + components.size());
        if (components.size() == 1) {
            System.out.println("✓ Network is fully connected!");
        } else {
            System.out.println("✗ Network has " + components.size() + " disconnected components");
            System.out.println("  Component sizes:");
            for (int i = 0; i < Math.min(components.size(), 10); i++) {
                System.out.println("    Component " + (i+1) + ": " + components.get(i).size() + " nodes");
            }
            if (components.size() > 10) {
                System.out.println("    ... and " + (components.size() - 10) + " more components");
            }
        }
        
        // Find dead-end nodes
        List<Node> deadEnds = new ArrayList<>();
        for (Node node : network.getNodes().values()) {
            int in = inDegree.getOrDefault(node.getId(), 0);
            int out = outDegree.getOrDefault(node.getId(), 0);
            if ((in == 0 && out > 0) || (out == 0 && in > 0)) {
                deadEnds.add(node);
            }
        }
        
        System.out.println("\nDead-end nodes: " + deadEnds.size() + " / " + network.getNodes().size() + 
                         " (" + (100.0 * deadEnds.size() / network.getNodes().size()) + "%)");
        
        // Check if network is ready for simulation
        System.out.println("\n=== Validation Result ===");
        boolean isReady = true;
        List<String> issues = new ArrayList<>();
        
        if (components.size() > 1) {
            isReady = false;
            issues.add("Network has " + components.size() + " disconnected components (should be 1)");
        }
        
        if (linksWithBike < network.getLinks().size() * 0.9) {
            isReady = false;
            issues.add("Less than 90% of links have bike mode");
        }
        
        if (network.getLinks().size() == 0) {
            isReady = false;
            issues.add("Network has no links");
        }
        
        if (network.getNodes().size() == 0) {
            isReady = false;
            issues.add("Network has no nodes");
        }
        
        if (isReady) {
            System.out.println("✓ Network is ready for simulation!");
        } else {
            System.out.println("✗ Network has issues:");
            for (String issue : issues) {
                System.out.println("  - " + issue);
            }
        }
        
        System.exit(isReady ? 0 : 1);
    }
    
    /**
     * BFS to find all nodes in a component starting from a given node.
     */
    private static void bfsComponent(Id<Node> start, Map<Id<Node>, Set<Id<Node>>> adjacency, 
                                     Set<Id<Node>> visited, Set<Id<Node>> component) {
        Queue<Id<Node>> queue = new ArrayDeque<>();
        queue.add(start);
        visited.add(start);
        component.add(start);
        
        while (!queue.isEmpty()) {
            Id<Node> current = queue.poll();
            Set<Id<Node>> neighbors = adjacency.getOrDefault(current, Collections.emptySet());
            for (Id<Node> neighbor : neighbors) {
                if (!visited.contains(neighbor)) {
                    visited.add(neighbor);
                    component.add(neighbor);
                    queue.add(neighbor);
                }
            }
        }
    }
}

