# Paris Cycling Simulation - MATSim vs Geovelo Comparison

## Project Goal

This project aims to create a **reality-based cycling simulation** for Paris arrondissements 1-4 using the **MATSim agent algorithm** and compare the simulation results with **Geovelo's actual cycling volumes**.

### Core Concept

1. **MATSim Agents Simulation**: Model cyclist movement using agents in Paris arrondissements 1-4
   - Generate synthetic population of cyclists
   - Simulate their movement through the network
   - Calculate link-level traffic volumes

2. **Reference (Geovelo aggregate)**: Use Geovelo's actual cycling volumes as comparison baseline
   - Aggregated data from Paris arrondissements 1-4
   - Monthly average cycling volumes

3. **Comparison**: Evaluate how well the agent simulation can model real cycling volumes
   - Correlations (Pearson, Spearman)
   - Mean Absolute Error (MAE)
   - Top-5% link overlap
   - Gini coefficient (distribution inequality)

## Project Structure

### Files

**Geovelo Data:**
- `SectionGraphParis.csv` - Network sections (geometry, arrondissement)
- `SectionStatsParis2024Monthly.csv` - Actual cycling volumes (monthly averages)

**MATSim Simulation:**
- `network_sectiongraph_connected.xml` - MATSim network (arrondissements 1-4)
- `network_sectiongraph_section_mapping.csv` - Link-to-section mapping
- `config.xml` - MATSim configuration
- `osm_node_weights.csv`, `osm_zone_weights.csv` - OSM-based weights for population generation

**Code:**
- `java/org/matsim/project/paris/RunParisCyclingSimulation.java` - Main simulation
- `java/org/matsim/project/paris/ParisPopulationGenerator.java` - Population generation
- `java/org/matsim/project/paris/EventsToLinkVolumes.java` - Results extraction
- `metrics_dashboard.py` - Comparison dashboard

**Output:**
- `output/output_links.csv.gz` - Simulation link-level traffic volumes

## Usage

### 1. Run Simulation

```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation"
```

### 2. Extract Results

```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.EventsToLinkVolumes" \
  -Dexec.args="output/ITERS/it.0/0.events.xml.gz network_sectiongraph_connected.xml output/output_links.csv.gz bike"
```

### 3. Generate Dashboard

```bash
python3 metrics_dashboard.py
```

Open `metrics_dashboard.html` in your browser to compare:
- **MATSim Agents Simulation** results
- **Reference (Geovelo aggregate)** data
- Comparison metrics (correlations, MAE, etc.)

### 4. Open All Visualizations (Quick Start)

To open all visualizations (dashboard, main map, and test routes map) at once:

```bash
./open_all_visualizations.sh
```

This will:
1. Generate the metrics dashboard (`metrics_dashboard.html`)
2. Generate the main comparison map (`comparison_map.html`)
3. Generate the test routes map (`test_routes_map.html`)
4. Open all three in your browser (three tabs)

## Objective

The goal is to make the agent simulation as close to reality as possible, enabling:
- Understanding cyclist behavior patterns
- Evaluating network utilization
- Testing different scenarios (infrastructure changes, policies)

Comparison with Geovelo data helps ensure the simulation is realistic and reliable.
