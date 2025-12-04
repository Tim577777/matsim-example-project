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
import org.matsim.core.network.algorithms.NetworkCleaner;
import org.matsim.core.scenario.ScenarioUtils;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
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

	private static final int NUM_AGENTS = 50000;
	private static final String NETWORK_FILE = "network.xml";
	private static final String BICYCLE_MODE = "bike";
	private static final String SECTION_MAPPING_FILE = "network_section_mapping.csv";
	private static final String SECTION_GRAPH_FILE = "SectionGraphParis.csv";

	public static void main(String[] args) {
		// Force headless mode for macOS compatibility
		System.setProperty("java.awt.headless", "true");

		// Load configuration
		Config config = loadConfig(args);

		// Configure bicycle routing
		configureBicycleRouting(config);
		
		// Materialize bicycle config group (required for BicycleModule)
		config.addModule(new BicycleConfigGroup());

		// Set output directory behavior
		config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);

		// Load scenario
		Scenario scenario = ScenarioUtils.loadScenario(config);

		// Clean network first (remove isolated nodes and links)
		// This ensures we have a connected network before restricting bike mode
		cleanNetwork(scenario);

		// Restrict bike mode to cycling infrastructure only
		restrictBikeToCyclingInfrastructure(scenario.getNetwork());

		// Clean network again for bike mode (remove links/nodes unreachable by bike)
		// This ensures all OD pairs are reachable using only cycling infrastructure
		cleanNetworkForBikeMode(scenario.getNetwork());

		// Generate population with random OD pairs
		// Population generation uses the cleaned network
		generatePopulation(scenario);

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
	 * Generates population with random origin-destination pairs.
	 * All trips are within Paris arrondissements 1-4.
	 * Uses the cleaned network from the scenario.
	 */
	private static void generatePopulation(Scenario scenario) {
		System.out.println("Generating " + NUM_AGENTS + " cyclists with random OD pairs...");
		System.out.println("Origin-destination area: Paris arrondissements 1-4");

		// Generate population using the cleaned network from scenario
		ParisPopulationGenerator generator = new ParisPopulationGenerator(12345);
		var population = generator.generateRandomODPopulationInMemory(scenario.getNetwork(), NUM_AGENTS);

		// Replace scenario population with generated one
		scenario.getPopulation().getPersons().clear();
		for (Person person : population.getPersons().values()) {
			scenario.getPopulation().addPerson(person);
		}

		System.out.println("Population generated: " + scenario.getPopulation().getPersons().size() + " agents");
	}

	/**
	 * Restricts bike mode to only links that correspond to cycling infrastructure.
	 * Removes bike mode from links that are not cycling paths.
	 */
	private static void restrictBikeToCyclingInfrastructure(Network network) {
		System.out.println("Restricting bike mode to cycling infrastructure only...");
		
		// Load section-to-link mapping
		Map<String, String> linkToSection = loadLinkToSectionMapping();
		System.out.println("  Loaded " + linkToSection.size() + " link-to-section mappings");
		
		// Load cycling sections (sections with cycling infrastructure)
		Set<String> cyclingSections = loadCyclingSections();
		System.out.println("  Found " + cyclingSections.size() + " sections with cycling infrastructure");
		
		// Remove bike mode from links that don't correspond to cycling infrastructure
		int linksRestricted = 0;
		int linksKept = 0;
		
		for (Link link : network.getLinks().values()) {
			String linkId = link.getId().toString();
			String sectionId = linkToSection.get(linkId);
			
			if (sectionId != null) {
				if (cyclingSections.contains(sectionId)) {
					// This is a cycling path - keep bike mode
					linksKept++;
				} else {
					// This is not a cycling path - remove bike mode
					Set<String> allowedModes = new HashSet<>(link.getAllowedModes());
					if (allowedModes.contains(BICYCLE_MODE)) {
						allowedModes.remove(BICYCLE_MODE);
						link.setAllowedModes(allowedModes);
						linksRestricted++;
					}
				}
			} else {
				// Link not in mapping - remove bike mode to be safe
				Set<String> allowedModes = new HashSet<>(link.getAllowedModes());
				if (allowedModes.contains(BICYCLE_MODE)) {
					allowedModes.remove(BICYCLE_MODE);
					link.setAllowedModes(allowedModes);
					linksRestricted++;
				}
			}
		}
		
		System.out.println("  Restricted bike mode from " + linksRestricted + " links");
		System.out.println("  Kept bike mode on " + linksKept + " cycling infrastructure links");
	}

	/**
	 * Loads link-to-section mapping from CSV file.
	 */
	private static Map<String, String> loadLinkToSectionMapping() {
		Map<String, String> linkToSection = new HashMap<>();
		
		try (BufferedReader reader = new BufferedReader(new FileReader(SECTION_MAPPING_FILE))) {
			String header = reader.readLine(); // Skip header
			
			String line;
			while ((line = reader.readLine()) != null) {
				String[] parts = line.split(",");
				if (parts.length >= 2) {
					String sectionId = parts[0].trim();
					String linkId = parts[1].trim();
					linkToSection.put(linkId, sectionId);
				}
			}
		} catch (IOException e) {
			System.err.println("Warning: Could not load section mapping: " + e.getMessage());
		}
		
		return linkToSection;
	}

	/**
	 * Loads cycling sections from SectionGraphParis.csv.
	 * A section is considered cycling infrastructure if:
	 * - facility_left or facility_right is not "bicycle_no" and not empty
	 * - OR cyclability_left or cyclability_right indicates good cycling conditions
	 */
	private static Set<String> loadCyclingSections() {
		Set<String> cyclingSections = new HashSet<>();
		
		try (BufferedReader reader = new BufferedReader(new FileReader(SECTION_GRAPH_FILE))) {
			String header = reader.readLine();
			String[] headers = parseCsvLine(header);
			
			// Find column indices
			int idIndex = findColumnIndex(headers, "id");
			int facilityLeftIndex = findColumnIndex(headers, "facility_left");
			int facilityRightIndex = findColumnIndex(headers, "facility_right");
			int cyclabilityLeftIndex = findColumnIndex(headers, "cyclability_left");
			int cyclabilityRightIndex = findColumnIndex(headers, "cyclability_right");
			
			if (idIndex == -1) {
				System.err.println("Warning: Could not find 'id' column in SectionGraphParis.csv");
				return cyclingSections;
			}
			
			String line;
			while ((line = reader.readLine()) != null) {
				String[] fields = parseCsvLine(line);
				if (fields.length <= idIndex) continue;
				
				String sectionId = fields[idIndex].replace("\"", "");
				
				// Check if this is cycling infrastructure
				boolean isCyclingInfrastructure = false;
				
				// Check facility_left and facility_right
				if (facilityLeftIndex >= 0 && facilityLeftIndex < fields.length) {
					String facilityLeft = fields[facilityLeftIndex].replace("\"", "");
					if (!facilityLeft.isEmpty() && !facilityLeft.equals("bicycle_no")) {
						isCyclingInfrastructure = true;
					}
				}
				
				if (!isCyclingInfrastructure && facilityRightIndex >= 0 && facilityRightIndex < fields.length) {
					String facilityRight = fields[facilityRightIndex].replace("\"", "");
					if (!facilityRight.isEmpty() && !facilityRight.equals("bicycle_no")) {
						isCyclingInfrastructure = true;
					}
				}
				
				// Check cyclability (higher values = better for cycling)
				if (!isCyclingInfrastructure) {
					if (cyclabilityLeftIndex >= 0 && cyclabilityLeftIndex < fields.length) {
						try {
							String cyclabilityStr = fields[cyclabilityLeftIndex].replace("\"", "");
							if (!cyclabilityStr.isEmpty()) {
								int cyclability = Integer.parseInt(cyclabilityStr);
								if (cyclability >= 2) { // 2 or higher indicates decent cycling conditions
									isCyclingInfrastructure = true;
								}
							}
						} catch (NumberFormatException e) {
							// Ignore
						}
					}
					
					if (!isCyclingInfrastructure && cyclabilityRightIndex >= 0 && cyclabilityRightIndex < fields.length) {
						try {
							String cyclabilityStr = fields[cyclabilityRightIndex].replace("\"", "");
							if (!cyclabilityStr.isEmpty()) {
								int cyclability = Integer.parseInt(cyclabilityStr);
								if (cyclability >= 2) {
									isCyclingInfrastructure = true;
								}
							}
						} catch (NumberFormatException e) {
							// Ignore
						}
					}
				}
				
				if (isCyclingInfrastructure) {
					cyclingSections.add(sectionId);
				}
			}
		} catch (IOException e) {
			System.err.println("Warning: Could not load cycling sections: " + e.getMessage());
		}
		
		return cyclingSections;
	}

	/**
	 * Parses a CSV line, handling quoted fields.
	 */
	private static String[] parseCsvLine(String line) {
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

	/**
	 * Finds column index by name in CSV header.
	 */
	private static int findColumnIndex(String[] headers, String columnName) {
		for (int i = 0; i < headers.length; i++) {
			if (headers[i].replace("\"", "").equals(columnName)) {
				return i;
			}
		}
		return -1;
	}

	/**
	 * Cleans the network by removing isolated nodes and links.
	 * This ensures the network is connected and all nodes are reachable.
	 */
	private static void cleanNetwork(Scenario scenario) {
		System.out.println("Cleaning network...");
		System.out.println("  Before: " + scenario.getNetwork().getNodes().size() + " nodes, " 
			+ scenario.getNetwork().getLinks().size() + " links");
		
		NetworkCleaner cleaner = new NetworkCleaner();
		cleaner.run(scenario.getNetwork());
		
		System.out.println("  After: " + scenario.getNetwork().getNodes().size() + " nodes, " 
			+ scenario.getNetwork().getLinks().size() + " links");
	}

	/**
	 * Cleans the network specifically for bike mode by removing links that don't allow bike.
	 * This ensures all remaining nodes are reachable using only cycling infrastructure.
	 */
	private static void cleanNetworkForBikeMode(Network network) {
		System.out.println("Cleaning network for bike mode...");
		System.out.println("  Before: " + network.getNodes().size() + " nodes, " 
			+ network.getLinks().size() + " links");
		
		// Remove links that don't allow bike mode
		var linksToRemove = new ArrayList<Link>();
		for (Link link : network.getLinks().values()) {
			if (!link.getAllowedModes().contains(BICYCLE_MODE)) {
				linksToRemove.add(link);
			}
		}
		
		for (Link link : linksToRemove) {
			network.removeLink(link.getId());
		}
		
		// Clean network again to remove isolated nodes
		NetworkCleaner cleaner = new NetworkCleaner();
		cleaner.run(network);
		
		System.out.println("  After: " + network.getNodes().size() + " nodes, " 
			+ network.getLinks().size() + " links (bike-accessible only)");
	}
}
