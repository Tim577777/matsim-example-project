package org.matsim.gui;

import org.matsim.project.paris.RunParisCyclingSimulation;
import org.matsim.run.gui.Gui;

/**
 * GUI for Paris cycling simulation.
 * Allows easy configuration and running of the Paris cycling simulation.
 */
public class ParisCyclingGUI {

	public static void main(String[] args) {
		Gui.show("Paris Cycling Simulation - MATSim GUI", RunParisCyclingSimulation.class);
	}

}

