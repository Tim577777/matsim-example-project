package org.matsim.project.paris;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.NetworkFactory;
import org.matsim.api.core.v01.network.Node;
import org.matsim.core.network.NetworkUtils;
import org.matsim.core.utils.geometry.CoordinateTransformation;
import org.matsim.core.utils.geometry.transformations.TransformationFactory;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.*;

/**
 * Converts Paris section graph CSV data to MATSim network format.
 * Filters by arrondissement and creates a basic bicycle network.
 */
public class ParisNetworkConverter {

    private static final double DEFAULT_BICYCLE_SPEED = 4.17; // 15 km/h in m/s
    private static final double DEFAULT_CAPACITY = 1000.0; // vehicles per hour
    private static final String BICYCLE_MODE = "bike";

    private final String inputCsvPath;
    private final String outputNetworkPath;
    private final String[] arrondissements;
    private final Map<String, Id<Link>> sectionIdToLinkId = new HashMap<>();
    private final Map<String, Node> coordToNode = new HashMap<>();
    private int nodeCounter = 1;
    private int linkCounter = 1;

    public ParisNetworkConverter(String inputCsvPath, String outputNetworkPath, String arrondissementsStr) {
        this.inputCsvPath = inputCsvPath;
        this.outputNetworkPath = outputNetworkPath;
        this.arrondissements = arrondissementsStr.split(",");
        // Trim whitespace
        for (int i = 0; i < arrondissements.length; i++) {
            arrondissements[i] = arrondissements[i].trim();
        }
    }

