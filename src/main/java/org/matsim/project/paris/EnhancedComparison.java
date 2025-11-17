package org.matsim.project.paris;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/**
 * Enhanced comparison that includes weather, infrastructure, and neighborhood data.
 */
public class EnhancedComparison {

    private final String comparisonFile;
    private final String weatherDate;
    private final String quartiersFile;
    private final String bikeInfraFile;
    private final String outputFile;

    public EnhancedComparison(String comparisonFile, String weatherDate, 
                             String quartiersFile, String bikeInfraFile, String outputFile) {
        this.comparisonFile = comparisonFile;
        this.weatherDate = weatherDate;
        this.quartiersFile = quartiersFile;
        this.bikeInfraFile = bikeInfraFile;
        this.outputFile = outputFile;
    }

    public void run() throws IOException {
        // Load comparison data
        Map<String, ComparisonRow> data = loadComparisonData();
        
        // Add weather context
        if (weatherDate != null) {
            Map<String, Double> weather = WeatherDataFetcher.fetchWeatherData(weatherDate);
            System.out.println("\nWeather context for " + weatherDate + ":");
            System.out.println("  Temperature: " + weather.getOrDefault("avg_temperature", 0.0) + "°C");
            System.out.println("  Precipitation: " + weather.getOrDefault("total_precipitation", 0.0) + "mm");
        }
        
        // Add infrastructure density (simplified - just note if file exists)
        boolean hasInfraData = bikeInfraFile != null && new java.io.File(bikeInfraFile).exists();
        if (hasInfraData) {
            System.out.println("\nBike infrastructure data available: " + bikeInfraFile);
            System.out.println("  (Infrastructure density analysis can be added here)");
        }
        
        // Add neighborhood info (simplified - just note if file exists)
        boolean hasQuartiersData = quartiersFile != null && new java.io.File(quartiersFile).exists();
        if (hasQuartiersData) {
            System.out.println("\nNeighborhood boundaries available: " + quartiersFile);
            System.out.println("  (Neighborhood-level aggregation can be added here)");
        }
        
        // Write enhanced output
        writeEnhancedOutput(data, weatherDate);
        
        System.out.println("\nEnhanced comparison written to: " + outputFile);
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

    private void writeEnhancedOutput(Map<String, ComparisonRow> data, String weatherDate) throws IOException {
        try (FileWriter writer = new FileWriter(outputFile)) {
            writer.write("section_id,simulated_frequency,geovelo_frequency,difference,ratio");
            if (weatherDate != null) {
                writer.write(",weather_date,weather_temp,weather_precip");
            }
            writer.write("\n");
            
            for (ComparisonRow row : data.values()) {
                writer.write(row.sectionId + "," + row.simFreq + "," + 
                           String.format("%.2f", row.geoFreq) + "," +
                           String.format("%.2f", row.geoFreq - row.simFreq) + "," +
                           String.format("%.2f", row.simFreq > 0 ? row.geoFreq / row.simFreq : 0));
                
                if (weatherDate != null) {
                    Map<String, Double> weather = WeatherDataFetcher.fetchWeatherData(weatherDate);
                    writer.write("," + weatherDate + "," +
                               String.format("%.1f", weather.getOrDefault("avg_temperature", 0.0)) + "," +
                               String.format("%.1f", weather.getOrDefault("total_precipitation", 0.0)));
                }
                writer.write("\n");
            }
        }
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
            System.out.println("Usage: EnhancedComparison <comparison.csv> <output.csv> [weather_date] [quartiers.geojson] [bike_infra.geojson]");
            System.out.println("Example: EnhancedComparison scenarios/paris_small/comparison_v2.csv scenarios/paris_small/enhanced_comparison.csv 2024-01-15");
            System.exit(1);
        }
        
        String comparisonFile = args[0];
        String outputFile = args[1];
        String weatherDate = args.length > 2 ? args[2] : null;
        String quartiersFile = args.length > 3 ? args[3] : null;
        String bikeInfraFile = args.length > 4 ? args[4] : null;
        
        EnhancedComparison enhancer = new EnhancedComparison(
            comparisonFile, weatherDate, quartiersFile, bikeInfraFile, outputFile
        );
        enhancer.run();
    }
}

