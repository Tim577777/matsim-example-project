package org.matsim.project.paris;

import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.population.Person;
import org.matsim.contrib.bicycle.BicycleConfigGroup;
import org.matsim.contrib.bicycle.BicycleModule;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.config.groups.RoutingConfigGroup;
import org.matsim.core.controler.Controler;
import org.matsim.core.controler.OutputDirectoryHierarchy.OverwriteFileSetting;
import org.matsim.core.scenario.ScenarioUtils;

import java.util.*;

/**
 * Main runner for Paris cycling simulation.
 * 
 * Generates 50,000 cyclists with random origin-destination pairs within
 * Paris arrondissements 1-4. MATSim calculates routes through the network
 * based on the Paris cycling infrastructure (SectionGraph).
 * 
 * The simulation uses network routing (not teleportation) to find actual
 * paths through the cycling network.
 */
public class RunParisCyclingSimulation {

	private static final int NUM_AGENTS = 5000;
	private static final String BICYCLE_MODE = "bike";

	public static void main(String[] args) {
		// Force headless mode for macOS compatibility
		System.setProperty("java.awt.headless", "true");

		// Load configuration
		Config config = loadConfig(args);

		// Allow overriding output directory via env (for multiple runs without editing config)
		String outputDir = System.getenv().getOrDefault("OUTPUT_DIR", config.controller().getOutputDirectory());
		config.controller().setOutputDirectory(outputDir);

		// Configure bicycle routing
		configureBicycleRouting(config);
		configureBicycleScoring(config);

		// Bound simulation horizon to avoid runaway simulations if agents get stuck
		config.qsim().setEndTime(30 * 3600); // 30 hours
		
		// Materialize bicycle config group (required for BicycleModule)
		ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);

		// Set output directory behavior
		config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);

		// Load scenario
		Scenario scenario = ScenarioUtils.loadScenario(config);


		// Decide OD mode (env OD_MODE=RANDOM_BOX to use bounding-box random)
		String odModeEnv = System.getenv().getOrDefault("OD_MODE", "OSM_WEIGHTED");
		ParisPopulationGenerator.OdMode odMode = odModeEnv.equalsIgnoreCase("RANDOM_BOX")
				? ParisPopulationGenerator.OdMode.RANDOM_BOX
				: ParisPopulationGenerator.OdMode.OSM_WEIGHTED;

		// Ensure bike mode allowed everywhere
		ensureBikeModeOnAllLinks(scenario.getNetwork());

		// Generate population
		generatePopulation(scenario, odMode);

		// Create and configure controller
		Controler controler = new Controler(scenario);
		
		// Add bicycle module
		controler.addOverridingModule(new BicycleModule());

		// Run simulation
		controler.run();

		System.out.println("Simulation complete! Results in: " + config.controller().getOutputDirectory());
	}

	/**
	 * Loads configuration from file or command line arguments.
	 */
	private static Config loadConfig(String[] args) {
		if (args != null && args.length > 0 && args[0] != null) {
			return ConfigUtils.loadConfig(args[0]);
		}
		return ConfigUtils.loadConfig("config.xml");
	}

	/**
	 * Configures bicycle routing to use network routing instead of teleportation.
	 * This ensures MATSim calculates actual routes through the network based on
	 * the Paris cycling infrastructure (SectionGraph).
	 */
	private static void configureBicycleRouting(Config config) {
		RoutingConfigGroup routingConfig = config.routing();

		// Remove bike from teleported modes if it exists
		var teleportedModeParams = routingConfig.getTeleportedModeParams();
		if (teleportedModeParams.containsKey(BICYCLE_MODE)) {
			var bikeTeleportedParams = teleportedModeParams.get(BICYCLE_MODE);
			if (bikeTeleportedParams != null) {
				routingConfig.removeParameterSet(bikeTeleportedParams);
			}
		}

		// Set bike as network mode (uses actual network routing)
		routingConfig.setNetworkModes(java.util.Set.of(BICYCLE_MODE));
	}

	/**
	 * Configure bicycle scoring weights to align with infra preferences.
	 * This uses BicycleConfigGroup parameters.
	 */
	private static void configureBicycleScoring(Config config) {
		BicycleConfigGroup bike = ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);
		// Favor infrastructure and comfort; penalize gradient moderately
		bike.setMarginalUtilityOfInfrastructure_m(-0.0005);
		bike.setMarginalUtilityOfComfort_m(-0.0005);
		bike.setMarginalUtilityOfGradient_m_100m(-0.02);
	}


	/**
	 * Generates population with random origin-destination pairs.
	 * All trips are within Paris arrondissements 1-4.
	 * Uses the cleaned network from the scenario.
	 */
	private static void generatePopulation(Scenario scenario, ParisPopulationGenerator.OdMode odMode) {
		System.out.println("Generating " + NUM_AGENTS + " cyclists with OD mode: " + odMode);

		ParisPopulationGenerator generator = new ParisPopulationGenerator(12345, odMode);
		var population = generator.generateRandomODPopulationInMemory(scenario.getNetwork(), NUM_AGENTS);

		// Replace scenario population with generated one
		scenario.getPopulation().getPersons().clear();
		for (Person person : population.getPersons().values()) {
			scenario.getPopulation().addPerson(person);
		}

		System.out.println("Population generated: " + scenario.getPopulation().getPersons().size() + " agents");
	}

	/**
	 * Ensure bike mode is allowed on all links to avoid unreachable bike network.
	 */
	private static void ensureBikeModeOnAllLinks(Network network) {
		int added = 0;
		int alreadyHasBike = 0;
		for (Link link : network.getLinks().values()) {
			if (!link.getAllowedModes().contains(BICYCLE_MODE)) {
				Set<String> modes = new HashSet<>(link.getAllowedModes());
				modes.add(BICYCLE_MODE);
				link.setAllowedModes(modes);
				added++;
			} else {
				alreadyHasBike++;
			}
		}
		System.out.println("Bike mode: " + alreadyHasBike + " links already have it, added to " + added + " links");
		System.out.println("Total links with bike mode: " + (alreadyHasBike + added) + " / " + network.getLinks().size());
	}
}
