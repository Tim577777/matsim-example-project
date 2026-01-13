package org.matsim.project.paris;

import org.matsim.api.core.v01.network.Network;
import org.matsim.core.network.io.NetworkWriter;
import org.matsim.contrib.osm.networkReader.SupersonicOsmNetworkReader;
import org.matsim.core.utils.geometry.transformations.TransformationFactory;

/**
 * Build a MATSim network from an OSM (pbf or osm) extract with bike allowed everywhere.
 * Usage:
 *  java org.matsim.project.paris.BuildOsmNetwork input.osm.pbf output_network.xml
 */
public class BuildOsmNetwork {
    public static void main(String[] args) {
        String input = args.length > 0 ? args[0] : "data/osm/ile-de-france.osm.pbf";
        String output = args.length > 1 ? args[1] : "network_osm.xml";

        System.out.println("Reading OSM: " + input);
        // WGS84 -> WGS84 (no-op) transform; Supersonic reader keeps OSM bike tags
        var ct = TransformationFactory.getCoordinateTransformation(TransformationFactory.WGS84, TransformationFactory.WGS84);
        var reader = new SupersonicOsmNetworkReader.Builder()
                .setCoordinateTransformation(ct)
                .build();
        Network built = reader.read(java.nio.file.Path.of(input));

        System.out.println("Writing network: " + output);
        new NetworkWriter(built).write(output);
        System.out.println("Done. Nodes: " + built.getNodes().size() + " links: " + built.getLinks().size());
    }
}

