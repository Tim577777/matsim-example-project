package org.matsim.project.paris;

import org.matsim.api.core.v01.Scenario;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.controler.Controler;
import org.matsim.core.controler.OutputDirectoryHierarchy.OverwriteFileSetting;
import org.matsim.core.scenario.ScenarioUtils;
// Uncomment to enable live visualization:
// import org.matsim.contrib.otfvis.OTFVisLiveModule;

/**
 * Main runner for Paris cycling simulation.
 */
public class RunParisCyclingSimulation {

	public static void main(String[] args) {

		Config config;
		if (args == null || args.length == 0 || args[0] == null) {
			config = ConfigUtils.loadConfig("scenarios/paris_small/config.xml");
		} else {
			config = ConfigUtils.loadConfig(args);
		}

		config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);

		// ---
		
		Scenario scenario = ScenarioUtils.loadScenario(config);

		// ---
		
		Controler controler = new Controler(scenario);

		// Optional: Enable live visualization (uncomment to see simulation in real-time)
		// Note: This may slow down the simulation significantly
		// Uncomment the import above and this line:
		// controler.addOverridingModule(new OTFVisLiveModule());

		// ---
		
		controler.run();
		
		System.out.println("Simulation complete! Results in: " + config.controller().getOutputDirectory());
	}
}

