package org.matsim.project.paris;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/**
 * Compares simulated frequencies with Geovelo data.
 * Calculates correlation and creates comparison CSV for visualization.
 */
public class CompareResults {

    public static void main(String[] args) throws IOException {
        if (args.length < 3) {
            System.out.println("Usage: CompareResults <simulated_frequencies.csv> <geovelo_stats.csv> <output_comparison.csv>");
            System.out.println("Example: CompareResults scenarios/paris_small/simulated_frequencies.csv SectionStatsParis2024Monthly.csv scenarios/paris_small/comparison.csv");
            System.exit(1);
        }

        String simulatedFile = args[0];
        String geoveloFile = args[1];
        String outputFile = args[2];

        // Load simulated frequencies
        Map<String, Integer> simulatedFreqs = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(new FileReader(simulatedFile))) {
            reader.readLine(); // Skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] parts = line.split(",");
                if (parts.length >= 2) {
                    try {
                        String sectionId = parts[0].trim();
                        int freq = Integer.parseInt(parts[1].trim());
                        simulatedFreqs.put(sectionId, freq);
                    } catch (NumberFormatException e) {
                        // Skip invalid rows
                    }
                }
            }
        }

        // Load Geovelo frequencies (filter for 1er Arrondissement and average monthly)
        Map<String, Double> geoveloFreqs = new HashMap<>();
        Map<String, Integer> geoveloCounts = new HashMap<>();
        try (BufferedReader reader = new BufferedReader(new FileReader(geoveloFile))) {
            reader.readLine(); // Skip header
            String line;
            while ((line = reader.readLine()) != null) {
                String[] fields = parseCsvLine(line);
                if (fields.length >= 3) {
                    String sectionId = fields[0].replace("\"", "");
                    try {
                        double onwardFreq = Double.parseDouble(fields[2].replace("\"", ""));
                        double backwardFreq = fields.length > 3 ? Double.parseDouble(fields[3].replace("\"", "")) : 0.0;
                        double avgFreq = (onwardFreq + backwardFreq) / 2.0;
                        
                        // Aggregate monthly data (average)
                        if (geoveloFreqs.containsKey(sectionId)) {
                            double current = geoveloFreqs.get(sectionId);
                            int count = geoveloCounts.get(sectionId);
                            geoveloFreqs.put(sectionId, current + avgFreq);
                            geoveloCounts.put(sectionId, count + 1);
                        } else {
                            geoveloFreqs.put(sectionId, avgFreq);
                            geoveloCounts.put(sectionId, 1);
                        }
                    } catch (NumberFormatException e) {
                        // Skip invalid rows
                    }
                }
            }
        }

        // Calculate averages
        for (String sectionId : geoveloFreqs.keySet()) {
            double sum = geoveloFreqs.get(sectionId);
            int count = geoveloCounts.get(sectionId);
            geoveloFreqs.put(sectionId, sum / count);
        }

        // Write comparison and calculate statistics
        try (FileWriter writer = new FileWriter(outputFile)) {
            writer.write("section_id,simulated_frequency,geovelo_frequency\n");

            int matchedSections = 0;
            double sumSim = 0.0, sumGeo = 0.0, sumSimSq = 0.0, sumGeoSq = 0.0, sumSimGeo = 0.0;
            double sumAbsError = 0.0;

            for (String sectionId : simulatedFreqs.keySet()) {
                int simFreq = simulatedFreqs.get(sectionId);
                Double geoFreqObj = geoveloFreqs.get(sectionId);
                
                if (geoFreqObj != null && geoFreqObj > 0) {
                    double geoFreq = geoFreqObj;
                    matchedSections++;
                    writer.write(sectionId + "," + simFreq + "," + String.format("%.2f", geoFreq) + "\n");

                    sumSim += simFreq;
                    sumGeo += geoFreq;
                    sumSimSq += simFreq * simFreq;
                    sumGeoSq += geoFreq * geoFreq;
                    sumSimGeo += simFreq * geoFreq;
                    sumAbsError += Math.abs(simFreq - geoFreq);
                }
            }

            // Calculate correlation
            if (matchedSections > 0) {
                double meanSim = sumSim / matchedSections;
                double meanGeo = sumGeo / matchedSections;
                double stdSim = Math.sqrt(sumSimSq / matchedSections - meanSim * meanSim);
                double stdGeo = Math.sqrt(sumGeoSq / matchedSections - meanGeo * meanGeo);
                double covariance = (sumSimGeo / matchedSections) - (meanSim * meanGeo);
                double correlation = (stdSim > 0 && stdGeo > 0) ? covariance / (stdSim * stdGeo) : 0.0;
                double mae = sumAbsError / matchedSections;

                // Normalize simulated to monthly (multiply by ~30 days)
                // Note: This is approximate - actual comparison should use daily Geovelo data
                // Also note: Geovelo monthly average may include weekends, weather effects, etc.
                double meanSimMonthly = meanSim * 30.0;
                double ratio = meanSimMonthly / meanGeo;
                
                // Calculate mode share estimate (if Geovelo represents subset of cyclists)
                // This is a rough estimate assuming Geovelo users are a subset
                double estimatedModeShare = meanGeo / meanSimMonthly * 100.0;

                System.out.println("\n=== Comparison Results ===");
                System.out.println("Matched sections: " + matchedSections);
                System.out.println("Correlation coefficient: " + String.format("%.4f", correlation));
                System.out.println("Mean Absolute Error: " + String.format("%.2f", mae));
                System.out.println("Mean simulated frequency (daily): " + String.format("%.2f", meanSim));
                System.out.println("Mean simulated frequency (monthly est.): " + String.format("%.2f", meanSimMonthly));
                System.out.println("Mean Geovelo frequency (monthly): " + String.format("%.2f", meanGeo));
                System.out.println("Ratio (sim monthly / geo): " + String.format("%.2f", ratio));
                if (ratio > 1.0) {
                    System.out.println("Estimated Geovelo coverage: " + String.format("%.1f", estimatedModeShare) + "% of simulated cyclists");
                }
                System.out.println("\nNOTE: Simulated is daily, Geovelo is monthly average.");
                System.out.println("      Low correlation expected due to simplified simulation.");
                System.out.println("      Ratio > 1 suggests Geovelo may represent subset of cyclists.");
                System.out.println("Comparison data written to: " + outputFile);
            } else {
                System.out.println("No matching sections found!");
            }
        }
    }

    private static String[] parseCsvLine(String line) {
        java.util.List<String> fields = new java.util.ArrayList<>();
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
}

