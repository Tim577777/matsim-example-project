package org.matsim.project.paris;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.network.io.MatsimNetworkReader;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.scenario.ScenarioUtils;

import java.util.Random;

/**
 * Generates synthetic cycling population for Paris.
 * 
 * Creates agents with random origin-destination pairs within Paris
 * arrondissements 1-4. All trips use bicycle mode and will be routed
 * through the network by MATSim.
 */
public class ParisPopulationGenerator {

    private static final String BICYCLE_MODE = "bike";
	
	// Paris arrondissements 1-4 bounds (approximate)
	private static final double PARIS_MIN_X = 2.32;
	private static final double PARIS_MAX_X = 2.38;
	private static final double PARIS_MIN_Y = 48.845;
	private static final double PARIS_MAX_Y = 48.875;
	
	// Fixed departure time (9 AM)
	private static final double DEPARTURE_TIME = 9 * 3600;
	
    private final Random random;

    public ParisPopulationGenerator(long seed) {
        this.random = new Random(seed);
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
	 * Generates population with random OD pairs and writes to file.
	 */
	public void generateRandomODPopulation(String networkPath, String outputPopulationPath, int numAgents) {
		Population population = generateRandomODPopulationInMemory(networkPath, numAgents);
		PopulationUtils.writePopulation(population, outputPopulationPath);
		System.out.println("Population written to: " + outputPopulationPath);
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
	 */
	private Population generatePopulationForNetwork(Network network, int numAgents) {
		// Filter nodes within Paris arrondissements 1-4
		var validNodes = filterNodesInParisArea(network);
		
		if (validNodes.isEmpty()) {
			throw new RuntimeException("No nodes found in Paris arrondissements 1-4 area!");
		}
		
		System.out.println("Found " + validNodes.size() + " nodes in Paris arrondissements 1-4");
		
		Config config = ConfigUtils.createConfig();
		Population population = PopulationUtils.createPopulation(config, network);
		PopulationFactory factory = population.getFactory();

		for (int i = 1; i <= numAgents; i++) {
			Person person = createPerson(factory, i);
			Plan plan = createRandomODPlan(factory, validNodes);
			person.addPlan(plan);
			population.addPerson(person);

			if (i % 5000 == 0) {
				System.out.println("Generated " + i + " agents...");
			}
		}

		return population;
	}

	/**
	 * Filters nodes that are within Paris arrondissements 1-4.
	 */
	private java.util.List<org.matsim.api.core.v01.network.Node> filterNodesInParisArea(Network network) {
		var validNodes = new java.util.ArrayList<org.matsim.api.core.v01.network.Node>();
		
		for (var node : network.getNodes().values()) {
			Coord coord = node.getCoord();
			if (coord.getX() >= PARIS_MIN_X && coord.getX() <= PARIS_MAX_X &&
			    coord.getY() >= PARIS_MIN_Y && coord.getY() <= PARIS_MAX_Y) {
				validNodes.add(node);
			}
		}
		
		return validNodes;
	}

	/**
	 * Creates a person with the given ID.
	 */
	private Person createPerson(PopulationFactory factory, int personId) {
		Id<Person> id = Id.createPersonId("person_" + personId);
		return factory.createPerson(id);
	}

	/**
	 * Creates a plan with a random origin-destination trip.
	 * Origin and destination are randomly selected from network nodes
	 * within Paris arrondissements 1-4.
	 */
	private Plan createRandomODPlan(PopulationFactory factory, java.util.List<org.matsim.api.core.v01.network.Node> validNodes) {
		Plan plan = factory.createPlan();

		// Random origin node from valid nodes
		org.matsim.api.core.v01.network.Node originNode = validNodes.get(random.nextInt(validNodes.size()));
		
		// Random destination node from valid nodes
		org.matsim.api.core.v01.network.Node destNode = validNodes.get(random.nextInt(validNodes.size()));

		// Origin activity at network node
		Activity originActivity = factory.createActivityFromCoord("origin", originNode.getCoord());
		originActivity.setEndTime(DEPARTURE_TIME);
		plan.addActivity(originActivity);

		// Trip leg (bike) - MATSim will route this through the network
		Leg tripLeg = factory.createLeg(BICYCLE_MODE);
		plan.addLeg(tripLeg);

		// Destination activity at network node
		Activity destActivity = factory.createActivityFromCoord("destination", destNode.getCoord());
		plan.addActivity(destActivity);

		return plan;
	}
}
