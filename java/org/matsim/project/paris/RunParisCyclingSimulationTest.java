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
 * Test simulation runner for Paris cycling simulation.
 * 
 * Generates 10 cyclists with long trips to test routing logic.
 * Output directory: output_test
 */
public class RunParisCyclingSimulationTest {

	private static final int NUM_AGENTS = 10;
	private static final String BICYCLE_MODE = "bike";

	public static void main(String[] args) {
		// Force headless mode for macOS compatibility
		System.setProperty("java.awt.headless", "true");

		// Load configuration
		Config config = loadConfig(args);

		// Set output directory to output_test
		config.controller().setOutputDirectory("output_test");
		config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);

		// Configure bicycle routing
		configureBicycleRouting(config);
		configureBicycleScoring(config);

		// Bound simulation horizon
		config.qsim().setEndTime(30 * 3600); // 30 hours
		
		// Materialize bicycle config group (required for BicycleModule)
		ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);
		
		// Load scenario
		Scenario scenario = ScenarioUtils.loadScenario(config);
		
		// Ensure bike mode is allowed on all links
		ensureBikeModeOnAllLinks(scenario.getNetwork());

		// Generate test population using OSM_WEIGHTED mode (same as 20k model)
		ParisPopulationGeneratorTest generator = new ParisPopulationGeneratorTest(42, ParisPopulationGeneratorTest.OdMode.OSM_WEIGHTED);
		System.out.println("Generating " + NUM_AGENTS + " test cyclists using OSM_WEIGHTED OD generation...");
		var population = generator.generateRandomODPopulationInMemory(scenario.getNetwork(), NUM_AGENTS);
		
		// Replace scenario population with generated one
		scenario.getPopulation().getPersons().clear();
		for (Person person : population.getPersons().values()) {
			scenario.getPopulation().addPerson(person);
		}
		System.out.println("Population generated: " + scenario.getPopulation().getPersons().size() + " agents");

		// Create controller and run
		Controler controler = new Controler(scenario);
		controler.addOverridingModule(new BicycleModule());
		controler.run();
		
		System.out.println("Test simulation complete! Output in: output_test");
	}

	private static Config loadConfig(String[] args) {
		Config config = ConfigUtils.loadConfig("config_extended.xml");
		return config;
	}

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

	private static void configureBicycleScoring(Config config) {
		BicycleConfigGroup bike = ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);
		// Favor infrastructure and comfort; penalize gradient moderately
		bike.setMarginalUtilityOfInfrastructure_m(-0.0005);
		bike.setMarginalUtilityOfComfort_m(-0.0005);
		bike.setMarginalUtilityOfGradient_m_100m(-0.02);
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

