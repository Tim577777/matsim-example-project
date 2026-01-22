package org.matsim.project.paris;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.Node;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.network.io.MatsimNetworkReader;
import org.matsim.core.scenario.ScenarioUtils;

import java.io.*;
import java.util.*;
import java.util.stream.Collectors;
import java.util.Queue;
import java.util.ArrayDeque;

/**
 * Generates Origin-Destination pairs for extended network (arr. 1-12) - 30k version.
 * 
 * Origin selection:
 *   - 70% residential buildings
 *   - 30% hotels
 * 
 * Destination selection:
 *   - 40% restaurants/cafes
 *   - 30% tourism attractions
 *   - 30% offices
 * 
 * Outputs CSV file with OD pairs for visualization.
 */
public class ExtendedODGenerator30k {

    private static final String ZONE_WEIGHTS_FILE = "osm_zone_weights_extended.csv";
    private static final String NODE_WEIGHTS_FILE = "osm_node_weights_extended.csv";
    private static final String OUTPUT_OD_FILE = "extended_od_pairs_30k.csv";
    
    private static final int NUM_AGENTS = 30000;
    private static final double ORIGIN_RESIDENTIAL_RATIO = 0.7; // 70% residential
    private static final double ORIGIN_HOTEL_RATIO = 0.3; // 30% hotels
    private static final double DEST_RESTAURANT_RATIO = 0.4; // 40% restaurants
    private static final double DEST_TOURISM_RATIO = 0.3; // 30% tourism
    private static final double DEST_OFFICE_RATIO = 0.3; // 30% offices
    
    // Distance decay parameters for destination selection
    private static final double ALPHA_METERS = 3000.0; // Distance decay parameter
    private static final double TARGET_TRIP_DISTANCE_METERS = 2500.0; // Target average trip distance: 2.5 km (over 2km)
    private static final double MIN_TRIP_DISTANCE_METERS = 2000.0; // Minimum trip distance: 2 km

    private final Random random;
    private Network network;
    private Map<String, ZoneWeight> zones;
    private Map<String, List<NodeWeight>> zoneNodes;
    private List<Node> validNodes;

    static class ZoneWeight {
        String id;
        double cx, cy;
        double oWeight; // Origin weight (residential + hotels)
        double dWeight; // Destination weight (restaurants + tourism + offices)
        
        ZoneWeight(String id, double cx, double cy, double oWeight, double dWeight) {
            this.id = id;
            this.cx = cx;
            this.cy = cy;
            this.oWeight = oWeight;
            this.dWeight = dWeight;
        }
    }

    static class NodeWeight {
        String nodeId;
        String zoneId;
        double lon, lat;
        double weight;
        
        NodeWeight(String nodeId, String zoneId, double lon, double lat, double weight) {
            this.nodeId = nodeId;
            this.zoneId = zoneId;
            this.lon = lon;
            this.lat = lat;
            this.weight = weight;
        }
    }

    static class ODPair {
        int agentId;
        Node originNode;
        String originType;
        Node destNode;
        String destType;
        
        ODPair(int agentId, Node originNode, String originType, Node destNode, String destType) {
            this.agentId = agentId;
            this.originNode = originNode;
            this.originType = originType;
            this.destNode = destNode;
            this.destType = destType;
        }
    }

    static class WeightedPicker<T> {
        private final List<Entry<T>> entries;
        private final double totalWeight;

        static class Entry<T> {
            final T item;
            final double cumulativeWeight;

            Entry(T item, double cumulativeWeight) {
                this.item = item;
                this.cumulativeWeight = cumulativeWeight;
            }
        }

        WeightedPicker(List<Entry<T>> entries, double totalWeight) {
            this.entries = entries;
            this.totalWeight = totalWeight;
        }

