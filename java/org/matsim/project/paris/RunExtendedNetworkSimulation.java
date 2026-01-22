package org.matsim.project.paris;

import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.network.Link;
import org.matsim.contrib.bicycle.BicycleConfigGroup;
import org.matsim.contrib.bicycle.BicycleModule;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.controler.Controler;
import org.matsim.core.controler.OutputDirectoryHierarchy.OverwriteFileSetting;
import org.matsim.core.scenario.ScenarioUtils;

import java.util.HashSet;
import java.util.Set;

/**
 * Runs MATSim simulation for extended network using OD pairs from CSV.
 */
public class RunExtendedNetworkSimulation {

    private static final String BICYCLE_MODE = "bike";
    private static final String OD_PAIRS_CSV = System.getenv().getOrDefault("OD_PAIRS_CSV", "extended_od_pairs.csv");
    private static final String DEFAULT_OUTPUT_DIR = "output_extended";

    public static void main(String[] args) {
        // Force headless mode for macOS compatibility
        System.setProperty("java.awt.headless", "true");

        // Load configuration
        Config config = loadConfig(args);

        // Allow overriding output directory via env or args
        String outputDir = System.getenv().getOrDefault("OUTPUT_DIR", DEFAULT_OUTPUT_DIR);
        if (args != null && args.length > 1) {
            outputDir = args[1]; // Second arg is output directory
        }
        config.controller().setOutputDirectory(outputDir);

        // Configure bicycle routing
        configureBicycleRouting(config);
        configureBicycleScoring(config);

        // Bound simulation horizon
        config.qsim().setEndTime(30 * 3600); // 30 hours
        
        // Materialize bicycle config group
        ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);

        // Set output directory behavior
        config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);

        // Load scenario
        Scenario scenario = ScenarioUtils.loadScenario(config);

        // Ensure bike mode allowed everywhere
        ensureBikeModeOnAllLinks(scenario.getNetwork());

        // Load population from OD pairs CSV
        System.out.println("Loading population from OD pairs CSV: " + OD_PAIRS_CSV);
        var odPopulation = LoadODPairsFromCSV.loadPopulationFromODPairs(OD_PAIRS_CSV, scenario.getNetwork());
        
        // Replace scenario population
        scenario.getPopulation().getPersons().clear();
        for (var person : odPopulation.getPersons().values()) {
            scenario.getPopulation().addPerson(person);
        }

        System.out.println("Population loaded: " + scenario.getPopulation().getPersons().size() + " agents");

        // Create and configure controller
        Controler controler = new Controler(scenario);
        
        // Add bicycle module
        controler.addOverridingModule(new BicycleModule());

        // Run simulation
        System.out.println("Starting simulation...");
        controler.run();

        System.out.println("Simulation complete! Results in: " + config.controller().getOutputDirectory());
    }

    private static Config loadConfig(String[] args) {
        if (args != null && args.length > 0 && args[0] != null) {
            return ConfigUtils.loadConfig(args[0]);
        }
        return ConfigUtils.loadConfig("config_extended.xml");
    }

    private static void configureBicycleRouting(Config config) {
        org.matsim.core.config.groups.RoutingConfigGroup routingConfig = config.routing();

        // Remove bike from teleported modes if it exists
        var teleportedModeParams = routingConfig.getTeleportedModeParams();
        if (teleportedModeParams.containsKey(BICYCLE_MODE)) {
            var bikeTeleportedParams = teleportedModeParams.get(BICYCLE_MODE);
            if (bikeTeleportedParams != null) {
                routingConfig.removeParameterSet(bikeTeleportedParams);
            }
        }

        // Set bike as network mode (uses actual network routing)
        routingConfig.setNetworkModes(Set.of(BICYCLE_MODE));
        routingConfig.setNetworkRouteConsistencyCheck(org.matsim.core.config.groups.RoutingConfigGroup.NetworkRouteConsistencyCheck.disable);
        routingConfig.setAccessEgressType(org.matsim.core.config.groups.RoutingConfigGroup.AccessEgressType.accessEgressModeToLink);
    }

    private static void configureBicycleScoring(Config config) {
        BicycleConfigGroup bicycle = ConfigUtils.addOrGetModule(config, BicycleConfigGroup.class);
        bicycle.setMarginalUtilityOfInfrastructure_m(-0.0002);
        bicycle.setMarginalUtilityOfComfort_m(-0.0002);
        bicycle.setMarginalUtilityOfGradient_m_100m(-0.02);
    }

    private static void ensureBikeModeOnAllLinks(org.matsim.api.core.v01.network.Network network) {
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

