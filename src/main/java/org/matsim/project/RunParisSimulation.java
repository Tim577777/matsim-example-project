package org.matsim.project;

import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.config.groups.RoutingConfigGroup;
import org.matsim.core.controler.Controler;
import org.matsim.core.network.algorithms.NetworkCleaner;
import org.matsim.core.scenario.ScenarioUtils;

import java.util.HashSet;
import java.util.Set;

/**
 * Run MATSim simulation with bike mode as network mode (not teleported).
 * This ensures bike uses actual network routing instead of teleportation.
 */
public class RunParisSimulation {
    
    public static void main(String[] args) {
        // Force headless mode for macOS compatibility
        System.setProperty("java.awt.headless", "true");
        
        String configFile = args.length > 0 ? args[0] : "scenarios/paris_small/config.xml";
        
        // Load configuration
        Config config = ConfigUtils.loadConfig(configFile);
        
        // Ensure bike is only in networkModes, not in teleported modes
        RoutingConfigGroup routingConfig = config.routing();
        
        // Remove bike from teleported modes if it exists
        var teleportedModeParams = routingConfig.getTeleportedModeParams();
        if (teleportedModeParams.containsKey("bike")) {
            var bikeTeleportedParams = teleportedModeParams.get("bike");
            if (bikeTeleportedParams != null) {
                routingConfig.removeParameterSet(bikeTeleportedParams);
                System.out.println("Removed bike from teleported modes");
            }
        }
        
        // Ensure bike is in networkModes
        var networkModes = routingConfig.getNetworkModes();
        if (!networkModes.contains("bike")) {
            var newNetworkModes = new HashSet<>(networkModes);
            newNetworkModes.add("bike");
            routingConfig.setNetworkModes(newNetworkModes);
            System.out.println("Added bike to network modes");
        }
        
        System.out.println("Network modes: " + routingConfig.getNetworkModes());
        System.out.println("Teleported modes: " + teleportedModeParams.keySet());
        
        // Load scenario to access network
        Scenario scenario = ScenarioUtils.loadScenario(config);
        Network network = scenario.getNetwork();
        
        System.out.println("Before cleaning: " + network.getNodes().size() + " nodes, " 
            + network.getLinks().size() + " links");
        
        // Ensure all links allow bike mode
        ensureBikeModeOnAllLinks(network);
        
        // Clean network (removes unreachable links and nodes)
        // First ensure all links allow bike, then clean
        NetworkCleaner cleaner = new NetworkCleaner();
        cleaner.run(network);
        
        System.out.println("After cleaning for bike mode: " + network.getNodes().size() + " nodes, " 
            + network.getLinks().size() + " links");
        
        // Create and run controller
        Controler controler = new Controler(scenario);
        controler.run();
        
        System.out.println("Simulation complete! Results in: " + config.controller().getOutputDirectory());
    }
    
    /**
     * Ensures that all links in the network allow bike mode.
     * This prevents unreachable links when using bike mode.
     */
    private static void ensureBikeModeOnAllLinks(Network network) {
        int modifiedLinks = 0;
        for (Link link : network.getLinks().values()) {
            Set<String> allowedModes = new HashSet<>(link.getAllowedModes());
            if (!allowedModes.contains("bike")) {
                allowedModes.add("bike");
                link.setAllowedModes(allowedModes);
                modifiedLinks++;
            }
        }
        if (modifiedLinks > 0) {
            System.out.println("Added bike mode to " + modifiedLinks + " links");
        }
    }
}

