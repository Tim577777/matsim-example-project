# Running Improved Simulation

## Status

✅ **Config updated**: Uses `population_v3.xml` with shopping/leisure activities
✅ **Network routing enabled**: Bike mode uses network routing (not teleported)
✅ **Population generated**: 5000 agents with 30% doing shopping/leisure

## Next Steps

### 1. Run Simulation
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation"
```

Or in background:
```bash
nohup ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation" > sim_output.log 2>&1 &
tail -f sim_output.log  # Monitor progress
```

### 2. Extract Results
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SimpleResultExtractor" \
  -Dexec.args="output/ITERS/it.2/2.legs.csv.gz scenarios/paris_small/network_section_mapping.csv scenarios/paris_small/simulated_frequencies_v3.csv"
```

### 3. Compare with Geovelo
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.CompareResults" \
  -Dexec.args="scenarios/paris_small/simulated_frequencies_v3.csv SectionStatsParis2024Monthly.csv scenarios/paris_small/comparison_v3.csv"
```

### 4. Spatial Analysis
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SpatialAnalysis" \
  -Dexec.args="scenarios/paris_small/comparison_v3.csv scenarios/paris_small/spatial_analysis_v3.csv"
```

## Expected Improvements

With network-based routing and additional activities:
- **More link counts**: Network routing captures all links in routes
- **More trips**: 30% of agents have extra shopping/leisure trips
- **Better correlation**: Should improve from 0.06

## Notes

- Network-based routing may be slower than teleportation
- More activities = more computation time
- Check `sim_output.log` for progress

