package org.matsim.project.paris;

import java.io.BufferedReader;
import java.io.FileWriter;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Fetches Paris open data from various APIs (Quartiers, Bike Infrastructure, Speed Zones).
 */
public class ParisDataFetcher {

    /**
     * Fetches Paris neighborhood boundaries (Quartiers).
     */
    public static void fetchQuartiers(String outputFile) {
        try {
            String urlString = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/quartier_paris/exports/geojson";
            URL url = new java.net.URI(urlString).toURL();
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(10000);
            
            int responseCode = conn.getResponseCode();
            if (responseCode == HttpURLConnection.HTTP_OK) {
                BufferedReader in = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                StringBuilder response = new StringBuilder();
                String line;
                while ((line = in.readLine()) != null) {
                    response.append(line);
                }
                in.close();
                
                // Save to file
                try (FileWriter writer = new FileWriter(outputFile)) {
                    writer.write(response.toString());
                }
                System.out.println("Quartiers data saved to: " + outputFile);
            } else {
                System.err.println("Quartiers API returned code: " + responseCode);
            }
        } catch (Exception e) {
            System.err.println("Error fetching quartiers: " + e.getMessage());
            e.printStackTrace();
        }
    }

    /**
     * Fetches Paris bike infrastructure (Pistes Cyclables).
     */
    public static void fetchBikeInfrastructure(String outputFile) {
        try {
            // Try alternative API endpoint
            String urlString = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/reseau-cyclable/exports/geojson";
            URL url = new java.net.URI(urlString).toURL();
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(10000);
            
            int responseCode = conn.getResponseCode();
            if (responseCode == HttpURLConnection.HTTP_OK) {
                BufferedReader in = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                StringBuilder response = new StringBuilder();
                String line;
                while ((line = in.readLine()) != null) {
                    response.append(line);
                }
                in.close();
                
                // Save to file
                try (FileWriter writer = new FileWriter(outputFile)) {
                    writer.write(response.toString());
                }
                System.out.println("Bike infrastructure data saved to: " + outputFile);
            } else {
                System.err.println("Bike infrastructure API returned code: " + responseCode);
            }
        } catch (Exception e) {
            System.err.println("Error fetching bike infrastructure: " + e.getMessage());
            e.printStackTrace();
        }
    }

    /**
     * Fetches Paris 30 km/h speed zones.
     */
    public static void fetchSpeedZones(String outputFile) {
        try {
            // Try alternative API endpoint
            String urlString = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/limites-30-km-h/exports/geojson";
            URL url = new java.net.URI(urlString).toURL();
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(10000);
            
            int responseCode = conn.getResponseCode();
            if (responseCode == HttpURLConnection.HTTP_OK) {
                BufferedReader in = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                StringBuilder response = new StringBuilder();
                String line;
                while ((line = in.readLine()) != null) {
                    response.append(line);
                }
                in.close();
                
                // Save to file
                try (FileWriter writer = new FileWriter(outputFile)) {
                    writer.write(response.toString());
                }
                System.out.println("Speed zones data saved to: " + outputFile);
            } else {
                System.err.println("Speed zones API returned code: " + responseCode);
            }
        } catch (Exception e) {
            System.err.println("Error fetching speed zones: " + e.getMessage());
            e.printStackTrace();
        }
    }

    public static void main(String[] args) {
        if (args.length < 1) {
            System.out.println("Usage: ParisDataFetcher <quartiers|bike|zones|all> [output_dir]");
            System.out.println("Example: ParisDataFetcher all scenarios/paris_small/external_data");
            System.exit(1);
        }
        
        String command = args[0];
        String outputDir = args.length > 1 ? args[1] : "scenarios/paris_small/external_data";
        
        // Create output directory if it doesn't exist
        java.io.File dir = new java.io.File(outputDir);
        if (!dir.exists()) {
            dir.mkdirs();
        }
        
        if ("quartiers".equals(command) || "all".equals(command)) {
            fetchQuartiers(outputDir + "/quartiers_paris.geojson");
        }
        if ("bike".equals(command) || "all".equals(command)) {
            fetchBikeInfrastructure(outputDir + "/pistes_cyclables.geojson");
        }
        if ("zones".equals(command) || "all".equals(command)) {
            fetchSpeedZones(outputDir + "/zone_30.geojson");
        }
        
        System.out.println("Data fetching complete!");
    }
}

