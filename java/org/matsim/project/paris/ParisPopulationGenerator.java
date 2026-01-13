package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.network.io.MatsimNetworkReader;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.scenario.ScenarioUtils;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.*;
import java.util.stream.Collectors;
import java.util.Queue;
import java.util.ArrayDeque;

/**
 * Generates synthetic cycling population for Paris.
 * 
 * Creates agents with random origin-destination pairs within Paris
 * arrondissements 1-4. All trips use bicycle mode and will be routed
 * through the network by MATSim.
 */
public class ParisPopulationGenerator {

    private static final String BICYCLE_MODE = "bike";
	
	// Fixed departure time (9 AM)
	private static final double DEPARTURE_TIME = 9 * 3600;
	// Number of trips per agent to match Geovelo volume (~39k trips/day / 5000 agents = ~8 trips/agent)
	// Geovelo shows ~1.18M trips/month average, which is ~39k trips/day
	private static final int TRIPS_PER_AGENT = 8;
	private static final double ALPHA_METERS = 2000.0; // sharper decay for distance in OD selection
	private static final double TARGET_TRIP_DISTANCE_METERS = 2000.0; // Target average trip distance: 2 km
	private static final double MIN_TRIP_DISTANCE_METERS = 1000.0; // Minimum trip distance: 1 km

	private static final String ZONE_WEIGHTS_FILE = "osm_zone_weights.csv";
	private static final String NODE_WEIGHTS_FILE = "osm_node_weights.csv";

	public enum OdMode {
		OSM_WEIGHTED,
		RANDOM_BOX
	}
	
    private final Random random;
	private final OdMode odMode;

    public ParisPopulationGenerator(long seed) {
        this(seed, OdMode.OSM_WEIGHTED);
    }

    public ParisPopulationGenerator(long seed, OdMode odMode) {
        this.random = new Random(seed);
		this.odMode = odMode;
    }

	/**
	 * Generates population with random OD pairs and returns it in memory.
	 * All trips are within Paris arrondissements 1-4.
	 */
    public Population generateRandomODPopulationInMemory(String networkPath, int numAgents) {
		Network network = loadNetwork(networkPath);
		return generatePopulationForNetwork(network, numAgents);
	}

	/**
	 * Generates population with random OD pairs using the provided network.
	 * All trips are within Paris arrondissements 1-4.
	 */
	public Population generateRandomODPopulationInMemory(Network network, int numAgents) {
		return generatePopulationForNetwork(network, numAgents);
	}

	/**
	 * Loads network from file.
	 */
	private Network loadNetwork(String networkPath) {
        Config config = ConfigUtils.createConfig();
		var scenario = ScenarioUtils.createScenario(config);
        new MatsimNetworkReader(scenario.getNetwork()).readFile(networkPath);
		return scenario.getNetwork();
	}

