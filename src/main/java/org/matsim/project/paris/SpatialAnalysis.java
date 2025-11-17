package org.matsim.project.paris;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/**
 * Performs spatial analysis of simulation vs Geovelo data.
 * Aggregates by neighborhood and identifies systematic differences.
 */
public class SpatialAnalysis {

    private final String comparisonFile;
    @SuppressWarnings("unused")
    private final String quartiersFile; // For future use
    private final String outputFile;

    public SpatialAnalysis(String comparisonFile, String quartiersFile, String outputFile) {
        this.comparisonFile = comparisonFile;
        this.quartiersFile = quartiersFile;
        this.outputFile = outputFile;
    }

    public void run() throws IOException {
        // Load comparison data
        Map<String, ComparisonRow> data = loadComparisonData();
        
        // For now, create simple spatial analysis without full GeoJSON parsing
        // Group by difference magnitude and identify patterns
        analyzeDifferences(data);
        
        System.out.println("\nSpatial analysis complete!");
        System.out.println("Results written to: " + outputFile);
    }

    private Map<String, ComparisonRow> loadComparisonData() throws IOException {
        Map<String, ComparisonRow> data = new HashMap<>();
        
        try (BufferedReader reader = new BufferedReader(new FileReader(comparisonFile))) {
            reader.readLine(); // Skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] parts = line.split(",");
                if (parts.length >= 3) {
                    try {
                        String sectionId = parts[0].trim();
                        int simFreq = Integer.parseInt(parts[1].trim());
                        double geoFreq = Double.parseDouble(parts[2].trim());
                        data.put(sectionId, new ComparisonRow(sectionId, simFreq, geoFreq));
                    } catch (NumberFormatException e) {
                        // Skip invalid rows
                    }
                }
            }
        }
        
        return data;
    }

    private void analyzeDifferences(Map<String, ComparisonRow> data) throws IOException {
        // Categorize sections by difference type
        int simHigher = 0; // Simulated > Geovelo
        int geoHigher = 0; // Geovelo > Simulated
        int similar = 0; // Within 20% difference
        double totalSimHigher = 0;
        double totalGeoHigher = 0;
        
        // Calculate ratios
        Map<String, Double> ratios = new HashMap<>();
        
        for (ComparisonRow row : data.values()) {
            double ratio = row.geoFreq > 0 ? row.simFreq / row.geoFreq : 0;
            ratios.put(row.sectionId, ratio);
            
            double diff = row.simFreq - row.geoFreq;
            double relativeDiff = row.geoFreq > 0 ? Math.abs(diff) / row.geoFreq : 0;
            
            if (relativeDiff < 0.2) {
                similar++;
            } else if (diff > 0) {
                simHigher++;
                totalSimHigher += diff;
            } else {
                geoHigher++;
                totalGeoHigher += Math.abs(diff);
            }
        }
        
        // Write analysis
        try (FileWriter writer = new FileWriter(outputFile)) {
            writer.write("section_id,simulated_frequency,geovelo_frequency,difference,ratio,category\n");
            
            for (ComparisonRow row : data.values()) {
                double diff = row.simFreq - row.geoFreq;
                double ratio = ratios.get(row.sectionId);
                String category;
                
                double relativeDiff = row.geoFreq > 0 ? Math.abs(diff) / row.geoFreq : 0;
                if (relativeDiff < 0.2) {
                    category = "similar";
                } else if (diff > 0) {
                    category = "sim_higher";
                } else {
                    category = "geo_higher";
                }
                
                writer.write(row.sectionId + "," + row.simFreq + "," + 
                           String.format("%.2f", row.geoFreq) + "," +
                           String.format("%.2f", diff) + "," +
                           String.format("%.2f", ratio) + "," + category + "\n");
            }
        }
        
        // Print summary
        System.out.println("\n=== Spatial Analysis Summary ===");
        System.out.println("Total sections: " + data.size());
        System.out.println("Similar (within 20%): " + similar + " (" + 
                          String.format("%.1f", 100.0 * similar / data.size()) + "%)");
        System.out.println("Simulated higher: " + simHigher + " (" + 
                          String.format("%.1f", 100.0 * simHigher / data.size()) + "%)");
        System.out.println("Geovelo higher: " + geoHigher + " (" + 
                          String.format("%.1f", 100.0 * geoHigher / data.size()) + "%)");
        System.out.println("\nAverage difference when sim > geo: " + 
                          String.format("%.2f", totalSimHigher / Math.max(1, simHigher)));
        System.out.println("Average difference when geo > sim: " + 
                          String.format("%.2f", totalGeoHigher / Math.max(1, geoHigher)));
    }

    private static class ComparisonRow {
        String sectionId;
        int simFreq;
        double geoFreq;
        
        ComparisonRow(String sectionId, int simFreq, double geoFreq) {
            this.sectionId = sectionId;
            this.simFreq = simFreq;
            this.geoFreq = geoFreq;
        }
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 2) {
            System.out.println("Usage: SpatialAnalysis <comparison.csv> <output.csv> [quartiers.geojson]");
            System.out.println("Example: SpatialAnalysis scenarios/paris_small/comparison_v2.csv scenarios/paris_small/spatial_analysis.csv");
            System.exit(1);
        }
        
        String comparisonFile = args[0];
        String outputFile = args[1];
        String quartiersFile = args.length > 2 ? args[2] : null;
        
        SpatialAnalysis analysis = new SpatialAnalysis(comparisonFile, quartiersFile, outputFile);
        analysis.run();
    }
}

