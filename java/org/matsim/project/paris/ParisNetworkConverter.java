package org.matsim.project.paris;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.NetworkFactory;
import org.matsim.api.core.v01.network.Node;
import org.matsim.core.network.NetworkUtils;
import org.matsim.core.utils.geometry.CoordinateTransformation;
import org.matsim.core.utils.geometry.transformations.TransformationFactory;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.*;
import java.util.Queue;
import java.util.ArrayDeque;

/**
 * Converts Paris section graph CSV data to MATSim network format.
 * Filters by arrondissement and creates a basic bicycle network.
 */
public class ParisNetworkConverter {

    private static final double DEFAULT_BICYCLE_SPEED = 4.17; // 15 km/h in m/s
    private static final double DEFAULT_CAPACITY = 1000.0; // vehicles per hour
    private static final String BICYCLE_MODE = "bike";
    
    // Base speed constants for different road types (in m/s)
    private static final double BASE_SPEED_PRIMARY = 5.0; // 18 km/h - primary/secondary/tertiary roads
    private static final double BASE_SPEED_RESIDENTIAL = 3.89; // 14 km/h - residential streets
    private static final double BASE_SPEED_SERVICE = 3.89; // 14 km/h - service roads
    private static final double BASE_SPEED_LIVING_STREET = 3.33; // 12 km/h - living streets
    private static final double BASE_SPEED_PEDESTRIAN = 2.78; // 10 km/h - pedestrian streets
    private static final double BASE_SPEED_CYCLEWAY = 5.56; // 20 km/h - cycleway
    private static final double BASE_SPEED_DEFAULT = 4.17; // 15 km/h - unclassified/default
    
    // Facility bonuses/penalties (in m/s)
    private static final double BONUS_DSC = 0.56; // +2 km/h for dedicated cycle path
    private static final double PENALTY_BICYCLE_NO = -0.28; // -1 km/h for no bicycle facility
    
    // Cyclability bonuses/penalties (in m/s)
    private static final double BONUS_CYCLABILITY_3 = 0.28; // +1 km/h for good infrastructure
    private static final double PENALTY_CYCLABILITY_1 = -0.28; // -1 km/h for poor infrastructure
    
    // Speed limits
    private static final double MIN_SPEED = 2.78; // 10 km/h minimum
    private static final double MAX_SPEED = 5.56; // 20 km/h maximum
    
    // Node merging tolerance: ~10 meters in WGS84 coordinates (approximately 0.0001 degrees)
    private static final double NODE_MERGE_TOLERANCE = 0.0001;
    // Dead-end connection threshold: 50 meters (in meters, not degrees)
    private static final double DEAD_END_CONNECTION_THRESHOLD_METERS = 50.0;

    private final String inputCsvPath;
    private final String outputNetworkPath;
    private final String[] arrondissements;
    private final Map<String, Id<Link>> sectionIdToLinkId = new HashMap<>();
    private final Map<Id<Link>, String> linkIdToSectionId = new HashMap<>(); // Reverse mapping: link -> section
    private final Map<String, Node> coordToNode = new HashMap<>();
    private final Map<String, Node> osmNodeIdToNode = new HashMap<>(); // OSM node ID -> MATSim node
    private final List<Node> allNodes = new ArrayList<>(); // Track all nodes for post-processing
    private int nodeCounter = 1;
    private int linkCounter = 1;

    public ParisNetworkConverter(String inputCsvPath, String outputNetworkPath, String arrondissementsStr) {
        this.inputCsvPath = inputCsvPath;
        this.outputNetworkPath = outputNetworkPath;
        this.arrondissements = arrondissementsStr.split(",");
        // Trim whitespace
        for (int i = 0; i < arrondissements.length; i++) {
            arrondissements[i] = arrondissements[i].trim();
        }
    }

