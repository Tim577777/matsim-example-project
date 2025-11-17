# Model Improvements

This document describes the improvements made to the simulation model.

## Implemented Improvements

### 1. Network-Based Routing ✅

**Problem**: Bike mode used teleportation (direct routing), only counting start/end links.

**Solution**: Enabled network-based routing in `config.xml`:
```xml
<module name="routing">
    <param name="networkModes" value="bike,car" />
    <param name="clearDefaultTeleportedModeParams" value="true" />
</module>
```

**Impact**: 
- Now counts ALL links in routes, not just start/end
- More accurate link usage statistics
- Better spatial pattern matching

**Status**: ✅ Implemented

### 2. Additional Activity Types ✅

**Problem**: Only home-work-home patterns (too simple).

**Solution**: Added shopping and leisure activities to `ParisPopulationGenerator.java`:
- 20% of agents do shopping after work
- 10% of agents do leisure after work
- 70% go directly home

**Impact**:
- More realistic activity patterns
- More trips per agent (2-4 trips instead of 2)
- Better comparison with Geovelo (which includes all trip types)

**Status**: ✅ Implemented

### 3. Spatial Analysis Tool ✅

**Problem**: No spatial analysis to identify where differences occur.

**Solution**: Created `SpatialAnalysis.java` that:
- Categorizes sections by difference type (sim_higher, geo_higher, similar)
- Calculates ratios and differences
- Identifies systematic patterns

**Usage**:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SpatialAnalysis" \
  -Dexec.args="scenarios/paris_small/comparison_v2.csv scenarios/paris_small/spatial_analysis.csv"
```

**Impact**:
- Identifies where Geovelo is under-/overrepresented
- Helps explain differences spatially
- Enables targeted improvements

**Status**: ✅ Implemented

## Expected Improvements

With these changes, we expect:
- **Better correlation**: Network routing captures more links
- **More trips**: Shopping/leisure activities add trips
- **Spatial insights**: Can identify problem areas

## Next Steps

1. **Regenerate population** with new activity types
2. **Run simulation** with network-based routing
3. **Extract results** and compare
4. **Run spatial analysis** to identify patterns
5. **Compare** with previous results

## Usage

### Regenerate population with improvements:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.ParisPopulationGenerator" \
  -Dexec.args="scenarios/paris_small/network.xml scenarios/paris_small/population_v3.xml 5000"
```

### Run simulation:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation"
```

### Extract and compare:
```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SimpleResultExtractor" \
  -Dexec.args="output/ITERS/it.2/2.legs.csv.gz scenarios/paris_small/network_section_mapping.csv scenarios/paris_small/simulated_frequencies_v3.csv"

./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.CompareResults" \
  -Dexec.args="scenarios/paris_small/simulated_frequencies_v3.csv SectionStatsParis2024Monthly.csv scenarios/paris_small/comparison_v3.csv"

./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.SpatialAnalysis" \
  -Dexec.args="scenarios/paris_small/comparison_v3.csv scenarios/paris_small/spatial_analysis_v3.csv"
```

## Notes

- Network-based routing may slow down simulation slightly
- More activities = more trips = longer simulation time
- Spatial analysis helps identify where to focus improvements

