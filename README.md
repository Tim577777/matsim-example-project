# Paris Cycling Simulation - MATSim vs Geovelo Comparison

## Quick Start

**To run everything (networks, simulations, visualizations):**

```bash
./open_all_visualizations.sh
```
(It takes about 30 mins to run this command, but it should start where it was left in case it stops) 

This single command will:
1. Check and install Python dependencies (if needed)
2. Generate networks (base and extended)
3. Generate OSM weights for OD pair generation
4. Generate OD pairs (20k and 40k agents)
5. Run all simulations (base, extended 20k, extended 40k)
6. Generate metrics from simulation results
7. Generate all visualizations (dashboard, maps)
8. Open all visualizations in your browser

**Requirements:**
- Python 3.8+ (automatically checked and dependencies installed)
- Java 21+ (required for MATSim simulations)
- Maven (included via `mvnw` wrapper)

The script will automatically:
- Create Python virtual environment if it doesn't exist
- Install Python packages from `requirements.txt` if needed
- Generate all required files (networks, OD pairs, weights) if missing
- Run simulations if results don't exist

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

## Manual Usage (Advanced)

If you want to run individual components manually:

### Run Base Simulation

```bash
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation"
```

### Generate Metrics

```bash
python3 generate_metrics.py
python3 metrics_dashboard.py
```

### Generate Individual Visualizations

```bash
python3 visualize_map.py          # Comparison map
python3 visualize_test_routes.py  # Test routes map
python3 visualize_40k_simulation.py  # 40k simulation map
python3 visualize_dual_simulation.py  # Dual simulation comparison
```

## Objective

The goal is to make the agent simulation as close to reality as possible, enabling:
- Understanding cyclist behavior patterns
- Evaluating network utilization
- Testing different scenarios (infrastructure changes, policies)

Comparison with Geovelo data helps ensure the simulation is realistic and reliable.
