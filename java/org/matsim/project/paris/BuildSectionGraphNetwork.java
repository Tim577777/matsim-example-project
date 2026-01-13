package org.matsim.project.paris;

/**
 * CLI wrapper to run ParisNetworkConverter.
 * Usage:
 *   java org.matsim.project.paris.BuildSectionGraphNetwork <inputCsv> <outputNetwork> <arrondissements>
 * Example:
 *   java org.matsim.project.paris.BuildSectionGraphNetwork SectionGraphParis.csv network_sectiongraph.xml "1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement"
 */
public class BuildSectionGraphNetwork {
    public static void main(String[] args) throws Exception {
        String input = args.length > 0 ? args[0] : "SectionGraphParis.csv";
        String output = args.length > 1 ? args[1] : "network_sectiongraph.xml";
        String arrs = args.length > 2 ? args[2] : "1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement";
        ParisNetworkConverter conv = new ParisNetworkConverter(input, output, arrs);
        conv.convert();
    }
}