        T pick(Random random) {
            if (entries.isEmpty()) {
                throw new IllegalStateException("No items to pick from");
            }
            double r = random.nextDouble() * totalWeight;
            for (Entry<T> entry : entries) {
                if (r <= entry.cumulativeWeight) {
                    return entry.item;
                }
            }
            return entries.get(entries.size() - 1).item;
        }

        double getTotalWeight() {
            return totalWeight;
        }
    }

    public ExtendedODGenerator30k(long seed) {
        this.random = new Random(seed);
    }

    public static void main(String[] args) {
        if (args.length < 1) {
            System.err.println("Usage: ExtendedODGenerator30k <network.xml> [seed]");
            System.exit(1);
        }
        
        String networkPath = args[0];
        long seed = args.length > 1 ? Long.parseLong(args[1]) : System.currentTimeMillis();
        
        ExtendedODGenerator30k generator = new ExtendedODGenerator30k(seed);
        generator.generateODPairs(networkPath);
    }

    public void generateODPairs(String networkPath) {
        System.out.println("=".repeat(60));
        System.out.println("Extended OD Generator for Paris (arr. 1-12) - 30k version");
        System.out.println("=".repeat(60));
        
        // Load network
        System.out.println("\nLoading network: " + networkPath);
        network = loadNetwork(networkPath);
        System.out.println("Network loaded: " + network.getNodes().size() + " nodes, " + network.getLinks().size() + " links");
        
        // Find largest component
        System.out.println("\nFinding largest connected component...");
        validNodes = findLargestComponent(network);
        System.out.println("Largest component: " + validNodes.size() + " nodes");
        
        if (validNodes.isEmpty()) {
            throw new RuntimeException("No valid nodes found in largest component!");
        }
        
        // Load OSM weights
        System.out.println("\nLoading OSM zone weights: " + ZONE_WEIGHTS_FILE);
        zones = loadZones();
        System.out.println("Loaded zones: " + zones.size());
        
        System.out.println("\nLoading OSM node weights: " + NODE_WEIGHTS_FILE);
        zoneNodes = loadNodeWeights();
        System.out.println("Loaded node weights for " + zoneNodes.size() + " zones");
        
        // Filter zones and nodes to largest component
        System.out.println("\nFiltering zones and nodes to largest component...");
        filterToLargestComponent();
        
        // Build origin and destination pickers
        System.out.println("\nBuilding origin and destination pickers...");
        WeightedPicker<ZoneWeight> originPicker = buildOriginPicker();
        System.out.println("Origin zones available: " + originPicker.getTotalWeight());
        
        // Generate OD pairs
        System.out.println("\nGenerating " + NUM_AGENTS + " OD pairs...");
        List<ODPair> odPairs = new ArrayList<>();
        
        for (int i = 0; i < NUM_AGENTS; i++) {
            if ((i + 1) % 1000 == 0) {
                System.out.println("  Generated " + (i + 1) + "/" + NUM_AGENTS + " pairs");
            }
            
            // Pick origin zone (70% residential, 30% hotel)
            ZoneWeight originZone = originPicker.pick(random);
            Node originNode = pickNodeInZone(originZone, zoneNodes, validNodes);
            
            // Ensure origin node is in largest component
            if (!validNodes.contains(originNode)) {
                // Fallback to random node from largest component
                originNode = validNodes.get(random.nextInt(validNodes.size()));
            }
            
            // Pick destination zone with distance decay: P(dest | origin) ∝ dWeight × exp(-distance / alpha)
            // Prefer destinations that are around TARGET_TRIP_DISTANCE_METERS away
            WeightedPicker<ZoneWeight> destPicker = buildDestinationPickerWithDistance(originZone);
            ZoneWeight destZone = destPicker.pick(random);
            Node destNode = pickNodeInZone(destZone, zoneNodes, validNodes);
            
            // Ensure destination node is in largest component
            if (!validNodes.contains(destNode)) {
                // Fallback to random node from largest component
                destNode = validNodes.get(random.nextInt(validNodes.size()));
            }
            
            // Verify minimum distance
            double distance = haversineMeters(
                originNode.getCoord().getX(), originNode.getCoord().getY(),
                destNode.getCoord().getX(), destNode.getCoord().getY()
            );
            
            // If distance is too short, try to find a better destination
            if (distance < MIN_TRIP_DISTANCE_METERS) {
                destNode = pickDestinationWithTargetDistance(originNode, validNodes);
            }
            
            odPairs.add(new ODPair(i + 1, originNode, "origin", destNode, "destination"));
        }
        
        // Calculate and print statistics
        System.out.println("\nCalculating trip distance statistics...");
        double totalDistance = 0.0;
        double minDistance = Double.MAX_VALUE;
        double maxDistance = 0.0;
        int tripsOver2km = 0;
        
        for (ODPair pair : odPairs) {
            double distance = haversineMeters(
                pair.originNode.getCoord().getX(), pair.originNode.getCoord().getY(),
                pair.destNode.getCoord().getX(), pair.destNode.getCoord().getY()
            );
            totalDistance += distance;
            if (distance < minDistance) minDistance = distance;
            if (distance > maxDistance) maxDistance = distance;
            if (distance >= 2000.0) tripsOver2km++;
        }
        
        double avgDistance = totalDistance / odPairs.size();
        System.out.println("Trip distance statistics:");
        System.out.println("  Average distance: " + String.format("%.1f", avgDistance) + " m (" + String.format("%.2f", avgDistance / 1000.0) + " km)");
        System.out.println("  Minimum distance: " + String.format("%.1f", minDistance) + " m");
        System.out.println("  Maximum distance: " + String.format("%.1f", maxDistance) + " m (" + String.format("%.2f", maxDistance / 1000.0) + " km)");
        System.out.println("  Trips over 2km: " + tripsOver2km + " (" + String.format("%.1f", tripsOver2km * 100.0 / odPairs.size()) + "%)");
        
        // Write to CSV
        System.out.println("\nWriting OD pairs to: " + OUTPUT_OD_FILE);
        writeODPairsToCSV(odPairs);
        System.out.println("Done! Generated " + odPairs.size() + " OD pairs");
    }

