package org.matsim.project.paris;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.network.io.MatsimNetworkReader;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.scenario.ScenarioUtils;

import java.util.Random;

/**
 * Generates a simple synthetic cycling population for Paris.
 * Creates agents with home-work-home activity patterns.
 */
public class ParisPopulationGenerator {

    private static final String BICYCLE_MODE = "bike";
    @SuppressWarnings("unused")
    private static final int DEFAULT_NUM_AGENTS = 5000; // Increased for better representation (for reference)
    private final Random random;

    public ParisPopulationGenerator(long seed) {
        this.random = new Random(seed);
    }

    public void generatePopulation(String networkPath, String outputPopulationPath, int numAgents) {
        // Load network to get bounds
        Config config = ConfigUtils.createConfig();
        Scenario scenario = ScenarioUtils.createScenario(config);
        new MatsimNetworkReader(scenario.getNetwork()).readFile(networkPath);
        Network network = scenario.getNetwork();

        // Calculate network bounds
        double minX = Double.MAX_VALUE, maxX = Double.MIN_VALUE;
        double minY = Double.MAX_VALUE, maxY = Double.MIN_VALUE;

        for (var node : network.getNodes().values()) {
            Coord coord = node.getCoord();
            minX = Math.min(minX, coord.getX());
            maxX = Math.max(maxX, coord.getX());
            minY = Math.min(minY, coord.getY());
            maxY = Math.max(maxY, coord.getY());
        }

        System.out.println("Network bounds: X=[" + minX + ", " + maxX + "], Y=[" + minY + ", " + maxY + "]");
        System.out.println("Generating " + numAgents + " agents...");

        // Create population
        Population population = PopulationUtils.createPopulation(config, network);
        PopulationFactory factory = population.getFactory();

        for (int i = 1; i <= numAgents; i++) {
            // Create person
            Id<Person> personId = Id.createPersonId("person_" + i);
            Person person = factory.createPerson(personId);
            population.addPerson(person);

            // Create plan
            Plan plan = factory.createPlan();
            person.addPlan(plan);

            // Generate random home location within network bounds
            Coord homeCoord = new Coord(
                    minX + random.nextDouble() * (maxX - minX),
                    minY + random.nextDouble() * (maxY - minY)
            );

            // Generate random work location within network bounds
            Coord workCoord = new Coord(
                    minX + random.nextDouble() * (maxX - minX),
                    minY + random.nextDouble() * (maxY - minY)
            );

            // Find nearest network nodes (for potential future use in routing)
            @SuppressWarnings("unused")
            org.matsim.api.core.v01.network.Node homeNode = findNearestNode(network, homeCoord);
            @SuppressWarnings("unused")
            org.matsim.api.core.v01.network.Node workNode = findNearestNode(network, workCoord);

            // Morning commute: Home -> Work
            // Departure time: 07:00 - 09:00 (random)
            double morningDeparture = 7 * 3600 + random.nextDouble() * 2 * 3600; // 07:00-09:00 in seconds

            // Home activity (start of day)
            Activity homeActivity1 = factory.createActivityFromCoord("home", homeCoord);
            homeActivity1.setEndTime(morningDeparture);
            plan.addActivity(homeActivity1);

            // Leg to work
            Leg legToWork = factory.createLeg(BICYCLE_MODE);
            plan.addLeg(legToWork);

            // Work activity (8 hours)
            Activity workActivity = factory.createActivityFromCoord("work", workCoord);
            workActivity.setEndTime(morningDeparture + 8 * 3600); // 8 hours later
            plan.addActivity(workActivity);

            // Evening commute: Work -> Home (or shopping/leisure)
            // Departure time: 17:00 - 19:00 (random, but after work)
            double eveningDeparture = 17 * 3600 + random.nextDouble() * 2 * 3600; // 17:00-19:00
            if (eveningDeparture < workActivity.getEndTime().seconds()) {
                eveningDeparture = workActivity.getEndTime().seconds() + 3600; // At least 1 hour after work ends
            }

            // Add shopping or leisure activity for some agents (20% shopping, 10% leisure)
            double activityChoice = random.nextDouble();
            if (activityChoice < 0.2) {
                // Shopping trip after work
                Coord shoppingCoord = new Coord(
                        minX + random.nextDouble() * (maxX - minX),
                        minY + random.nextDouble() * (maxY - minY)
                );
                
                Leg legToShopping = factory.createLeg(BICYCLE_MODE);
                plan.addLeg(legToShopping);
                
                Activity shoppingActivity = factory.createActivityFromCoord("shopping", shoppingCoord);
                shoppingActivity.setEndTime(eveningDeparture + 3600); // 1 hour shopping
                plan.addActivity(shoppingActivity);
                
                Leg legFromShopping = factory.createLeg(BICYCLE_MODE);
                plan.addLeg(legFromShopping);
            } else if (activityChoice < 0.3) {
                // Leisure trip after work
                Coord leisureCoord = new Coord(
                        minX + random.nextDouble() * (maxX - minX),
                        minY + random.nextDouble() * (maxY - minY)
                );
                
                Leg legToLeisure = factory.createLeg(BICYCLE_MODE);
                plan.addLeg(legToLeisure);
                
                Activity leisureActivity = factory.createActivityFromCoord("leisure", leisureCoord);
                leisureActivity.setEndTime(eveningDeparture + 2 * 3600); // 2 hours leisure
                plan.addActivity(leisureActivity);
                
                Leg legFromLeisure = factory.createLeg(BICYCLE_MODE);
                plan.addLeg(legFromLeisure);
            } else {
                // Direct commute home
                Leg legToHome = factory.createLeg(BICYCLE_MODE);
                plan.addLeg(legToHome);
            }

            // Home activity (end of day)
            Activity homeActivity2 = factory.createActivityFromCoord("home", homeCoord);
            plan.addActivity(homeActivity2);

            if (i % 100 == 0) {
                System.out.println("Generated " + i + " agents...");
            }
        }

        // Write population
        System.out.println("Writing population to: " + outputPopulationPath);
        PopulationUtils.writePopulation(population, outputPopulationPath);
        System.out.println("Population generation complete! Created " + numAgents + " agents.");
    }

    private org.matsim.api.core.v01.network.Node findNearestNode(Network network, Coord coord) {
        org.matsim.api.core.v01.network.Node nearest = null;
        double minDistance = Double.MAX_VALUE;

        for (var node : network.getNodes().values()) {
            double distance = Math.sqrt(
                    Math.pow(node.getCoord().getX() - coord.getX(), 2) +
                    Math.pow(node.getCoord().getY() - coord.getY(), 2)
            );
            if (distance < minDistance) {
                minDistance = distance;
                nearest = node;
            }
        }

        return nearest;
    }

    public static void main(String[] args) {
        if (args.length < 3) {
            System.out.println("Usage: ParisPopulationGenerator <network.xml> <output_population.xml> <num_agents>");
            System.out.println("Example: ParisPopulationGenerator scenarios/paris_small/network.xml scenarios/paris_small/population.xml 1000");
            System.exit(1);
        }

        String networkPath = args[0];
        String outputPopulationPath = args[1];
        int numAgents = Integer.parseInt(args[2]);

        ParisPopulationGenerator generator = new ParisPopulationGenerator(12345L);
        generator.generatePopulation(networkPath, outputPopulationPath, numAgents);
    }
}