	/**
	 * Generates population for the given network.
	 * All agents will use nodes from the largest connected component only.
	 */
	private Population generatePopulationForNetwork(Network network, int numAgents) {
		var allNodes = new ArrayList<org.matsim.api.core.v01.network.Node>(network.getNodes().values());
		if (allNodes.isEmpty()) {
			throw new RuntimeException("No nodes found in network!");
		}

		// Find largest connected component
		System.out.println("Finding largest connected component in network...");
		var largestComponentNodes = findLargestComponent(network);
		System.out.println("Largest component contains " + largestComponentNodes.size() + " nodes (out of " + allNodes.size() + " total)");
		
		if (largestComponentNodes.isEmpty()) {
			throw new RuntimeException("No nodes found in largest component!");
		}

		Map<String, ZoneWeight> zones = Collections.emptyMap();
		Map<String, List<NodeWeight>> zoneNodes = Collections.emptyMap();
		WeightedPicker<ZoneWeight> originPicker = null;
		OdMode effectiveOdMode = odMode; // Use local variable to allow fallback

		if (odMode == OdMode.OSM_WEIGHTED) {
			zones = loadZones();
			// Filter zone nodes to only include those in largest component
			var allZoneNodes = loadNodeWeights(network, zones);
			// Filter zoneNodes to only include nodes in largest component
			var largestComponentNodeIds = new HashSet<Id<org.matsim.api.core.v01.network.Node>>();
			for (var node : largestComponentNodes) {
				largestComponentNodeIds.add(node.getId());
			}
			// Filter zone nodes to only those in largest component
			Map<String, List<NodeWeight>> filteredZoneNodes = new HashMap<>();
			for (var entry : allZoneNodes.entrySet()) {
				var filtered = entry.getValue().stream()
						.filter(nw -> largestComponentNodeIds.contains(nw.node.getId()))
						.collect(Collectors.toList());
				if (!filtered.isEmpty()) {
					filteredZoneNodes.put(entry.getKey(), filtered);
				}
			}
			zoneNodes = filteredZoneNodes;
			
			// Check if we have any zones with nodes after filtering
			var availableZones = zones.values().stream()
					.filter(z -> z.oWeight > 0 && filteredZoneNodes.containsKey(z.id))
					.collect(Collectors.toList());
			
			if (availableZones.isEmpty()) {
				System.out.println("WARNING: No zones with nodes in largest component found!");
				System.out.println("Falling back to RANDOM_BOX mode (random selection from largest component)");
				effectiveOdMode = OdMode.RANDOM_BOX; // Switch to random mode
			} else {
				originPicker = buildWeightedPicker(availableZones, z -> z.oWeight);
				System.out.println("OD mode: OSM_WEIGHTED (restricted to largest component)");
				System.out.println("  Available zones: " + availableZones.size() + " (out of " + zones.size() + " total)");
			}
		}
		
		if (effectiveOdMode == OdMode.RANDOM_BOX) {
			System.out.println("OD mode: RANDOM_BOX (restricted to largest component)");
		}
		
		Config config = ConfigUtils.createConfig();
		Population population = PopulationUtils.createPopulation(config, network);
		PopulationFactory factory = population.getFactory();

		for (int i = 1; i <= numAgents; i++) {
			Person person = createPerson(factory, i);
			Plan plan;
			if (effectiveOdMode == OdMode.OSM_WEIGHTED) {
				plan = createWeightedODPlan(factory, largestComponentNodes, zones, zoneNodes, originPicker);
			} else {
				plan = createRandomODPlan(factory, largestComponentNodes);
			}
			person.addPlan(plan);
			population.addPerson(person);

			if (i % 5000 == 0) {
				System.out.println("Generated " + i + " agents...");
			}
		}

		return population;
	}

	/**
	 * Creates a person with the given ID.
	 */
	private Person createPerson(PopulationFactory factory, int personId) {
		Id<Person> id = Id.createPersonId("person_" + personId);
		return factory.createPerson(id);
	}

	/**
	 * Creates a plan with a random origin-destination trip in bounding box.
	 */
	private Plan createRandomODPlan(PopulationFactory factory, java.util.List<org.matsim.api.core.v01.network.Node> validNodes) {
		Plan plan = factory.createPlan();

		// Create multiple trips per agent to match Geovelo volume
		// Each agent makes TRIPS_PER_AGENT trips throughout the day
		double currentTime = DEPARTURE_TIME;
		double timeBetweenTrips = (24 * 3600 - DEPARTURE_TIME) / TRIPS_PER_AGENT; // Distribute trips over the day
		
		// First trip: pick random origin and destination
		org.matsim.api.core.v01.network.Node tripOriginNode = validNodes.get(random.nextInt(validNodes.size()));
		org.matsim.api.core.v01.network.Node tripDestNode = null;
		
		for (int i = 0; i < TRIPS_PER_AGENT; i++) {
			// For subsequent trips, origin is the previous trip's destination
			if (i > 0) {
				// Previous destination becomes new origin
				tripOriginNode = tripDestNode;
			}
			
			// Pick destination for this trip - prefer nodes that are around TARGET_TRIP_DISTANCE_METERS away
			tripDestNode = pickDestinationWithTargetDistance(tripOriginNode, validNodes);
			
			// Activity at origin
			Activity originActivity = factory.createActivityFromCoord("origin", tripOriginNode.getCoord());
			originActivity.setEndTime(currentTime);
			plan.addActivity(originActivity);
			
			// Leg (trip)
			Leg tripLeg = factory.createLeg(BICYCLE_MODE);
			plan.addLeg(tripLeg);
			
			// Calculate next trip time
			double nextTripTime = currentTime + timeBetweenTrips;
			
			// Activity at destination
			Activity destActivity = factory.createActivityFromCoord("destination", tripDestNode.getCoord());
			// Set endTime for destination activity (except for last trip)
			if (i < TRIPS_PER_AGENT - 1) {
				destActivity.setEndTime(nextTripTime);
			}
			plan.addActivity(destActivity);
			
			// Move to next trip time
			currentTime = nextTripTime;
		}

		return plan;
	}