    private Network loadNetwork(String networkPath) {
        Config config = ConfigUtils.createConfig();
        var scenario = ScenarioUtils.createScenario(config);
        new MatsimNetworkReader(scenario.getNetwork()).readFile(networkPath);
        return scenario.getNetwork();
    }

    private List<Node> findLargestComponent(Network network) {
        Map<Id<Node>, Set<Id<Node>>> adjacency = new HashMap<>();
        
        // Build adjacency map
        for (var link : network.getLinks().values()) {
            Id<Node> from = link.getFromNode().getId();
            Id<Node> to = link.getToNode().getId();
            adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
            adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
        }
        
        Set<Id<Node>> visited = new HashSet<>();
        List<Set<Id<Node>>> components = new ArrayList<>();
        
        for (var node : network.getNodes().values()) {
            Id<Node> nodeId = node.getId();
            if (visited.contains(nodeId)) continue;
            
            Set<Id<Node>> component = new HashSet<>();
            Queue<Id<Node>> queue = new ArrayDeque<>();
            queue.add(nodeId);
            visited.add(nodeId);
            
            while (!queue.isEmpty()) {
                Id<Node> current = queue.poll();
                component.add(current);
                
                Set<Id<Node>> neighbors = adjacency.getOrDefault(current, Collections.emptySet());
                for (Id<Node> neighbor : neighbors) {
                    if (!visited.contains(neighbor)) {
                        visited.add(neighbor);
                        queue.add(neighbor);
                    }
                }
            }
            
            components.add(component);
        }
        
        // Find largest component
        Set<Id<Node>> largest = components.stream()
            .max(Comparator.comparing(Set::size))
            .orElse(Collections.emptySet());
        
        return largest.stream()
            .map(network.getNodes()::get)
            .filter(Objects::nonNull)
            .collect(Collectors.toList());
    }