    public void convert() throws IOException {
        Network network = NetworkUtils.createNetwork();
        NetworkFactory factory = network.getFactory();

        // Coordinate transformation: WGS84 to WGS84 (no transformation needed, but set CRS)
        CoordinateTransformation transformation = TransformationFactory.getCoordinateTransformation(
                TransformationFactory.WGS84, TransformationFactory.WGS84);

        System.out.println("Reading CSV file: " + inputCsvPath);
        System.out.println("Filtering for arrondissements: " + String.join(", ", arrondissements));

        try (BufferedReader reader = new BufferedReader(new FileReader(inputCsvPath))) {
            String header = reader.readLine();
            if (header == null) {
                throw new IOException("Empty CSV file");
            }

            String[] headers = parseCsvLine(header);
            int cityNameIndex = findColumnIndex(headers, "city_name");
            int idIndex = findColumnIndex(headers, "id");
            int geometryIndex = findColumnIndex(headers, "geometry");
            int lengthIndex = findColumnIndex(headers, "section_length");

            if (cityNameIndex == -1 || idIndex == -1 || geometryIndex == -1 || lengthIndex == -1) {
                throw new IOException("Required columns not found in CSV");
            }

            String line;
            int processedCount = 0;
            int filteredCount = 0;

            while ((line = reader.readLine()) != null) {
                processedCount++;
                if (processedCount % 10000 == 0) {
                    System.out.println("Processed " + processedCount + " lines...");
                }

                String[] fields = parseCsvLine(line);
                if (fields.length <= Math.max(cityNameIndex, Math.max(idIndex, Math.max(geometryIndex, lengthIndex)))) {
                    continue;
                }

                String cityName = fields[cityNameIndex].replace("\"", "");
                boolean found = false;
                for (String arr : arrondissements) {
                    if (cityName.equals(arr)) {
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    continue;
                }

                filteredCount++;
                String sectionId = fields[idIndex].replace("\"", "");
                String geometry = fields[geometryIndex].replace("\"", "");
                String lengthStr = fields[lengthIndex].replace("\"", "");

                double length;
                try {
                    length = Double.parseDouble(lengthStr);
                } catch (NumberFormatException e) {
                    // Calculate from geometry if length not available
                    length = calculateLengthFromGeometry(geometry);
                }

                // Parse LINESTRING geometry
                List<Coord> coords = parseLinestring(geometry);
                if (coords.size() < 2) {
                    continue; // Skip invalid geometries
                }

                // Create nodes and links
                Node fromNode = getOrCreateNode(network, factory, coords.get(0), transformation);
                Node toNode = getOrCreateNode(network, factory, coords.get(coords.size() - 1), transformation);

                // Create link
                Id<Link> linkId = Id.create("link_" + linkCounter++, Link.class);
                Link link = factory.createLink(linkId, fromNode, toNode);
                link.setLength(length);
                link.setFreespeed(DEFAULT_BICYCLE_SPEED);
                link.setCapacity(DEFAULT_CAPACITY);
                link.setAllowedModes(Set.of(BICYCLE_MODE, "car", "walk"));
                network.addLink(link);

                sectionIdToLinkId.put(sectionId, linkId);
            }

            System.out.println("Total processed: " + processedCount);
            System.out.println("Filtered sections: " + filteredCount);
            System.out.println("Created nodes: " + network.getNodes().size());
            System.out.println("Created links: " + network.getLinks().size());
        }

        // Set coordinate system
        network.getAttributes().putAttribute("coordinateSystem", TransformationFactory.WGS84);

        // Write network
        System.out.println("Writing network to: " + outputNetworkPath);
        org.matsim.core.network.io.NetworkWriter writer = new org.matsim.core.network.io.NetworkWriter(network);
        writer.write(outputNetworkPath);

        // Write section ID to link ID mapping
        String mappingPath = outputNetworkPath.replace(".xml", "_section_mapping.csv");
        try (java.io.FileWriter mappingWriter = new java.io.FileWriter(mappingPath)) {
            mappingWriter.write("section_id,link_id\n");
            for (Map.Entry<String, Id<Link>> entry : sectionIdToLinkId.entrySet()) {
                mappingWriter.write(entry.getKey() + "," + entry.getValue() + "\n");
            }
        }
        System.out.println("Section mapping written to: " + mappingPath);

        System.out.println("Conversion complete!");
    }

    public Map<String, Id<Link>> getSectionIdToLinkIdMapping() {
        return Collections.unmodifiableMap(sectionIdToLinkId);
    }

    private String[] parseCsvLine(String line) {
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

    private int findColumnIndex(String[] headers, String columnName) {
        for (int i = 0; i < headers.length; i++) {
            if (headers[i].replace("\"", "").equals(columnName)) {
                return i;
            }
        }
        return -1;
    }

    private List<Coord> parseLinestring(String geometry) {
        List<Coord> coords = new ArrayList<>();
        // Parse LINESTRING (lon1 lat1, lon2 lat2, ...)
        String coordsStr = geometry.replace("LINESTRING (", "").replace(")", "").trim();
        String[] coordPairs = coordsStr.split(",");

        for (String pair : coordPairs) {
            pair = pair.trim();
            String[] lonLat = pair.split("\\s+");
            if (lonLat.length >= 2) {
                try {
                    double lon = Double.parseDouble(lonLat[0]);
                    double lat = Double.parseDouble(lonLat[1]);
                    coords.add(new Coord(lon, lat));
                } catch (NumberFormatException e) {
                    // Skip invalid coordinates
                }
            }
        }
        return coords;
    }

    private double calculateLengthFromGeometry(String geometry) {
        List<Coord> coords = parseLinestring(geometry);
        if (coords.size() < 2) {
            return 100.0; // Default length
        }

        double totalLength = 0.0;
        for (int i = 1; i < coords.size(); i++) {
            Coord prev = coords.get(i - 1);
            Coord curr = coords.get(i);
            // Haversine distance approximation (simplified for small distances)
            double dx = (curr.getX() - prev.getX()) * 111320 * Math.cos(Math.toRadians(prev.getY()));
            double dy = (curr.getY() - prev.getY()) * 111320;
            totalLength += Math.sqrt(dx * dx + dy * dy);
        }
        return totalLength;
    }

    private Node getOrCreateNode(Network network, NetworkFactory factory, Coord coord, CoordinateTransformation transformation) {
        // Round coordinates to avoid duplicate nodes at same location
        String key = String.format("%.6f,%.6f", coord.getX(), coord.getY());
        Node node = coordToNode.get(key);

        if (node == null) {
            Coord transformedCoord = transformation.transform(coord);
            Id<Node> nodeId = Id.create("node_" + nodeCounter++, Node.class);
            node = factory.createNode(nodeId, transformedCoord);
            network.addNode(node);
            coordToNode.put(key, node);
        }

        return node;
    }

    public static void main(String[] args) {
        if (args.length < 3) {
            System.out.println("Usage: ParisNetworkConverter <input_csv> <output_network.xml> <arrondissement>");
            System.out.println("Example: ParisNetworkConverter SectionGraphParis.csv scenarios/paris_small/network.xml \"1er Arrondissement\"");
            System.exit(1);
        }

        String inputCsv = args[0];
        String outputNetwork = args[1];
        String arrondissement = args[2];

        try {
            ParisNetworkConverter converter = new ParisNetworkConverter(inputCsv, outputNetwork, arrondissement);
            converter.convert();
            System.out.println("\nSection ID to Link ID mapping size: " + converter.getSectionIdToLinkIdMapping().size());
        } catch (IOException e) {
            System.err.println("Error converting network: " + e.getMessage());
            e.printStackTrace();
            System.exit(1);
        }
    }
}

