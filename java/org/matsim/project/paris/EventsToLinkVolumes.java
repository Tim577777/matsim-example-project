package org.matsim.project.paris;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.events.LinkEnterEvent;
import org.matsim.api.core.v01.events.handler.LinkEnterEventHandler;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.events.EventsUtils;
import org.matsim.core.network.io.MatsimNetworkReader;
import org.matsim.core.scenario.ScenarioUtils;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.zip.GZIPOutputStream;

/**
 * Post-process MATSim events to aggregate bike link volumes into output_links.csv.gz.
 * Writes ALL links from the network, including those with zero traffic (vol_bike=0).
 * Usage:
 *   java org.matsim.project.paris.EventsToLinkVolumes inputEvents.gz network.xml output_links.csv.gz [mode]
 * Default mode is "bike".
 */
public class EventsToLinkVolumes {
    public static void main(String[] args) throws IOException {
        if (args.length < 3) {
            System.err.println("Usage: java ...EventsToLinkVolumes <events.xml(.gz)> <network.xml> <output_links.csv.gz> [mode]");
            System.err.println("Example: java ...EventsToLinkVolumes output/events.xml.gz network_sectiongraph_connected.xml output/output_links.csv.gz bike");
            System.exit(1);
        }
        String eventsPath = args[0];
        String networkPath = args[1];
        String outputPath = args[2];
        String mode = args.length > 3 ? args[3] : "bike";

        // Load network to get all links
        System.out.println("Loading network from: " + networkPath);
        Config config = ConfigUtils.createConfig();
        Scenario scenario = ScenarioUtils.createScenario(config);
        new MatsimNetworkReader(scenario.getNetwork()).readFile(networkPath);
        Network network = scenario.getNetwork();
        System.out.println("Network loaded: " + network.getLinks().size() + " links");

        // Process events
        var handler = new ModeFilteredLinkEnterCounter(mode);
        var manager = EventsUtils.createEventsManager();
        manager.addHandler(handler);
        System.out.println("Processing events from: " + eventsPath);
        try {
            EventsUtils.readEvents(manager, eventsPath);
            System.out.println("Events processed successfully: " + handler.getCounts().size() + " links with traffic");
        } catch (Exception e) {
            System.err.println("WARNING: Error reading events file (file may be corrupted or incomplete): " + e.getMessage());
            System.err.println("Continuing with partial results...");
            System.out.println("Partial events processed: " + handler.getCounts().size() + " links with traffic");
        }

        // Write CSV with ALL links from network
        writeCsv(outputPath, network, handler.getCounts());
        System.out.println("Wrote link volumes for mode=" + mode + " to " + outputPath +
                " (total links=" + network.getLinks().size() + ", with traffic=" + handler.getCounts().size() + ")");
    }

    private static void writeCsv(String path, Network network, Map<Id<Link>, Integer> counts) throws IOException {
        try (BufferedWriter w = new BufferedWriter(new java.io.OutputStreamWriter(new GZIPOutputStream(Files.newOutputStream(Path.of(path)))))) {
            w.write("link,vol_bike\n");
            // Write ALL links from network, including those with zero traffic
            for (Link link : network.getLinks().values()) {
                Id<Link> linkId = link.getId();
                int volume = counts.getOrDefault(linkId, 0);
                w.write(linkId.toString());
                w.write(",");
                w.write(Integer.toString(volume));
                w.write("\n");
            }
        }
    }

    private static class ModeFilteredLinkEnterCounter implements LinkEnterEventHandler {
        @SuppressWarnings("unused")
        private final String mode;
        private final Map<Id<Link>, Integer> counts = new HashMap<>();

        ModeFilteredLinkEnterCounter(String mode) {
            this.mode = mode;
        }

        @Override
        public void handleEvent(LinkEnterEvent event) {
            // In this bike-only sim, count every link enter
            counts.merge(event.getLinkId(), 1, Integer::sum);
        }

        Map<Id<Link>, Integer> getCounts() {
            return counts;
        }
    }
}

