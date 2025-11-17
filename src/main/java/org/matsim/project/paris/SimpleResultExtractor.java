package org.matsim.project.paris;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;
import java.util.zip.GZIPInputStream;
import java.io.InputStreamReader;

/**
 * Simple extraction: counts bike trips using start/end links from legs CSV.
 * This is a simplified approach for proof-of-concept.
 */
public class SimpleResultExtractor {

    public static void main(String[] args) throws IOException {
        if (args.length < 3) {
            System.out.println("Usage: SimpleResultExtractor <legs.csv.gz> <section_mapping.csv> <output.csv>");
            System.exit(1);
        }

        String legsFile = args[0];
        String mappingFile = args[1];
        String outputFile = args[2];

        // Load mapping
        Map<String, String> linkToSection = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(new FileReader(mappingFile))) {
            reader.readLine(); // Skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] parts = line.split(",");
                if (parts.length >= 2) {
                    linkToSection.put(parts[1].trim(), parts[0].trim());
                }
            }
        }

        // Count trips per link (using start and end links)
        // Note: For bike mode, MATSim uses direct routing without intermediate links
        // So we count start and end links, and also need to account for route links if available
        Map<String, Integer> linkCounts = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(new GZIPInputStream(new java.io.FileInputStream(legsFile))))) {
            reader.readLine(); // Skip header
            String line;
            int bikeTrips = 0;
            while ((line = reader.readLine()) != null) {
                String[] fields = line.split(";");
                if (fields.length >= 12) {
                    String mode = fields[6].replace("\"", "");
                    if ("bike".equals(mode)) {
                        bikeTrips++;
                        String startLink = fields[8].replace("\"", "");
                        String endLink = fields[11].replace("\"", "");
                        // Count both start and end links
                        linkCounts.put(startLink, linkCounts.getOrDefault(startLink, 0) + 1);
                        if (!startLink.equals(endLink)) {
                            linkCounts.put(endLink, linkCounts.getOrDefault(endLink, 0) + 1);
                        }
                    }
                }
            }
            System.out.println("Found " + bikeTrips + " bike trips");
            System.out.println("Note: Bike mode uses direct routing, counting start/end links only");
        }

        // Aggregate by section
        Map<String, Integer> sectionCounts = new HashMap<>();
        for (Map.Entry<String, Integer> entry : linkCounts.entrySet()) {
            String linkId = entry.getKey();
            String sectionId = linkToSection.get(linkId);
            if (sectionId != null) {
                sectionCounts.put(sectionId, sectionCounts.getOrDefault(sectionId, 0) + entry.getValue());
            }
        }

        // Write results
        try (FileWriter writer = new FileWriter(outputFile)) {
            writer.write("section_id,simulated_frequency\n");
            for (Map.Entry<String, Integer> entry : sectionCounts.entrySet()) {
                writer.write(entry.getKey() + "," + entry.getValue() + "\n");
            }
        }

        System.out.println("Extracted " + sectionCounts.size() + " sections with trips");
        System.out.println("Results written to: " + outputFile);
    }
}