	/**
	 * Creates a plan using weighted O/D zones and node weights:
	 * Creates a plan using weighted O/D zones and node weights:
	 *   O_i ∝ residential area (o_weight)
	 *   D_j ∝ POI count (d_weight) * exp(-d/alpha)
	 *   Node inside zone weighted by proximity to POI (w_node)
	 */
	private Plan createWeightedODPlan(
			PopulationFactory factory,
			java.util.List<org.matsim.api.core.v01.network.Node> fallbackNodes,
			Map<String, ZoneWeight> zones,
			Map<String, List<NodeWeight>> zoneNodes,
			WeightedPicker<ZoneWeight> originPicker
	) {
		Plan plan = factory.createPlan();

		// Create multiple trips per agent to match Geovelo volume
		// Each agent makes TRIPS_PER_AGENT trips throughout the day
		double currentTime = DEPARTURE_TIME;
		double timeBetweenTrips = (24 * 3600 - DEPARTURE_TIME) / TRIPS_PER_AGENT; // Distribute trips over the day
		
		// First trip: pick random origin and destination
		ZoneWeight tripOriginZone = originPicker.pick(random);
		org.matsim.api.core.v01.network.Node tripOriginNode = pickNodeInZone(tripOriginZone, zoneNodes, fallbackNodes);
		org.matsim.api.core.v01.network.Node tripDestNode = null;
		
		for (int i = 0; i < TRIPS_PER_AGENT; i++) {
			// For subsequent trips, origin is the previous trip's destination
			if (i > 0) {
				// Previous destination becomes new origin
				tripOriginNode = tripDestNode;
				// Update origin zone for destination picker (use zone of the node)
				// For simplicity, keep using the same origin zone picker
			}
			
			// Pick destination for this trip
			WeightedPicker<ZoneWeight> tripDestPicker = buildDestPicker(tripOriginZone, zones.values());
			ZoneWeight tripDestZone = tripDestPicker.pick(random);
			tripDestNode = pickNodeInZone(tripDestZone, zoneNodes, fallbackNodes);
			
			// Activity at origin
			Activity originActivity = factory.createActivityFromCoord("origin", tripOriginNode.getCoord());
			originActivity.setEndTime(currentTime);
			plan.addActivity(originActivity);
			
			// Leg (trip)
			Leg tripLeg = factory.createLeg(BICYCLE_MODE);
			plan.addLeg(tripLeg);
			
			// Calculate next trip time
			double nextTripTime = currentTime + timeBetweenTrips;
			
			// Activity at destination
			Activity destActivity = factory.createActivityFromCoord("destination", tripDestNode.getCoord());
			// Set endTime for destination activity (except for last trip)
			if (i < TRIPS_PER_AGENT - 1) {
				destActivity.setEndTime(nextTripTime);
			}
			plan.addActivity(destActivity);
			
			// Move to next trip time
			currentTime = nextTripTime;
		}

		return plan;
	}