    private Map<String, ZoneWeight> loadZones() {
        Map<String, ZoneWeight> zones = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(new FileReader(ZONE_WEIGHTS_FILE))) {
            reader.readLine(); // skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] p = line.split(",");
                if (p.length < 9) continue;
                String id = p[0];
                double cx = Double.parseDouble(p[5]);
                double cy = Double.parseDouble(p[6]);
                double oW = Double.parseDouble(p[7]);
                double dW = Double.parseDouble(p[8]);
                ZoneWeight z = new ZoneWeight(id, cx, cy, oW, dW);
                zones.put(id, z);
            }
        } catch (IOException e) {
            throw new RuntimeException("Failed to load zone weights from " + ZONE_WEIGHTS_FILE, e);
        }
        return zones;
    }

    private Map<String, List<NodeWeight>> loadNodeWeights() {
        Map<String, List<NodeWeight>> zoneNodes = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(new FileReader(NODE_WEIGHTS_FILE))) {
            reader.readLine(); // skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] p = line.split(",");
                if (p.length < 5) continue;
                String nodeId = p[0];
                String zoneId = p[1];
                double lon = Double.parseDouble(p[2]);
                double lat = Double.parseDouble(p[3]);
                double weight = Double.parseDouble(p[4]);
                zoneNodes.computeIfAbsent(zoneId, k -> new ArrayList<>())
                    .add(new NodeWeight(nodeId, zoneId, lon, lat, weight));
            }
        } catch (IOException e) {
            throw new RuntimeException("Failed to load node weights from " + NODE_WEIGHTS_FILE, e);
        }
        return zoneNodes;
    }

    private void filterToLargestComponent() {
        Set<Id<Node>> validNodeIds = validNodes.stream()
            .map(Node::getId)
            .collect(Collectors.toSet());
        
        // Filter zoneNodes to only include nodes in largest component
        Map<String, List<NodeWeight>> filteredZoneNodes = new HashMap<>();
        for (var entry : zoneNodes.entrySet()) {
            List<NodeWeight> filtered = entry.getValue().stream()
                .filter(nw -> {
                    var node = network.getNodes().get(Id.createNodeId(nw.nodeId));
                    return node != null && validNodeIds.contains(node.getId());
                })
                .collect(Collectors.toList());
            if (!filtered.isEmpty()) {
                filteredZoneNodes.put(entry.getKey(), filtered);
            }
        }
        zoneNodes = filteredZoneNodes;
    }

    private WeightedPicker<ZoneWeight> buildOriginPicker() {
        List<ZoneWeight> availableZones = zones.values().stream()
            .filter(z -> z.oWeight > 0 && zoneNodes.containsKey(z.id))
            .collect(Collectors.toList());
        
        return buildWeightedPicker(availableZones, z -> z.oWeight);
    }

    private WeightedPicker<ZoneWeight> buildDestinationPickerWithDistance(ZoneWeight origin) {
        List<ZoneWeight> candidates = zones.values().stream()
            .filter(z -> z.dWeight > 0 && zoneNodes.containsKey(z.id))
            .collect(Collectors.toList());
        
        return buildWeightedPicker(candidates, z -> 
            z.dWeight * Math.exp(-haversineMeters(origin.cx, origin.cy, z.cx, z.cy) / ALPHA_METERS)
        );
    }

    private <T> WeightedPicker<T> buildWeightedPicker(Collection<T> items, java.util.function.ToDoubleFunction<T> weightFn) {
        double sum = 0.0;
        List<WeightedPicker.Entry<T>> entries = new ArrayList<>();
        for (T item : items) {
            double w = weightFn.applyAsDouble(item);
            if (w <= 0) continue;
            sum += w;
            entries.add(new WeightedPicker.Entry<>(item, sum));
        }
        if (entries.isEmpty()) {
            throw new IllegalStateException("No items with positive weight to pick from");
        }
        return new WeightedPicker<>(entries, sum);
    }

    private Node pickNodeInZone(ZoneWeight zone, Map<String, List<NodeWeight>> zoneNodes, List<Node> validNodes) {
        var list = zoneNodes.get(zone.id);
        if (list != null && !list.isEmpty()) {
            var picker = buildWeightedPicker(list, nw -> nw.weight);
            var picked = picker.pick(random);
            var node = network.getNodes().get(Id.createNodeId(picked.nodeId));
            if (node != null && validNodes.contains(node)) {
                return node;
            }
        }
        // Fallback: random from valid nodes
        return validNodes.get(random.nextInt(validNodes.size()));
    }

    private Node pickDestinationWithTargetDistance(Node originNode, List<Node> validNodes) {
        List<Node> candidates = new ArrayList<>();
        List<Double> weights = new ArrayList<>();
        
        Coord originCoord = originNode.getCoord();
        
        for (Node node : validNodes) {
            if (node == originNode) continue;
            
            double distance = haversineMeters(
                originCoord.getX(), originCoord.getY(),
                node.getCoord().getX(), node.getCoord().getY()
            );
            
            if (distance >= MIN_TRIP_DISTANCE_METERS) {
                // Weight: prefer nodes around TARGET_TRIP_DISTANCE_METERS
                double diff = Math.abs(distance - TARGET_TRIP_DISTANCE_METERS);
                double sigma = TARGET_TRIP_DISTANCE_METERS * 0.3; // Standard deviation
                double weight = Math.exp(-(diff * diff) / (2 * sigma * sigma));
                
                candidates.add(node);
                weights.add(weight);
            }
        }
        
        if (candidates.isEmpty()) {
            // Fallback: pick any node except origin
            for (Node node : validNodes) {
                if (node != originNode) {
                    candidates.add(node);
                    weights.add(1.0);
                }
            }
        }
        
        // Weighted random selection
        double totalWeight = weights.stream().mapToDouble(Double::doubleValue).sum();
        double randomValue = random.nextDouble() * totalWeight;
        double cumulative = 0.0;
        
        for (int i = 0; i < candidates.size(); i++) {
            cumulative += weights.get(i);
            if (randomValue <= cumulative) {
                return candidates.get(i);
            }
        }
        
        return candidates.get(candidates.size() - 1);
    }

    private double haversineMeters(double lon1, double lat1, double lon2, double lat2) {
        double R = 6371000.0;
        double dLon = Math.toRadians(lon2 - lon1);
        double dLat = Math.toRadians(lat2 - lat1);
        double a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(Math.toRadians(lat1)) * Math.cos(Math.toRadians(lat2)) *
            Math.sin(dLon / 2) * Math.sin(dLon / 2);
        double c = 2 * Math.asin(Math.sqrt(a));
        return R * c;
    }

    private void writeODPairsToCSV(List<ODPair> odPairs) {
        try (PrintWriter writer = new PrintWriter(new FileWriter(OUTPUT_OD_FILE))) {
            writer.println("agent_id,origin_node_id,origin_lon,origin_lat,origin_type,dest_node_id,dest_lon,dest_lat,dest_type");
            for (ODPair pair : odPairs) {
                writer.printf("%d,%s,%.6f,%.6f,%s,%s,%.6f,%.6f,%s%n",
                    pair.agentId,
                    pair.originNode.getId(),
                    pair.originNode.getCoord().getX(),
                    pair.originNode.getCoord().getY(),
                    pair.originType,
                    pair.destNode.getId(),
                    pair.destNode.getCoord().getX(),
                    pair.destNode.getCoord().getY(),
                    pair.destType
                );
            }
        } catch (IOException e) {
            throw new RuntimeException("Failed to write OD pairs to " + OUTPUT_OD_FILE, e);
        }
    }
}
