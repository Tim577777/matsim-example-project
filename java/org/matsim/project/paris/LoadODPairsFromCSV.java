package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.Node;
import org.matsim.api.core.v01.population.*;
import org.matsim.core.population.PopulationUtils;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * Loads OD pairs from CSV file and creates MATSim population.
 * CSV format: agent_id,origin_node_id,origin_lon,origin_lat,origin_type,dest_node_id,dest_lon,dest_lat,dest_type
 */
public class LoadODPairsFromCSV {

    private static final String BICYCLE_MODE = "bike";
    private static final double DEPARTURE_TIME = 9 * 3600; // 9 AM

    /**
     * Loads OD pairs from CSV and creates population.
     */
    public static Population loadPopulationFromODPairs(String csvFile, Network network) {
        Population population = PopulationUtils.createPopulation(
            org.matsim.core.config.ConfigUtils.createConfig()
        );
        
        PopulationFactory factory = population.getFactory();
        List<ODPair> odPairs = new ArrayList<>();
        
        System.out.println("Loading OD pairs from: " + csvFile);
        
        try (BufferedReader reader = new BufferedReader(new FileReader(csvFile))) {
            String line = reader.readLine(); // skip header
            int lineNum = 1;
            
            while ((line = reader.readLine()) != null) {
                lineNum++;
                String[] parts = line.split(",");
                if (parts.length < 9) {
                    System.err.println("Warning: Skipping line " + lineNum + " (invalid format)");
                    continue;
                }
                
                try {
                    int agentId = Integer.parseInt(parts[0]);
                    String originNodeId = parts[1];
                    String destNodeId = parts[5];
                    
                    Node originNode = network.getNodes().get(Id.createNodeId(originNodeId));
                    Node destNode = network.getNodes().get(Id.createNodeId(destNodeId));
                    
                    if (originNode == null || destNode == null) {
                        System.err.println("Warning: Skipping line " + lineNum + " (node not found in network)");
                        continue;
                    }
                    
                    odPairs.add(new ODPair(agentId, originNode, destNode));
                } catch (Exception e) {
                    System.err.println("Warning: Skipping line " + lineNum + " (" + e.getMessage() + ")");
                    continue;
                }
            }
        } catch (IOException e) {
            throw new RuntimeException("Failed to load OD pairs from " + csvFile, e);
        }
        
        System.out.println("Loaded " + odPairs.size() + " OD pairs");
        System.out.println("Creating population...");
        
        // Create one person per OD pair
        for (ODPair pair : odPairs) {
            Person person = factory.createPerson(Id.createPersonId("agent_" + pair.agentId));
            Plan plan = factory.createPlan();
            
            // Activity at origin
            Activity originActivity = factory.createActivityFromCoord("origin", pair.originNode.getCoord());
            originActivity.setEndTime(DEPARTURE_TIME);
            plan.addActivity(originActivity);
            
            // Leg (trip)
            Leg leg = factory.createLeg(BICYCLE_MODE);
            plan.addLeg(leg);
            
            // Activity at destination
            Activity destActivity = factory.createActivityFromCoord("destination", pair.destNode.getCoord());
            plan.addActivity(destActivity);
            
            person.addPlan(plan);
            population.addPerson(person);
        }
        
        System.out.println("Population created: " + population.getPersons().size() + " agents");
        return population;
    }

    private static class ODPair {
        int agentId;
        Node originNode;
        Node destNode;
        
        ODPair(int agentId, Node originNode, Node destNode) {
            this.agentId = agentId;
            this.originNode = originNode;
            this.destNode = destNode;
        }
    }
}