	private WeightedPicker<ZoneWeight> buildDestPicker(ZoneWeight origin, Collection<ZoneWeight> zones) {
		return buildWeightedPicker(
				zones.stream().filter(z -> z.dWeight > 0).collect(Collectors.toList()),
				z -> z.dWeight * Math.exp(-haversineMeters(origin.cx, origin.cy, z.cx, z.cy) / ALPHA_METERS)
		);
	}

	private org.matsim.api.core.v01.network.Node pickNodeInZone(
			ZoneWeight zone,
			Map<String, List<NodeWeight>> zoneNodes,
			java.util.List<org.matsim.api.core.v01.network.Node> fallbackNodes
	) {
		var list = zoneNodes.get(zone.id);
		if (list != null && !list.isEmpty()) {
			var picker = buildWeightedPicker(list, nw -> nw.weight);
			return picker.pick(random).node;
		}
		// fallback: random from full network
		return fallbackNodes.get(random.nextInt(fallbackNodes.size()));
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
	private Map<String, ZoneWeight> loadZones() {
		Map<String, ZoneWeight> zones = new HashMap<>();
		try (BufferedReader reader = new BufferedReader(new FileReader(ZONE_WEIGHTS_FILE))) {
			reader.readLine(); // skip
			String line;
			while ((line = reader.readLine()) != null) {
				String[] p = line.split(",");
				if (p.length < 8) continue;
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
		System.out.println("Loaded zones: " + zones.size());
		return zones;
	}

	/**
	 * Load node weights; only keep nodes present in MATSim network.
	 */
	private Map<String, List<NodeWeight>> loadNodeWeights(Network network, Map<String, ZoneWeight> zones) {
		Map<String, List<NodeWeight>> perZone = new HashMap<>();
		try (BufferedReader reader = new BufferedReader(new FileReader(NODE_WEIGHTS_FILE))) {
			reader.readLine(); // skip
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
				perZone.computeIfAbsent(zoneId, k -> new ArrayList<>())
						.add(new NodeWeight(node, weight));
			}
		} catch (IOException e) {
			throw new RuntimeException("Failed to load node weights from " + NODE_WEIGHTS_FILE, e);
		}
		System.out.println("Loaded node weights for " + perZone.size() + " zones");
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
	 * Picks a destination node that is approximately TARGET_TRIP_DISTANCE_METERS away from origin.
	 * Uses weighted selection where nodes closer to target distance are more likely to be selected.
	 */
	private org.matsim.api.core.v01.network.Node pickDestinationWithTargetDistance(
			org.matsim.api.core.v01.network.Node originNode,
			java.util.List<org.matsim.api.core.v01.network.Node> validNodes) {
		
		Coord originCoord = originNode.getCoord();
		double originLon = originCoord.getX();
		double originLat = originCoord.getY();
		
		// Calculate distances and weights for all candidate nodes
		List<WeightedNode> candidates = new ArrayList<>();
		for (org.matsim.api.core.v01.network.Node candidate : validNodes) {
			Coord destCoord = candidate.getCoord();
			double distance = haversineMeters(originLon, originLat, destCoord.getX(), destCoord.getY());
			
			// Skip nodes that are too close
			if (distance < MIN_TRIP_DISTANCE_METERS) {
				continue;
			}
			
			// Weight: higher for nodes closer to target distance
			// Use Gaussian-like weighting centered at TARGET_TRIP_DISTANCE_METERS
			double diff = Math.abs(distance - TARGET_TRIP_DISTANCE_METERS);
			double sigma = TARGET_TRIP_DISTANCE_METERS * 0.5; // Standard deviation
			double weight = Math.exp(-(diff * diff) / (2 * sigma * sigma));
			
			candidates.add(new WeightedNode(candidate, weight));
		}
		
		// If no suitable candidates found, fall back to random selection from all nodes
		if (candidates.isEmpty()) {
			// Find the farthest node as fallback
			org.matsim.api.core.v01.network.Node farthestNode = null;
			double maxDistance = 0;
			for (org.matsim.api.core.v01.network.Node candidate : validNodes) {
				Coord destCoord = candidate.getCoord();
				double distance = haversineMeters(originLon, originLat, destCoord.getX(), destCoord.getY());
				if (distance > maxDistance) {
					maxDistance = distance;
					farthestNode = candidate;
				}
			}
			return farthestNode != null ? farthestNode : validNodes.get(random.nextInt(validNodes.size()));
		}
		
		// Use weighted random selection
		double totalWeight = 0.0;
		for (WeightedNode wn : candidates) {
			totalWeight += wn.weight;
		}
		
		double randomValue = random.nextDouble() * totalWeight;
		double cumulative = 0.0;
		for (WeightedNode wn : candidates) {
			cumulative += wn.weight;
			if (randomValue <= cumulative) {
				return wn.node;
			}
		}
		
		// Fallback (shouldn't happen)
		return candidates.get(candidates.size() - 1).node;
	}

	private static class WeightedNode {
		final org.matsim.api.core.v01.network.Node node;
		final double weight;

		WeightedNode(org.matsim.api.core.v01.network.Node node, double weight) {
			this.node = node;
			this.weight = weight;
		}
	}

	private static class ZoneWeight {
		final String id;
		final double cx;
		final double cy;
		final double oWeight;
		final double dWeight;

		ZoneWeight(String id, double cx, double cy, double oWeight, double dWeight) {
			this.id = id;
			this.cx = cx;
			this.cy = cy;
			this.oWeight = oWeight;
			this.dWeight = dWeight;
		}
	}

	private static class NodeWeight {
		final org.matsim.api.core.v01.network.Node node;
		final double weight;

		NodeWeight(org.matsim.api.core.v01.network.Node node, double weight) {
			this.node = node;
			this.weight = weight;
		}
	}

	private static class WeightedPicker<T> {
		private final List<Entry<T>> entries;
		private final double total;

		WeightedPicker(List<Entry<T>> entries, double total) {
			this.entries = entries;
			this.total = total;
		}

		T pick(Random rnd) {
			double r = rnd.nextDouble() * total;
			for (Entry<T> e : entries) {
				if (r <= e.cumulative) return e.item;
			}
			return entries.get(entries.size() - 1).item;
		}

		private record Entry<T>(T item, double cumulative) {}
	}

	/**
	 * Finds the largest connected component in the network using BFS.
	 * Returns list of nodes belonging to the largest component.
	 */
	private java.util.List<org.matsim.api.core.v01.network.Node> findLargestComponent(Network network) {
		Set<Id<org.matsim.api.core.v01.network.Node>> visited = new HashSet<>();
		java.util.List<org.matsim.api.core.v01.network.Node> largestComponent = new ArrayList<>();
		
		for (var startNode : network.getNodes().values()) {
			if (visited.contains(startNode.getId())) {
				continue;
			}
			
			// BFS to find all nodes in this component
			java.util.List<org.matsim.api.core.v01.network.Node> component = new ArrayList<>();
			Queue<org.matsim.api.core.v01.network.Node> queue = new ArrayDeque<>();
			queue.add(startNode);
			visited.add(startNode.getId());
			component.add(startNode);
			
			while (!queue.isEmpty()) {
				var currentNode = queue.poll();
				
				// Check outgoing links
				for (var link : currentNode.getOutLinks().values()) {
					var toNode = link.getToNode();
					if (!visited.contains(toNode.getId())) {
						visited.add(toNode.getId());
						component.add(toNode);
						queue.add(toNode);
					}
				}
				
				// Check incoming links (for bidirectional connectivity)
				for (var link : currentNode.getInLinks().values()) {
					var fromNode = link.getFromNode();
					if (!visited.contains(fromNode.getId())) {
						visited.add(fromNode.getId());
						component.add(fromNode);
						queue.add(fromNode);
					}
				}
			}
			
			// Update largest component if this one is bigger
			if (component.size() > largestComponent.size()) {
				largestComponent = component;
			}
		}
		
		return largestComponent;
	}
}
