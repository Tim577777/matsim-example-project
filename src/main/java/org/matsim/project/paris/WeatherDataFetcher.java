package org.matsim.project.paris;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.Map;

/**
 * Fetches weather data from Open-Meteo API for Paris.
 * Used to understand weather effects on cycling patterns.
 */
public class WeatherDataFetcher {

    private static final String API_URL = "https://api.open-meteo.com/v1/forecast";
    private static final double PARIS_LAT = 48.8566;
    private static final double PARIS_LON = 2.3522;

    /**
     * Fetches historical weather data for a specific date.
     * @param date Date in format YYYY-MM-DD
     * @return Map with temperature and precipitation data
     */
    public static Map<String, Double> fetchWeatherData(String date) {
        Map<String, Double> weatherData = new HashMap<>();
        
        try {
            // Parse date
            LocalDate localDate = LocalDate.parse(date, DateTimeFormatter.ISO_DATE);
            String startDate = localDate.format(DateTimeFormatter.ISO_DATE);
            String endDate = localDate.plusDays(1).format(DateTimeFormatter.ISO_DATE);
            
            // Build API URL
            String urlString = String.format(
                "%s?latitude=%.4f&longitude=%.4f&start_date=%s&end_date=%s&hourly=temperature_2m,precipitation",
                API_URL, PARIS_LAT, PARIS_LON, startDate, endDate
            );
            
            URL url = new java.net.URI(urlString).toURL();
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(5000);
            
            int responseCode = conn.getResponseCode();
            if (responseCode == HttpURLConnection.HTTP_OK) {
                BufferedReader in = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                StringBuilder response = new StringBuilder();
                String line;
                while ((line = in.readLine()) != null) {
                    response.append(line);
                }
                in.close();
                
                // Parse JSON
                JsonObject json = JsonParser.parseString(response.toString()).getAsJsonObject();
                if (json.has("hourly")) {
                    JsonObject hourly = json.getAsJsonObject("hourly");
                    
                    // Calculate daily averages
                    if (hourly.has("temperature_2m") && hourly.has("precipitation")) {
                        var temps = hourly.getAsJsonArray("temperature_2m");
                        var precips = hourly.getAsJsonArray("precipitation");
                        
                        double sumTemp = 0;
                        double sumPrecip = 0;
                        int count = 0;
                        
                        for (int i = 0; i < Math.min(temps.size(), precips.size()); i++) {
                            if (!temps.get(i).isJsonNull() && !precips.get(i).isJsonNull()) {
                                sumTemp += temps.get(i).getAsDouble();
                                sumPrecip += precips.get(i).getAsDouble();
                                count++;
                            }
                        }
                        
                        if (count > 0) {
                            weatherData.put("avg_temperature", sumTemp / count);
                            weatherData.put("total_precipitation", sumPrecip);
                        }
                    }
                }
            } else {
                System.err.println("Weather API returned code: " + responseCode);
            }
        } catch (Exception e) {
            System.err.println("Error fetching weather data: " + e.getMessage());
            e.printStackTrace();
        }
        
        return weatherData;
    }

    public static void main(String[] args) {
        if (args.length < 1) {
            System.out.println("Usage: WeatherDataFetcher <date YYYY-MM-DD>");
            System.out.println("Example: WeatherDataFetcher 2024-01-15");
            System.exit(1);
        }
        
        String date = args[0];
        Map<String, Double> weather = fetchWeatherData(date);
        
        System.out.println("Weather data for " + date + ":");
        System.out.println("Average temperature: " + weather.getOrDefault("avg_temperature", 0.0) + "°C");
        System.out.println("Total precipitation: " + weather.getOrDefault("total_precipitation", 0.0) + "mm");
    }
}

