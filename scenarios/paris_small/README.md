# Paris Cycling Simulation - Proof of Concept

This directory contains the results of a small-scale MATSim simulation of cycling in the 1er Arrondissement of Paris.

## Files

- `network.xml` - MATSim network (3857 links, 3510 nodes)
- `population.xml` - Synthetic cycling population (1000 agents)
- `config.xml` - MATSim configuration
- `network_section_mapping.csv` - Mapping between section IDs and link IDs
- `simulated_frequencies.csv` - Extracted simulation results
- `comparison.csv` - Comparison between simulated and Geovelo frequencies
- `visualize_comparison.py` - Python script to create scatter plot

## Results Summary

### Version 2 (5000 agents, improved):
- **Matched sections**: 1354
- **Correlation coefficient**: 0.0615
- **Mean Absolute Error**: 55.88
- **Mean simulated frequency**: 13.09 (daily) / 392.66 (monthly est.)
- **Mean Geovelo frequency**: 56.46 (monthly average)
- **Ratio (sim monthly / geo)**: 6.96
- **Estimated Geovelo coverage**: ~14.4% of simulated cyclists

### Version 1 (1000 agents, initial):
- **Matched sections**: 552
- **Correlation coefficient**: 0.0835
- **Mean Absolute Error**: 59.56
- **Mean simulated frequency**: 6.50 (daily)
- **Mean Geovelo frequency**: 62.13 (monthly average)

**Note**: See ANALYSIS.md for detailed analysis of issues and limitations.

## Usage

### Option 1: Use GUI (Recommended for beginners)
```bash
# Build and run GUI
./mvnw clean package
java -jar matsim-example-project-0.0.1-SNAPSHOT.jar

# Or run GUI directly
./mvnw exec:java -Dexec.mainClass="org.matsim.gui.ParisCyclingGUI"
```

See `GUI_USAGE.md` for detailed GUI instructions.

### Option 2: Run simulation directly:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation"
```

### Extract results:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SimpleResultExtractor" \
  -Dexec.args="output/ITERS/it.2/2.legs.csv.gz scenarios/paris_small/network_section_mapping.csv scenarios/paris_small/simulated_frequencies.csv"
```

### Compare with Geovelo:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.CompareResults" \
  -Dexec.args="scenarios/paris_small/simulated_frequencies.csv SectionStatsParis2024Monthly.csv scenarios/paris_small/comparison.csv"
```

**Latest results**: `comparison_v2.csv` (5000 agents)

### Visualize:
```bash
cd scenarios/paris_small
python3 visualize_comparison.py comparison.csv
# (requires: pip install matplotlib)
```

## Notes

- This is a proof-of-concept with simplified assumptions
- Simulation uses 1000 agents with home-work-home patterns
- Only 2 iterations were run (no convergence)
- Comparison shows low correlation, which is expected for a basic simulation without calibration

