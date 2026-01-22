package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.Node;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.population.PopulationUtils;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.*;
import java.util.Queue;
import java.util.ArrayDeque;
import java.util.stream.Collectors;

/**
 * Test version of population generator for 10 agents.
 * Uses OSM_WEIGHTED OD generation logic (same as 20k model).
 */
public class ParisPopulationGeneratorTest {

    private static final String BICYCLE_MODE = "bike";
	
	// Fixed departure time (9 AM)
	private static final double DEPARTURE_TIME = 9 * 3600;
	
	// OSM weight files (for arrondissements 1-12, same as 20k model)
	private static final String ZONE_WEIGHTS_FILE = "osm_zone_weights_extended.csv";
	private static final String NODE_WEIGHTS_FILE = "osm_node_weights_extended.csv";
	
	// Distance decay parameters (same as 20k model)
	private static final double ALPHA_METERS = 3000.0; // Distance decay parameter
	private static final double TARGET_TRIP_DISTANCE_METERS = 2500.0; // Target average trip distance: 2.5 km
	private static final double MIN_TRIP_DISTANCE_METERS = 2000.0; // Minimum trip distance: 2 km

    private final Random random;
	private final OdMode odMode;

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
		Node node;
		double weight;
		
		NodeWeight(Node node, double weight) {
			this.node = node;
			this.weight = weight;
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

	public ParisPopulationGeneratorTest(long seed, OdMode odMode) {
		this.random = new Random(seed);
		this.odMode = odMode;
	}

	public Population generateRandomODPopulationInMemory(Network network, int numAgents) {
		Population population = PopulationUtils.createPopulation(
			org.matsim.core.config.ConfigUtils.createConfig(),
			network
		);

		// Find largest component
		List<Node> validNodes = findLargestComponent(network);
		System.out.println("Largest component contains " + validNodes.size() + " nodes");

		if (validNodes.isEmpty()) {
			throw new RuntimeException("No valid nodes found in largest component");
		}

		PopulationFactory factory = population.getFactory();

		// Load OSM weights if using OSM_WEIGHTED mode
		Map<String, ZoneWeight> zones = Collections.emptyMap();
		Map<String, List<NodeWeight>> zoneNodes = Collections.emptyMap();
		WeightedPicker<ZoneWeight> originPicker = null;
		OdMode effectiveOdMode = odMode;

		if (odMode == OdMode.OSM_WEIGHTED) {
			try {
				zones = loadZones();
				final Map<String, List<NodeWeight>> finalZoneNodes = loadNodeWeights(network, zones, validNodes);
				zoneNodes = finalZoneNodes;
				
				// Filter zones to only those with nodes in largest component
				var availableZones = zones.values().stream()
					.filter(z -> z.oWeight > 0 && finalZoneNodes.containsKey(z.id))
					.collect(Collectors.toList());
				
				if (availableZones.isEmpty()) {
					System.out.println("WARNING: No zones with nodes in largest component found!");
					System.out.println("Falling back to RANDOM_BOX mode");
					effectiveOdMode = OdMode.RANDOM_BOX;
				} else {
					originPicker = buildWeightedPicker(availableZones, z -> z.oWeight);
					System.out.println("OD mode: OSM_WEIGHTED");
					System.out.println("  Available zones: " + availableZones.size() + " (out of " + zones.size() + " total)");
				}
			} catch (Exception e) {
				System.out.println("WARNING: Failed to load OSM weights: " + e.getMessage());
				System.out.println("Falling back to RANDOM_BOX mode");
				effectiveOdMode = OdMode.RANDOM_BOX;
			}
		}

		if (effectiveOdMode == OdMode.RANDOM_BOX) {
			System.out.println("OD mode: RANDOM_BOX");
		}

		// Generate agents
		for (int i = 1; i <= numAgents; i++) {
			Person person = createPerson(factory, i);
			Plan plan;
			if (effectiveOdMode == OdMode.OSM_WEIGHTED) {
				plan = createWeightedODPlan(factory, validNodes, zones, zoneNodes, originPicker);
			} else {
				plan = createRandomODPlan(factory, validNodes);
			}
			person.addPlan(plan);
			population.addPerson(person);
			
			if (i % 10 == 0 || i == numAgents) {
				System.out.println("Generated " + i + " / " + numAgents + " agents");
			}
		}

		return population;
	}

	private Person createPerson(PopulationFactory factory, int id) {
		Person person = factory.createPerson(Id.createPersonId("agent_" + id));
		return person;
	}

	private Plan createWeightedODPlan(
			PopulationFactory factory,
			List<Node> validNodes,
			Map<String, ZoneWeight> zones,
			Map<String, List<NodeWeight>> zoneNodes,
			WeightedPicker<ZoneWeight> originPicker) {
		
		Plan plan = factory.createPlan();

		// Pick origin zone (weighted by o_weight)
		ZoneWeight originZone = originPicker.pick(random);
		Node originNode = pickNodeInZone(originZone, zoneNodes, validNodes);
		
		// Ensure origin node is in largest component
		if (!validNodes.contains(originNode)) {
			originNode = validNodes.get(random.nextInt(validNodes.size()));
		}

		// Pick destination zone with distance decay: P(dest | origin) ∝ dWeight × exp(-distance / alpha)
		WeightedPicker<ZoneWeight> destPicker = buildDestinationPickerWithDistance(originZone, zones);
		ZoneWeight destZone = destPicker.pick(random);
		Node destNode = pickNodeInZone(destZone, zoneNodes, validNodes);
		
		// Ensure destination node is in largest component
		if (!validNodes.contains(destNode)) {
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

		// Activity at origin
		Activity originActivity = factory.createActivityFromCoord("origin", originNode.getCoord());
		originActivity.setEndTime(DEPARTURE_TIME);
		plan.addActivity(originActivity);

		// Leg (trip)
		Leg tripLeg = factory.createLeg(BICYCLE_MODE);
		plan.addLeg(tripLeg);

		// Activity at destination (no end time - final activity)
		Activity destActivity = factory.createActivityFromCoord("destination", destNode.getCoord());
		plan.addActivity(destActivity);

		return plan;
	}

	private Plan createRandomODPlan(PopulationFactory factory, List<Node> validNodes) {
		Plan plan = factory.createPlan();

		// Pick random origin from largest component
		Node originNode = validNodes.get(random.nextInt(validNodes.size()));
		
		// Pick destination that is at least MIN_TRIP_DISTANCE_METERS away
		Node destNode = pickDestinationWithTargetDistance(originNode, validNodes);

		// Activity at origin
		Activity originActivity = factory.createActivityFromCoord("origin", originNode.getCoord());
		originActivity.setEndTime(DEPARTURE_TIME);
		plan.addActivity(originActivity);

		// Leg (trip)
		Leg tripLeg = factory.createLeg(BICYCLE_MODE);
		plan.addLeg(tripLeg);

		// Activity at destination (no end time - final activity)
		Activity destActivity = factory.createActivityFromCoord("destination", destNode.getCoord());
		plan.addActivity(destActivity);

		return plan;
	}

	private WeightedPicker<ZoneWeight> buildDestinationPickerWithDistance(
			ZoneWeight origin,
			Map<String, ZoneWeight> zones) {
		
		List<ZoneWeight> candidates = zones.values().stream()
			.filter(z -> z.dWeight > 0)
			.collect(Collectors.toList());
		
		return buildWeightedPicker(candidates, z -> 
			z.dWeight * Math.exp(-haversineMeters(origin.cx, origin.cy, z.cx, z.cy) / ALPHA_METERS)
		);
	}

	private Node pickNodeInZone(
			ZoneWeight zone,
			Map<String, List<NodeWeight>> zoneNodes,
			List<Node> validNodes) {
		
		var list = zoneNodes.get(zone.id);
		if (list != null && !list.isEmpty()) {
			var picker = buildWeightedPicker(list, nw -> nw.weight);
			return picker.pick(random).node;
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

	/**
	 * Generic weighted picker using cumulative weights.
	 */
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

	/**
	 * Load zones from CSV produced by scripts/prepare_osm_weights.py
	 */
	private Map<String, ZoneWeight> loadZones() throws IOException {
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
		}
		return zones;
	}

	/**
	 * Load node weights; only keep nodes present in MATSim network and largest component.
	 */
	private Map<String, List<NodeWeight>> loadNodeWeights(
			Network network,
			Map<String, ZoneWeight> zones,
			List<Node> validNodes) throws IOException {
		
		Set<Id<Node>> validNodeIds = validNodes.stream()
			.map(Node::getId)
			.collect(Collectors.toSet());
		
		Map<String, List<NodeWeight>> perZone = new HashMap<>();
		try (BufferedReader reader = new BufferedReader(new FileReader(NODE_WEIGHTS_FILE))) {
			reader.readLine(); // skip header
			String line;
			while ((line = reader.readLine()) != null) {
				String[] p = line.split(",");
				if (p.length < 5) continue;
				String nodeId = p[0];
				String zoneId = p[1];
				double weight = Double.parseDouble(p[4]);
				var node = network.getNodes().get(Id.createNodeId(nodeId));
				var zone = zones.get(zoneId);
				if (node == null || zone == null) continue;
				// Only include nodes in largest component
				if (!validNodeIds.contains(node.getId())) continue;
				perZone.computeIfAbsent(zoneId, k -> new ArrayList<>())
					.add(new NodeWeight(node, weight));
			}
		}
		return perZone;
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

	/**
	 * Finds the largest connected component in the network using BFS.
	 */
	private List<Node> findLargestComponent(Network network) {
		// Build adjacency map
		Map<Id<Node>, Set<Id<Node>>> adjacency = new HashMap<>();
		for (org.matsim.api.core.v01.network.Link link : network.getLinks().values()) {
			Id<Node> from = link.getFromNode().getId();
			Id<Node> to = link.getToNode().getId();
			adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
			adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
		}

		// Find all components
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

		// Return largest component as list of nodes
		Set<Id<Node>> largest = components.stream()
			.max(Comparator.comparing(Set::size))
			.orElse(new HashSet<>());
		
		return largest.stream()
			.map(network.getNodes()::get)
			.filter(Objects::nonNull)
			.collect(Collectors.toList());
	}

	private void bfsComponent(
			Id<Node> start,
			Map<Id<Node>, Set<Id<Node>>> adjacency,
			Set<Id<Node>> visited,
			Set<Id<Node>> component) {
		Queue<Id<Node>> queue = new ArrayDeque<>();
		queue.add(start);
		visited.add(start);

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
	}

	public enum OdMode {
		OSM_WEIGHTED,
		RANDOM_BOX
	}
}