    public void convert() throws IOException {
        Network network = NetworkUtils.createNetwork();
        NetworkFactory factory = network.getFactory();

        // Coordinate transformation: WGS84 to WGS84 (no transformation needed, but set CRS)
        CoordinateTransformation transformation = TransformationFactory.getCoordinateTransformation(
                TransformationFactory.WGS84, TransformationFactory.WGS84);

        System.out.println("Reading CSV file: " + inputCsvPath);
        System.out.println("Filtering for arrondissements: " + String.join(", ", arrondissements));

        try (BufferedReader reader = new BufferedReader(new FileReader(inputCsvPath))) {
            String header = reader.readLine();
            if (header == null) {
                throw new IOException("Empty CSV file");
            }

            String[] headers = parseCsvLine(header);
            int cityNameIndex = findColumnIndex(headers, "city_name");
            int idIndex = findColumnIndex(headers, "id");
            int geometryIndex = findColumnIndex(headers, "geometry");
            int lengthIndex = findColumnIndex(headers, "section_length");
            int nodesIndex = findColumnIndex(headers, "nodes");
            int facilityLeftIndex = findColumnIndex(headers, "facility_left");
            int facilityRightIndex = findColumnIndex(headers, "facility_right");
            int roadTypeIndex = findColumnIndex(headers, "road_type");
            int cyclabilityLeftIndex = findColumnIndex(headers, "cyclability_left");
            int cyclabilityRightIndex = findColumnIndex(headers, "cyclability_right");

            if (cityNameIndex == -1 || idIndex == -1 || geometryIndex == -1 || lengthIndex == -1) {
                throw new IOException("Required columns not found in CSV");
            }

            String line;
            int processedCount = 0;
            int filteredCount = 0;

            while ((line = reader.readLine()) != null) {
                processedCount++;
                if (processedCount % 10000 == 0) {
                    System.out.println("Processed " + processedCount + " lines...");
                }

                String[] fields = parseCsvLine(line);
                if (fields.length <= Math.max(cityNameIndex, Math.max(idIndex, Math.max(geometryIndex, lengthIndex)))) {
                    continue;
                }

                String cityName = fields[cityNameIndex].replace("\"", "");
                boolean found = false;
                for (String arr : arrondissements) {
                    if (cityName.equals(arr)) {
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    continue;
                }

                filteredCount++;
                String sectionId = fields[idIndex].replace("\"", "");
                String geometry = fields[geometryIndex].replace("\"", "");
                String nodesStr = nodesIndex >= 0 ? fields[nodesIndex].replace("\"", "") : "";
                
                // Read section properties for speed calculation
                String facilityLeft = (facilityLeftIndex >= 0 && facilityLeftIndex < fields.length) 
                    ? fields[facilityLeftIndex].replace("\"", "") : "";
                String facilityRight = (facilityRightIndex >= 0 && facilityRightIndex < fields.length) 
                    ? fields[facilityRightIndex].replace("\"", "") : "";
                String roadType = (roadTypeIndex >= 0 && roadTypeIndex < fields.length) 
                    ? fields[roadTypeIndex].replace("\"", "") : "";
                String cyclabilityLeft = (cyclabilityLeftIndex >= 0 && cyclabilityLeftIndex < fields.length) 
                    ? fields[cyclabilityLeftIndex].replace("\"", "") : "";
                String cyclabilityRight = (cyclabilityRightIndex >= 0 && cyclabilityRightIndex < fields.length) 
                    ? fields[cyclabilityRightIndex].replace("\"", "") : "";
                
                // Calculate bicycle speed based on section properties
                double bicycleSpeed = calculateBicycleSpeed(facilityLeft, facilityRight, roadType, 
                                                          cyclabilityLeft, cyclabilityRight);

                // Parse LINESTRING geometry
                List<Coord> coords = parseLinestring(geometry);
                if (coords.size() < 2) {
                    continue; // Skip invalid geometries
                }

                // MUUTOS: Käytä OSM-nodeita jos saatavilla, muuten käytä geometriaa
                List<String> osmNodeIds = parseOsmNodes(nodesStr);
                List<Node> sectionNodes;
                
                if (!osmNodeIds.isEmpty() && osmNodeIds.size() == coords.size()) {
                    // Käytä OSM-nodeita: jokainen OSM-node → MATSim-node
                    sectionNodes = new ArrayList<>();
                    for (int i = 0; i < osmNodeIds.size(); i++) {
                        String osmNodeId = osmNodeIds.get(i);
                        Coord coord = coords.get(i);
                        Node node = getOrCreateNodeByOsmId(network, factory, osmNodeId, coord, transformation);
                        sectionNodes.add(node);
                    }
                } else {
                    // Fallback: käytä geometriaa (kaikki pisteet)
                    sectionNodes = new ArrayList<>();
                    for (Coord coord : coords) {
                        Node node = getOrCreateNode(network, factory, coord, transformation);
                        sectionNodes.add(node);
                    }
                }
                
                if (sectionNodes.size() < 2) {
                    continue; // Skip invalid sections
                }

                // Create links between consecutive nodes in the section
                // Use first link ID for section mapping
                Id<Link> firstLinkId = null;
                
                for (int i = 0; i < sectionNodes.size() - 1; i++) {
                    Node fromNode = sectionNodes.get(i);
                    Node toNode = sectionNodes.get(i + 1);
                    
                    // Calculate segment length
                    double segmentLength = calculateDistance(fromNode.getCoord(), toNode.getCoord());
                    
                    // Create forward link
                    Id<Link> linkId = Id.create("link_" + linkCounter++, Link.class);
                    if (firstLinkId == null) {
                        firstLinkId = linkId;
                    }
                    Link link = factory.createLink(linkId, fromNode, toNode);
                    link.setLength(segmentLength);
                    link.setFreespeed(bicycleSpeed); // Use calculated speed based on section properties
                    link.setCapacity(DEFAULT_CAPACITY);
                    link.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                    network.addLink(link);
                    
                    // Map forward link to section
                    linkIdToSectionId.put(linkId, sectionId);

                    // Create backward link (for bikes)
                    Id<Link> reverseLinkId = Id.create("link_" + linkCounter++ + "_rev", Link.class);
                    Link reverseLink = factory.createLink(reverseLinkId, toNode, fromNode);
                    reverseLink.setLength(segmentLength);
                    reverseLink.setFreespeed(bicycleSpeed); // Use calculated speed based on section properties
                    reverseLink.setCapacity(DEFAULT_CAPACITY);
                    reverseLink.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                    network.addLink(reverseLink);
                    
                    // Map reverse link to same section
                    linkIdToSectionId.put(reverseLinkId, sectionId);
                }
                
                if (firstLinkId != null) {
                    sectionIdToLinkId.put(sectionId, firstLinkId);
                }
            }

            System.out.println("\nCSV processing complete!");
            System.out.println("  Total processed: " + processedCount + " lines");
            System.out.println("  Filtered sections: " + filteredCount);
            System.out.println("  Created nodes: " + network.getNodes().size());
            System.out.println("  Created links: " + network.getLinks().size());
        }

        // Post-processing: Filter to largest component (skip connecting, just keep largest)
        System.out.println("\n========================================");
        System.out.println("Filtering network to largest component");
        System.out.println("========================================");
        System.out.println("Note: Skipping component connection - will keep only largest component");
        filterToLargestComponent(network);

        // Update section mapping to only include sections whose links are still in the network
        System.out.println("\nUpdating section mapping after filtering...");
        Map<String, Id<Link>> filteredSectionMapping = new HashMap<>();
        int originalMappingSize = sectionIdToLinkId.size();
        for (Map.Entry<String, Id<Link>> entry : sectionIdToLinkId.entrySet()) {
            Id<Link> linkId = entry.getValue();
            if (network.getLinks().containsKey(linkId)) {
                // Link still exists in network, keep the mapping
                filteredSectionMapping.put(entry.getKey(), linkId);
            }
            // Otherwise, skip - link was removed during filtering
        }
        sectionIdToLinkId.clear();
        sectionIdToLinkId.putAll(filteredSectionMapping);
        System.out.println("Section mapping updated: " + filteredSectionMapping.size() + " sections (out of " + originalMappingSize + " original)");

        // Set coordinate system
        network.getAttributes().putAttribute("coordinateSystem", TransformationFactory.WGS84);

        // Write network
        System.out.println("Writing network to: " + outputNetworkPath);
        org.matsim.core.network.io.NetworkWriter writer = new org.matsim.core.network.io.NetworkWriter(network);
        writer.write(outputNetworkPath);

        // Write section ID to link ID mapping (include ALL links that map to sections, including reverse links)
        String mappingPath = outputNetworkPath.replace(".xml", "_section_mapping.csv");
        try (java.io.FileWriter mappingWriter = new java.io.FileWriter(mappingPath)) {
            mappingWriter.write("section_id,link_id\n");
            
            // Write all links that map to sections (including reverse links)
            Set<String> writtenSections = new HashSet<>();
            for (Map.Entry<Id<Link>, String> entry : linkIdToSectionId.entrySet()) {
                Id<Link> linkId = entry.getKey();
                String sectionId = entry.getValue();
                
                // Only write if link is still in network (after filtering)
                if (network.getLinks().containsKey(linkId)) {
                    mappingWriter.write(sectionId + "," + linkId + "\n");
                    writtenSections.add(sectionId);
            }
        }
            
            System.out.println("Section mapping written: " + writtenSections.size() + " unique sections, " + 
                linkIdToSectionId.entrySet().stream()
                    .filter(e -> network.getLinks().containsKey(e.getKey()))
                    .count() + " total link-section pairs (including reverse links)");
        }
        System.out.println("Section mapping written to: " + mappingPath);

        System.out.println("Conversion complete!");
    }

    public Map<String, Id<Link>> getSectionIdToLinkIdMapping() {
        return Collections.unmodifiableMap(sectionIdToLinkId);
    }

    private String[] parseCsvLine(String line) {
        List<String> fields = new ArrayList<>();
        boolean inQuotes = false;
        StringBuilder currentField = new StringBuilder();

        for (char c : line.toCharArray()) {
            if (c == '"') {
                inQuotes = !inQuotes;
            } else if (c == ',' && !inQuotes) {
                fields.add(currentField.toString());
                currentField = new StringBuilder();
            } else {
                currentField.append(c);
            }
        }
        fields.add(currentField.toString());
        return fields.toArray(new String[0]);
    }

    private int findColumnIndex(String[] headers, String columnName) {
        for (int i = 0; i < headers.length; i++) {
            if (headers[i].replace("\"", "").equals(columnName)) {
                return i;
            }
        }
        return -1;
    }

    private List<Coord> parseLinestring(String geometry) {
        List<Coord> coords = new ArrayList<>();
        // Parse LINESTRING (lon1 lat1, lon2 lat2, ...)
        String coordsStr = geometry.replace("LINESTRING (", "").replace(")", "").trim();
        String[] coordPairs = coordsStr.split(",");

        for (String pair : coordPairs) {
            pair = pair.trim();
            String[] lonLat = pair.split("\\s+");
            if (lonLat.length >= 2) {
                try {
                    double lon = Double.parseDouble(lonLat[0]);
                    double lat = Double.parseDouble(lonLat[1]);
                    coords.add(new Coord(lon, lat));
                } catch (NumberFormatException e) {
                    // Skip invalid coordinates
                }
            }
        }
        return coords;
    }

    /**
     * Get or create node by OSM node ID. This ensures sections sharing the same OSM node
     * are automatically connected.
     */
    private Node getOrCreateNodeByOsmId(Network network, NetworkFactory factory, String osmNodeId, Coord coord, CoordinateTransformation transformation) {
        // Check if we already have a node for this OSM node ID
        if (osmNodeIdToNode.containsKey(osmNodeId)) {
            return osmNodeIdToNode.get(osmNodeId);
        }
        
        // Create new node
        Coord transformedCoord = transformation.transform(coord);
        Id<Node> nodeId = Id.create("node_osm_" + osmNodeId, Node.class);
        Node node = factory.createNode(nodeId, transformedCoord);
        network.addNode(node);
        allNodes.add(node);
        
        // Store mapping
        osmNodeIdToNode.put(osmNodeId, node);
        String key = String.format("%.6f,%.6f", coord.getX(), coord.getY());
        coordToNode.put(key, node);
        
        return node;
    }
    
    private Node getOrCreateNode(Network network, NetworkFactory factory, Coord coord, CoordinateTransformation transformation) {
        // Find existing node within tolerance (merges nearby nodes)
        Node existingNode = findNearbyNode(network, coord, NODE_MERGE_TOLERANCE);
        
        if (existingNode != null) {
            return existingNode;
        }

        // Create new node
        Coord transformedCoord = transformation.transform(coord);
        Id<Node> nodeId = Id.create("node_" + nodeCounter++, Node.class);
        Node node = factory.createNode(nodeId, transformedCoord);
        network.addNode(node);
        allNodes.add(node);
        
        // Store with rounded key for exact matches
        String key = String.format("%.6f,%.6f", coord.getX(), coord.getY());
        coordToNode.put(key, node);
        
        return node;
    }
    
    /**
     * Parse OSM node IDs from CSV format: {id1,id2,id3,...}
     */
    private List<String> parseOsmNodes(String nodesStr) {
        List<String> nodeIds = new ArrayList<>();
        if (nodesStr == null || nodesStr.isEmpty() || nodesStr.equals("{}")) {
            return nodeIds;
        }
        
        // Remove { and }
        String cleaned = nodesStr.replace("{", "").replace("}", "").trim();
        if (cleaned.isEmpty()) {
            return nodeIds;
        }
        
        // Split by comma
        String[] parts = cleaned.split(",");
        for (String part : parts) {
            part = part.trim();
            if (!part.isEmpty()) {
                nodeIds.add(part);
            }
        }
        
        return nodeIds;
    }
    
    /**
     * Finds a node within the specified tolerance distance.
     * Uses a simple distance check (approximate for small distances).
     */
    private Node findNearbyNode(Network network, Coord coord, double tolerance) {
        for (Node node : network.getNodes().values()) {
            double dx = Math.abs(node.getCoord().getX() - coord.getX());
            double dy = Math.abs(node.getCoord().getY() - coord.getY());
            // Approximate distance check (for small distances, this is close enough)
            if (dx < tolerance && dy < tolerance) {
                double dist = Math.sqrt(dx * dx + dy * dy);
                if (dist < tolerance) {
                    return node;
                }
            }
        }
        return null;
    }
    
    /**
     * Filters network to keep only the largest connected component.
     * Removes all nodes and links that are not in the largest component.
     */
    private void filterToLargestComponent(Network network) {
        System.out.println("Building adjacency map...");
        // Find all components using BFS
        Map<Id<Node>, Set<Id<Node>>> adjacency = new HashMap<>();
        int linkCount = 0;
        int totalLinks = network.getLinks().size();
        for (Link link : network.getLinks().values()) {
            linkCount++;
            if (linkCount % 10000 == 0) {
                System.out.println("  Processing links: " + linkCount + "/" + totalLinks);
            }
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
            adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
        }
        System.out.println("Adjacency map built for " + adjacency.size() + " nodes");
        
        System.out.println("Finding connected components using BFS...");
        List<Set<Id<Node>>> components = new ArrayList<>();
        Set<Id<Node>> visited = new HashSet<>();
        int nodeCount = 0;
        int totalNodes = network.getNodes().size();
        
        for (Node node : network.getNodes().values()) {
            nodeCount++;
            if (nodeCount % 1000 == 0) {
                System.out.println("  Processing nodes: " + nodeCount + "/" + totalNodes + " (found " + components.size() + " components so far)");
            }
            Id<Node> nodeId = node.getId();
            if (!visited.contains(nodeId)) {
                Set<Id<Node>> component = new HashSet<>();
                bfsComponent(nodeId, adjacency, visited, component);
                components.add(component);
                if (components.size() % 10 == 0) {
                    System.out.println("  Found component #" + components.size() + " with " + component.size() + " nodes");
                }
            }
        }
        
        System.out.println("Found " + components.size() + " components total");
        
        if (components.isEmpty()) {
            System.out.println("No components found!");
            return;
        }
        
        System.out.println("Finding largest component...");
        // Find largest component
        Set<Id<Node>> largestComponent = components.get(0);
        int largestSize = largestComponent.size();
        for (int i = 1; i < components.size(); i++) {
            Set<Id<Node>> component = components.get(i);
            if (component.size() > largestSize) {
                largestComponent = component;
                largestSize = component.size();
            }
        }
        
        System.out.println("Largest component contains " + largestComponent.size() + " nodes (out of " + network.getNodes().size() + " total)");
        
        System.out.println("Identifying nodes and links to remove...");
        // Remove all nodes not in largest component
        List<Id<Node>> nodesToRemove = new ArrayList<>();
        int nodeCheckCount = 0;
        for (Node node : network.getNodes().values()) {
            nodeCheckCount++;
            if (nodeCheckCount % 1000 == 0) {
                System.out.println("  Checking nodes: " + nodeCheckCount + "/" + network.getNodes().size());
            }
            if (!largestComponent.contains(node.getId())) {
                nodesToRemove.add(node.getId());
            }
        }
        
        // Remove links connected to removed nodes first
        List<Id<Link>> linksToRemove = new ArrayList<>();
        int linkCheckCount = 0;
        for (Link link : network.getLinks().values()) {
            linkCheckCount++;
            if (linkCheckCount % 10000 == 0) {
                System.out.println("  Checking links: " + linkCheckCount + "/" + network.getLinks().size());
            }
            if (!largestComponent.contains(link.getFromNode().getId()) || 
                !largestComponent.contains(link.getToNode().getId())) {
                linksToRemove.add(link.getId());
            }
        }
        
        System.out.println("Removing " + linksToRemove.size() + " links...");
        int removedLinkCount = 0;
        for (Id<Link> linkId : linksToRemove) {
            removedLinkCount++;
            if (removedLinkCount % 10000 == 0) {
                System.out.println("  Removed links: " + removedLinkCount + "/" + linksToRemove.size());
            }
            network.removeLink(linkId);
        }
        
        System.out.println("Removing " + nodesToRemove.size() + " nodes...");
        int removedNodeCount = 0;
        for (Id<Node> nodeId : nodesToRemove) {
            removedNodeCount++;
            if (removedNodeCount % 1000 == 0) {
                System.out.println("  Removed nodes: " + removedNodeCount + "/" + nodesToRemove.size());
            }
            network.removeNode(nodeId);
        }
        
        System.out.println("Filtering complete!");
        System.out.println("  Removed: " + nodesToRemove.size() + " nodes and " + linksToRemove.size() + " links");
        System.out.println("  Network now contains: " + network.getNodes().size() + " nodes and " + network.getLinks().size() + " links");
        
        // Verify that network has only one component after filtering
        System.out.println("\nVerifying network has only one component after filtering...");
        Map<Id<Node>, Set<Id<Node>>> verifyAdjacency = new HashMap<>();
        for (Link link : network.getLinks().values()) {
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            verifyAdjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
            verifyAdjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
        }
        
        List<Set<Id<Node>>> remainingComponents = new ArrayList<>();
        Set<Id<Node>> verifyVisited = new HashSet<>();
        for (Node node : network.getNodes().values()) {
            Id<Node> nodeId = node.getId();
            if (!verifyVisited.contains(nodeId)) {
                Set<Id<Node>> component = new HashSet<>();
                bfsComponent(nodeId, verifyAdjacency, verifyVisited, component);
                remainingComponents.add(component);
            }
        }
        
        if (remainingComponents.size() > 1) {
            System.err.println("WARNING: Network still contains " + remainingComponents.size() + " components after filtering!");
            System.err.println("  This should not happen - filtering should result in only one component.");
            System.err.println("  Component sizes: " + remainingComponents.stream().map(Set::size).sorted((a, b) -> Integer.compare(b, a)).toList());
            
            // Remove all components except the largest one
            Set<Id<Node>> verifyLargestComponent = remainingComponents.get(0);
            int verifyLargestSize = verifyLargestComponent.size();
            for (int i = 1; i < remainingComponents.size(); i++) {
                Set<Id<Node>> comp = remainingComponents.get(i);
                if (comp.size() > verifyLargestSize) {
                    verifyLargestComponent = comp;
                    verifyLargestSize = comp.size();
                }
            }
            
            System.out.println("Removing " + (remainingComponents.size() - 1) + " additional components...");
            int additionalRemoved = 0;
            for (Set<Id<Node>> comp : remainingComponents) {
                if (comp != verifyLargestComponent) {
                    for (Id<Node> nodeId : comp) {
                        network.removeNode(nodeId);
                        additionalRemoved++;
                    }
                }
            }
            System.out.println("  Removed " + additionalRemoved + " additional nodes from other components");
            System.out.println("  Network now contains: " + network.getNodes().size() + " nodes and " + network.getLinks().size() + " links");
        } else {
            System.out.println("  Verification passed: Network has exactly one component (" + 
                (remainingComponents.isEmpty() ? 0 : remainingComponents.get(0).size()) + " nodes)");
        }
    }
    
    /**
     * Connects network components to create a fully connected network.
     * This ensures MATSim can route through the entire network.
     * 
     * NOTE: This method is currently unused as we filter to largest component instead.
     * Kept for potential future use.
     */
    @SuppressWarnings("unused")
    private void connectNetworkComponents(Network network, NetworkFactory factory) {
        // First, connect dead-end nodes
        connectDeadEndNodes(network, factory);
        
        // Then, connect disconnected components
        connectDisconnectedComponents(network, factory);
    }
    
    /**
     * Connects dead-end nodes to the nearest nodes.
     */
    private void connectDeadEndNodes(Network network, NetworkFactory factory) {
        // Build node connectivity map
        Map<Id<Node>, Integer> inDegree = new HashMap<>();
        Map<Id<Node>, Integer> outDegree = new HashMap<>();
        
        for (Link link : network.getLinks().values()) {
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            outDegree.put(from, outDegree.getOrDefault(from, 0) + 1);
            inDegree.put(to, inDegree.getOrDefault(to, 0) + 1);
        }
        
        // Find dead-end nodes (only incoming OR only outgoing links)
        List<Node> deadEnds = new ArrayList<>();
        for (Node node : network.getNodes().values()) {
            int in = inDegree.getOrDefault(node.getId(), 0);
            int out = outDegree.getOrDefault(node.getId(), 0);
            if ((in == 0 && out > 0) || (out == 0 && in > 0)) {
                deadEnds.add(node);
            }
        }
        
        System.out.println("Found " + deadEnds.size() + " dead-end nodes");
        
        // Connect each dead-end to nearest non-dead-end node
        int connected = 0;
        for (Node deadEnd : deadEnds) {
            Node nearest = findNearestNode(network, deadEnd, deadEnds, DEAD_END_CONNECTION_THRESHOLD_METERS);
            if (nearest != null) {
                // Determine connection direction based on dead-end type
                int in = inDegree.getOrDefault(deadEnd.getId(), 0);
                int out = outDegree.getOrDefault(deadEnd.getId(), 0);
                
                Node fromNode, toNode;
                if (out == 0 && in > 0) {
                    // Dead-end has only incoming links, connect FROM nearest TO dead-end
                    fromNode = nearest;
                    toNode = deadEnd;
                } else {
                    // Dead-end has only outgoing links, connect FROM dead-end TO nearest
                    fromNode = deadEnd;
                    toNode = nearest;
                }
                
                // Create bidirectional connector link
                double distance = calculateDistance(fromNode.getCoord(), toNode.getCoord());
                
                // Create forward link
                Id<Link> linkId1 = Id.create("connector_" + linkCounter++, Link.class);
                Link link1 = factory.createLink(linkId1, fromNode, toNode);
                link1.setLength(distance);
                link1.setFreespeed(DEFAULT_BICYCLE_SPEED);
                link1.setCapacity(DEFAULT_CAPACITY);
                link1.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                network.addLink(link1);
                
                // Create backward link (bidirectional for bikes)
                Id<Link> linkId2 = Id.create("connector_" + linkCounter++, Link.class);
                Link link2 = factory.createLink(linkId2, toNode, fromNode);
                link2.setLength(distance);
                link2.setFreespeed(DEFAULT_BICYCLE_SPEED);
                link2.setCapacity(DEFAULT_CAPACITY);
                link2.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                network.addLink(link2);
                
                connected++;
            }
        }
        
        System.out.println("Connected " + connected + " dead-end nodes to nearest nodes");
        System.out.println("Final network: " + network.getNodes().size() + " nodes, " + network.getLinks().size() + " links");
    }
    
    /**
     * Finds the nearest node to the given node, excluding dead-ends and itself.
     * maxDistance is in meters.
     */
    private Node findNearestNode(Network network, Node target, List<Node> excludeDeadEnds, double maxDistanceMeters) {
        Node nearest = null;
        double minDistance = maxDistanceMeters;
        
        for (Node node : network.getNodes().values()) {
            if (node.getId().equals(target.getId())) {
                continue;
            }
            if (excludeDeadEnds.contains(node)) {
                continue; // Prefer connecting to non-dead-end nodes
            }
            
            double distance = calculateDistance(target.getCoord(), node.getCoord());
            if (distance < minDistance) {
                minDistance = distance;
                nearest = node;
            }
        }
        
        // If no non-dead-end node found within threshold, try dead-ends
        if (nearest == null) {
            for (Node node : excludeDeadEnds) {
                if (node.getId().equals(target.getId())) {
                    continue;
                }
                double distance = calculateDistance(target.getCoord(), node.getCoord());
                if (distance < minDistance) {
                    minDistance = distance;
                    nearest = node;
                }
            }
        }
        
        return nearest;
    }
    
    /**
     * Calculates bicycle speed based on section properties.
     * New logic: road_type sets base speed, facility and cyclability add bonuses/penalties.
     */
    private double calculateBicycleSpeed(String facilityLeft, String facilityRight, 
                                         String roadType, String cyclabilityLeft, String cyclabilityRight) {
        // Step 1: Determine base speed from road_type
        double baseSpeed = BASE_SPEED_DEFAULT; // default 15 km/h
        
        if (roadType != null && !roadType.isEmpty()) {
            switch (roadType.toLowerCase()) {
                case "primary":
                case "secondary":
                case "tertiary":
                    baseSpeed = BASE_SPEED_PRIMARY; // 18 km/h
                    break;
                case "residential":
                    baseSpeed = BASE_SPEED_RESIDENTIAL; // 14 km/h
                    break;
                case "service":
                    baseSpeed = BASE_SPEED_SERVICE; // 14 km/h
                    break;
                case "living_street":
                    baseSpeed = BASE_SPEED_LIVING_STREET; // 12 km/h
                    break;
                case "pedestrian":
                    baseSpeed = BASE_SPEED_PEDESTRIAN; // 10 km/h
                    break;
                case "cycleway":
                    baseSpeed = BASE_SPEED_CYCLEWAY; // 20 km/h
                    break;
                case "unclassified":
                default:
                    baseSpeed = BASE_SPEED_DEFAULT; // 15 km/h
                    break;
            }
        }
        
        // Step 2: Apply facility bonus/penalty
        double facilityBonus = 0.0;
        if ("DSC".equals(facilityLeft) || "DSC".equals(facilityRight)) {
            facilityBonus = BONUS_DSC; // +2 km/h
        } else if ("bicycle_no".equals(facilityLeft) || "bicycle_no".equals(facilityRight)) {
            facilityBonus = PENALTY_BICYCLE_NO; // -1 km/h
        }
        
        // Step 3: Apply cyclability bonus/penalty
        double cyclabilityBonus = 0.0;
        try {
            int cyclability = 2; // default
            if (cyclabilityLeft != null && !cyclabilityLeft.isEmpty()) {
                cyclability = Math.max(cyclability, Integer.parseInt(cyclabilityLeft.trim()));
            }
            if (cyclabilityRight != null && !cyclabilityRight.isEmpty()) {
                cyclability = Math.max(cyclability, Integer.parseInt(cyclabilityRight.trim()));
            }
            
            if (cyclability == 3) {
                cyclabilityBonus = BONUS_CYCLABILITY_3; // +1 km/h
            } else if (cyclability == 1) {
                cyclabilityBonus = PENALTY_CYCLABILITY_1; // -1 km/h
            }
        } catch (NumberFormatException e) {
            // Ignore parsing errors
        }
        
        // Step 4: Calculate final speed and clamp to limits
        double finalSpeed = baseSpeed + facilityBonus + cyclabilityBonus;
        finalSpeed = Math.max(MIN_SPEED, Math.min(MAX_SPEED, finalSpeed));
        
        return finalSpeed;
    }
    
    /**
     * Calculates approximate distance between two coordinates in meters.
     * Uses simplified Haversine approximation for small distances.
     */
    private double calculateDistance(Coord coord1, Coord coord2) {
        double dx = (coord2.getX() - coord1.getX()) * 111320 * Math.cos(Math.toRadians(coord1.getY()));
        double dy = (coord2.getY() - coord1.getY()) * 111320;
        return Math.sqrt(dx * dx + dy * dy);
    }
    
    /**
     * Connects disconnected components by finding the closest pair of nodes
     * from different components and connecting them.
     */
    private void connectDisconnectedComponents(Network network, NetworkFactory factory) {
        // Find all components using BFS
        Map<Id<Node>, Set<Id<Node>>> adjacency = new HashMap<>();
        for (Link link : network.getLinks().values()) {
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
            adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
        }
        
        List<Set<Id<Node>>> components = new ArrayList<>();
        Set<Id<Node>> visited = new HashSet<>();
        
        for (Node node : network.getNodes().values()) {
            Id<Node> nodeId = node.getId();
            if (!visited.contains(nodeId)) {
                Set<Id<Node>> component = new HashSet<>();
                bfsComponent(nodeId, adjacency, visited, component);
                components.add(component);
            }
        }
        
        System.out.println("Found " + components.size() + " components");
        
        if (components.size() <= 1) {
            System.out.println("Network is already fully connected!");
            return;
        }
        
        // Show component sizes
        System.out.println("Component sizes:");
        for (int i = 0; i < Math.min(10, components.size()); i++) {
            System.out.println("  Component " + i + ": " + components.get(i).size() + " nodes");
        }
        if (components.size() > 10) {
            System.out.println("  ... and " + (components.size() - 10) + " more components");
        }
        
        // Connect components by finding closest pairs
        System.out.println("\nConnecting components (this may take a while with " + components.size() + " components)...");
        int connections = 0;
        int iteration = 0;
        while (components.size() > 1) {
            iteration++;
            if (iteration % 10 == 0 || iteration == 1) {
                System.out.println("  Iteration " + iteration + ": " + components.size() + " components remaining, " + connections + " connections made so far");
            }
            
            // Find closest pair of nodes from different components
            double minDistance = Double.MAX_VALUE;
            Node node1 = null;
            Node node2 = null;
            int comp1Idx = -1;
            int comp2Idx = -1;
            
            int compPairCount = 0;
            int totalPairs = (components.size() * (components.size() - 1)) / 2;
            
            for (int i = 0; i < components.size(); i++) {
                for (int j = i + 1; j < components.size(); j++) {
                    compPairCount++;
                    if (compPairCount % 1000 == 0 && iteration == 1) {
                        System.out.println("    Checking component pairs: " + compPairCount + "/" + totalPairs);
                    }
                    Set<Id<Node>> comp1 = components.get(i);
                    Set<Id<Node>> comp2 = components.get(j);
                    
                    // Sample nodes from each component to speed up (check max 100 nodes per component)
                    int sampleSize1 = Math.min(100, comp1.size());
                    int sampleSize2 = Math.min(100, comp2.size());
                    List<Id<Node>> comp1Sample = new ArrayList<>(comp1).subList(0, sampleSize1);
                    List<Id<Node>> comp2Sample = new ArrayList<>(comp2).subList(0, sampleSize2);
                    
                    for (Id<Node> id1 : comp1Sample) {
                        for (Id<Node> id2 : comp2Sample) {
                            Node n1 = network.getNodes().get(id1);
                            Node n2 = network.getNodes().get(id2);
                            if (n1 != null && n2 != null) {
                                double dist = calculateDistance(n1.getCoord(), n2.getCoord());
                                if (dist < minDistance && dist <= DEAD_END_CONNECTION_THRESHOLD_METERS * 2) {
                                    minDistance = dist;
                                    node1 = n1;
                                    node2 = n2;
                                    comp1Idx = i;
                                    comp2Idx = j;
                                }
                            }
                        }
                    }
                }
            }
            
            if (node1 != null && node2 != null) {
                // Create bidirectional connector
                double distance = calculateDistance(node1.getCoord(), node2.getCoord());
                
                Id<Link> linkId1 = Id.create("component_connector_" + linkCounter++, Link.class);
                Link link1 = factory.createLink(linkId1, node1, node2);
                link1.setLength(distance);
                link1.setFreespeed(DEFAULT_BICYCLE_SPEED);
                link1.setCapacity(DEFAULT_CAPACITY);
                link1.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                network.addLink(link1);
                
                Id<Link> linkId2 = Id.create("component_connector_" + linkCounter++, Link.class);
                Link link2 = factory.createLink(linkId2, node2, node1);
                link2.setLength(distance);
                link2.setFreespeed(DEFAULT_BICYCLE_SPEED);
                link2.setCapacity(DEFAULT_CAPACITY);
                link2.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                network.addLink(link2);
                
                // Merge components
                components.get(comp1Idx).addAll(components.get(comp2Idx));
                components.remove(comp2Idx);
                
                // Update adjacency for next iteration
                adjacency.computeIfAbsent(node1.getId(), k -> new HashSet<>()).add(node2.getId());
                adjacency.computeIfAbsent(node2.getId(), k -> new HashSet<>()).add(node1.getId());
                
                connections++;
            } else {
                // No components close enough, increase threshold or stop
                System.out.println("Warning: Some components are too far apart (> " + 
                    (DEAD_END_CONNECTION_THRESHOLD_METERS * 2) + "m) to connect");
                break;
            }
        }
        
        System.out.println("Connected " + connections + " component pairs");
    }
    
    /**
     * BFS to find all nodes in a component.
     */
    private void bfsComponent(Id<Node> start, Map<Id<Node>, Set<Id<Node>>> adjacency, 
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

    public static void main(String[] args) {
        if (args.length < 3) {
            System.out.println("Usage: ParisNetworkConverter <input_csv> <output_network.xml> <arrondissement>");
            System.out.println("Example: ParisNetworkConverter SectionGraphParis.csv scenarios/paris_small/network.xml \"1er Arrondissement\"");
            System.exit(1);
        }

        String inputCsv = args[0];
        String outputNetwork = args[1];
        String arrondissement = args[2];

        try {
            ParisNetworkConverter converter = new ParisNetworkConverter(inputCsv, outputNetwork, arrondissement);
            converter.convert();
            System.out.println("\nSection ID to Link ID mapping size: " + converter.getSectionIdToLinkIdMapping().size());
        } catch (IOException e) {
            System.err.println("Error converting network: " + e.getMessage());
            e.printStackTrace();
            System.exit(1);
        }
    }
}

