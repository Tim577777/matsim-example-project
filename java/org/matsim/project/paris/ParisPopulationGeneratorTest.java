package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.population.PopulationUtils;

import java.util.*;
import java.util.Queue;
import java.util.ArrayDeque;

/**
 * Test version of population generator for 10 agents with long trips.
 * Based on ParisPopulationGenerator but modified for testing routing logic.
 */
public class ParisPopulationGeneratorTest {

    private static final String BICYCLE_MODE = "bike";
	
	// Fixed departure time (9 AM)
	private static final double DEPARTURE_TIME = 9 * 3600;
	// Long trip distances: 5-10 km
	private static final double TARGET_TRIP_DISTANCE_METERS = 7000.0; // Target: 7 km
	private static final double MIN_TRIP_DISTANCE_METERS = 5000.0; // Minimum: 5 km
	private static final double MAX_TRIP_DISTANCE_METERS = 10000.0; // Maximum: 10 km

    private final Random random;

	public ParisPopulationGeneratorTest(long seed, OdMode odMode) {
		this.random = new Random(seed);
		// odMode parameter kept for API compatibility but not used in test version
	}

	public Population generateRandomODPopulationInMemory(Network network, int numAgents) {
		Population population = PopulationUtils.createPopulation(
			org.matsim.core.config.ConfigUtils.createConfig(),
			network
		);

		// Find largest component
		Set<Id<org.matsim.api.core.v01.network.Node>> largestComponentNodes = findLargestComponent(network);
		System.out.println("Largest component contains " + largestComponentNodes.size() + " nodes");

		// Convert to list for random selection
		List<org.matsim.api.core.v01.network.Node> validNodes = new ArrayList<>();
		for (Id<org.matsim.api.core.v01.network.Node> nodeId : largestComponentNodes) {
			validNodes.add(network.getNodes().get(nodeId));
		}

		if (validNodes.isEmpty()) {
			throw new RuntimeException("No valid nodes found in largest component");
		}

		PopulationFactory factory = population.getFactory();

		// Generate agents with long trips
		for (int i = 1; i <= numAgents; i++) {
			Person person = createPerson(factory, i);
			Plan plan = createLongTripPlan(factory, validNodes);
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

	private Plan createLongTripPlan(PopulationFactory factory, List<org.matsim.api.core.v01.network.Node> validNodes) {
		Plan plan = factory.createPlan();

		// Pick random origin from largest component
		org.matsim.api.core.v01.network.Node originNode = validNodes.get(random.nextInt(validNodes.size()));
		
		// Pick destination that is far away (5-10 km)
		org.matsim.api.core.v01.network.Node destNode = pickLongDistanceDestination(originNode, validNodes);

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

	/**
	 * Picks a destination node that is 5-10 km away from origin.
	 */
	private org.matsim.api.core.v01.network.Node pickLongDistanceDestination(
			org.matsim.api.core.v01.network.Node originNode,
			List<org.matsim.api.core.v01.network.Node> validNodes) {
		
		List<org.matsim.api.core.v01.network.Node> candidates = new ArrayList<>();
		List<Double> weights = new ArrayList<>();
		
		Coord originCoord = originNode.getCoord();
		
		for (org.matsim.api.core.v01.network.Node node : validNodes) {
			if (node == originNode) continue;
			
			Coord destCoord = node.getCoord();
			double dx = destCoord.getX() - originCoord.getX();
			double dy = destCoord.getY() - originCoord.getY();
			double distance = Math.sqrt(dx * dx + dy * dy);
			
			// Only consider nodes within 5-10 km range
			if (distance >= MIN_TRIP_DISTANCE_METERS && distance <= MAX_TRIP_DISTANCE_METERS) {
				// Weight: prefer nodes around TARGET_TRIP_DISTANCE_METERS
				double diff = Math.abs(distance - TARGET_TRIP_DISTANCE_METERS);
				double sigma = TARGET_TRIP_DISTANCE_METERS * 0.3; // Standard deviation
				double weight = Math.exp(-(diff * diff) / (2 * sigma * sigma));
				
				candidates.add(node);
				weights.add(weight);
			}
		}
		
		if (candidates.isEmpty()) {
			// Fallback: pick any node that is at least MIN_TRIP_DISTANCE_METERS away
			for (org.matsim.api.core.v01.network.Node node : validNodes) {
				if (node == originNode) continue;
				Coord destCoord = node.getCoord();
				double dx = destCoord.getX() - originCoord.getX();
				double dy = destCoord.getY() - originCoord.getY();
				double distance = Math.sqrt(dx * dx + dy * dy);
				if (distance >= MIN_TRIP_DISTANCE_METERS) {
					candidates.add(node);
					weights.add(1.0);
				}
			}
		}
		
		if (candidates.isEmpty()) {
			// Last resort: pick any node except origin
			for (org.matsim.api.core.v01.network.Node node : validNodes) {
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
	 * Finds the largest connected component in the network using BFS.
	 */
	private Set<Id<org.matsim.api.core.v01.network.Node>> findLargestComponent(Network network) {
		// Build adjacency map
		Map<Id<org.matsim.api.core.v01.network.Node>, Set<Id<org.matsim.api.core.v01.network.Node>>> adjacency = new HashMap<>();
		for (org.matsim.api.core.v01.network.Link link : network.getLinks().values()) {
			Id<org.matsim.api.core.v01.network.Node> from = link.getFromNode().getId();
			Id<org.matsim.api.core.v01.network.Node> to = link.getToNode().getId();
			adjacency.computeIfAbsent(from, k -> new HashSet<>()).add(to);
			adjacency.computeIfAbsent(to, k -> new HashSet<>()).add(from);
		}

		// Find all components
		List<Set<Id<org.matsim.api.core.v01.network.Node>>> components = new ArrayList<>();
		Set<Id<org.matsim.api.core.v01.network.Node>> visited = new HashSet<>();

		for (org.matsim.api.core.v01.network.Node node : network.getNodes().values()) {
			Id<org.matsim.api.core.v01.network.Node> nodeId = node.getId();
			if (!visited.contains(nodeId)) {
				Set<Id<org.matsim.api.core.v01.network.Node>> component = new HashSet<>();
				bfsComponent(nodeId, adjacency, visited, component);
				components.add(component);
			}
		}

		// Return largest component
		return components.stream()
			.max(Comparator.comparing(Set::size))
			.orElse(new HashSet<>());
	}

	private void bfsComponent(
			Id<org.matsim.api.core.v01.network.Node> start,
			Map<Id<org.matsim.api.core.v01.network.Node>, Set<Id<org.matsim.api.core.v01.network.Node>>> adjacency,
			Set<Id<org.matsim.api.core.v01.network.Node>> visited,
			Set<Id<org.matsim.api.core.v01.network.Node>> component) {
		Queue<Id<org.matsim.api.core.v01.network.Node>> queue = new ArrayDeque<>();
		queue.add(start);
		visited.add(start);

		while (!queue.isEmpty()) {
			Id<org.matsim.api.core.v01.network.Node> current = queue.poll();
			component.add(current);

			Set<Id<org.matsim.api.core.v01.network.Node>> neighbors = adjacency.getOrDefault(current, Collections.emptySet());
			for (Id<org.matsim.api.core.v01.network.Node> neighbor : neighbors) {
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

