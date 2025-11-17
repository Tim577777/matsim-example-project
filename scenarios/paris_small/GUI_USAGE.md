# Using MATSim GUI for Paris Cycling Simulation

## Quick Start

### Option 1: Build and Run GUI (Recommended)

```bash
# 1. Build the project
./mvnw clean package

# 2. Run GUI (double-click the jar or use command line)
java -jar matsim-example-project-0.0.1-SNAPSHOT.jar
```

The GUI will open with Paris cycling simulation as the default scenario.

### Option 2: Run GUI Directly (Development)

```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.gui.ParisCyclingGUI"
```

## Using the GUI

1. **Select Config File**: The GUI will default to `scenarios/paris_small/config.xml`
2. **Configure Parameters**: You can modify:
   - Number of iterations
   - Output directory
   - Network, population, and other settings
3. **Run Simulation**: Click "Run" to start the simulation
4. **View Results**: Results will be saved to the output directory

## Live Visualization (OTFVis)

To see the simulation in real-time on a map:

1. Edit `src/main/java/org/matsim/project/paris/RunParisCyclingSimulation.java`
2. Uncomment this line:
   ```java
   controler.addOverridingModule(new OTFVisLiveModule());
   ```
3. Rebuild and run

**Note**: Live visualization significantly slows down the simulation. Use only for small simulations or debugging.

## Post-Simulation Visualization

After running a simulation, you can visualize the results:

```bash
# Visualize the last iteration
java -cp matsim-example-project-0.0.1-SNAPSHOT.jar \
  org.matsim.contrib.otfvis.RunOTFVis \
  scenarios/paris_small/config.xml
```

Or use the GUI's visualization features.

## Benefits for End Goal Testing

The GUI helps you:
- ✅ Easily modify simulation parameters
- ✅ Visualize cycling flows on a map
- ✅ Compare different scenarios quickly
- ✅ Debug issues visually
- ✅ Present results to others

## Troubleshooting

- **GUI doesn't open**: Make sure you have Java installed and the jar is built
- **Slow visualization**: OTFVis can be slow for large networks. Consider reducing the number of agents or iterations for visualization.
- **Config not found**: Make sure you're running from the project root directory

