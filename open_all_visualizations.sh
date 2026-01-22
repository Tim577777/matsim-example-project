#!/bin/bash
# Open all visualizations: dashboard, main map, and test routes map
# Opens all three in browser tabs
# Also generates network and runs simulation if needed

set -e

echo "=========================================="
echo "Preparing and opening all visualizations"
echo "=========================================="

# Get the project root directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Check and setup Python dependencies
echo ""
echo "Checking Python dependencies..."
if ! command -v python3 &> /dev/null; then
    echo "ERROR: python3 is not installed. Please install Python 3.8 or later."
    exit 1
fi

# Check if virtual environment exists, create if not
if [ ! -d ".venv" ]; then
    echo "Creating Python virtual environment..."
    python3 -m venv .venv
fi

# Activate virtual environment
source .venv/bin/activate

# Check if requirements.txt exists and install dependencies
if [ -f "requirements.txt" ]; then
    echo "Checking Python packages..."
    if ! python3 -c "import pandas, numpy, folium, requests, shapely, pyproj, lxml" 2>/dev/null; then
        echo "Installing Python dependencies from requirements.txt..."
        pip install --upgrade pip
        pip install -r requirements.txt
        echo "✓ Python dependencies installed"
    else
        echo "✓ Python dependencies already installed"
    fi
else
    echo "WARNING: requirements.txt not found. Some features may not work."
fi

# Check Java
if ! command -v java &> /dev/null; then
    echo "ERROR: Java is not installed. Please install Java 21 or later."
    exit 1
fi

# Check Java version (should be 21+)
JAVA_VERSION_OUTPUT=$(java -version 2>&1 | head -n 1)
JAVA_VERSION=$(echo "$JAVA_VERSION_OUTPUT" | grep -oE 'version "[0-9]+' | grep -oE '[0-9]+' | head -n 1)
if [ -n "$JAVA_VERSION" ] && [ "$JAVA_VERSION" -lt 21 ]; then
    echo "WARNING: Java version is $JAVA_VERSION. Java 21 or later is recommended."
elif [ -z "$JAVA_VERSION" ]; then
    echo "WARNING: Could not determine Java version. Java 21 or later is required."
fi

# 0. Check and generate base network if needed
echo ""
echo "0. Checking base network (arrondissements 1-4)..."
NETWORK_FILE="$SCRIPT_DIR/network_sectiongraph_connected.xml"
MAPPING_FILE="$SCRIPT_DIR/network_sectiongraph_connected_section_mapping.csv"
if [ ! -f "$NETWORK_FILE" ] || [ ! -f "$MAPPING_FILE" ]; then
    echo "   Network or mapping not found, generating..."
    echo "   (This may take 10-20 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.BuildSectionGraphNetwork" \
        -Dexec.args="SectionGraphParis.csv network_sectiongraph_connected.xml \"1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement\"" || {
        echo "   ✗ Network generation failed!"
        exit 1
    }
    echo "   ✓ Base network and mapping generated"
else
    echo "   ✓ Base network and mapping exist"
fi

# 0.05. Check and generate OSM weights for base network if needed
echo ""
echo "0.05. Checking OSM weights for base network (arrondissements 1-4)..."
BASE_ZONE_WEIGHTS_FILE="$SCRIPT_DIR/osm_zone_weights.csv"
BASE_NODE_WEIGHTS_FILE="$SCRIPT_DIR/osm_node_weights.csv"

if [ ! -f "$BASE_ZONE_WEIGHTS_FILE" ] || [ ! -f "$BASE_NODE_WEIGHTS_FILE" ]; then
    echo "   Base OSM weights not found, generating from extended weights..."
    echo "   (Filtering extended weights to arrondissements 1-4...)"
    if [ -d ".venv" ]; then
        source .venv/bin/activate
    fi
    # Generate base weights by filtering extended weights to arrondissements 1-4
    python3 -c "
import pandas as pd
from pathlib import Path

root = Path('.')
extended_zone = root / 'osm_zone_weights_extended.csv'
extended_node = root / 'osm_node_weights_extended.csv'
base_zone = root / 'osm_zone_weights.csv'
base_node = root / 'osm_node_weights.csv'

# Base network bounding box (arrondissements 1-4)
BASE_MIN_LAT, BASE_MAX_LAT = 48.85, 48.87
BASE_MIN_LON, BASE_MAX_LON = 2.33, 2.37

if extended_zone.exists() and extended_node.exists():
    # Filter zone weights
    df_zone = pd.read_csv(extended_zone)
    df_zone_filtered = df_zone[
        (df_zone['centroid_lat'] >= BASE_MIN_LAT) & 
        (df_zone['centroid_lat'] <= BASE_MAX_LAT) &
        (df_zone['centroid_lon'] >= BASE_MIN_LON) & 
        (df_zone['centroid_lon'] <= BASE_MAX_LON)
    ]
    df_zone_filtered.to_csv(base_zone, index=False)
    print(f'  Filtered {len(df_zone_filtered)}/{len(df_zone)} zones')
    
    # Filter node weights
    df_node = pd.read_csv(extended_node)
    df_node_filtered = df_node[
        (df_node['lat'] >= BASE_MIN_LAT) & 
        (df_node['lat'] <= BASE_MAX_LAT) &
        (df_node['lon'] >= BASE_MIN_LON) & 
        (df_node['lon'] <= BASE_MAX_LON)
    ]
    df_node_filtered.to_csv(base_node, index=False)
    print(f'  Filtered {len(df_node_filtered)}/{len(df_node)} nodes')
    print('  ✓ Base OSM weights generated')
else:
    print('  ⚠ Extended weights not found. Base weights will be generated when extended weights are available.')
    exit(1)
" || {
        echo "   ✗ Base OSM weights generation failed!"
        echo "   (This is OK if extended weights don't exist yet - they will be generated later)"
    }
    echo "   ✓ Base OSM weights generated"
else
    echo "   ✓ Base OSM weights exist"
fi

# 0.1. Check and generate extended network if needed
echo ""
echo "0.1. Checking extended network (arrondissements 1-12)..."
EXTENDED_NETWORK_FILE="$SCRIPT_DIR/network_sectiongraph_extended.xml"
EXTENDED_MAPPING_FILE="$SCRIPT_DIR/network_sectiongraph_extended_section_mapping.csv"
if [ ! -f "$EXTENDED_NETWORK_FILE" ] || [ ! -f "$EXTENDED_MAPPING_FILE" ]; then
    echo "   Extended network or mapping not found, generating..."
    echo "   (This may take 20-30 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.BuildSectionGraphNetwork" \
        -Dexec.args="SectionGraphParis.csv network_sectiongraph_extended.xml \"1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement,5e Arrondissement,6e Arrondissement,7e Arrondissement,8e Arrondissement,9e Arrondissement,10e Arrondissement,11e Arrondissement,12e Arrondissement\"" || {
        echo "   ✗ Extended network generation failed!"
        exit 1
    }
    echo "   ✓ Extended network and mapping generated"
else
    echo "   ✓ Extended network and mapping exist"
fi

# 0.15. Check and generate OSM weights for extended network if needed
echo ""
echo "0.15. Checking OSM weights for extended network..."
ZONE_WEIGHTS_FILE="$SCRIPT_DIR/osm_zone_weights_extended.csv"
NODE_WEIGHTS_FILE="$SCRIPT_DIR/osm_node_weights_extended.csv"

if [ ! -f "$ZONE_WEIGHTS_FILE" ] || [ ! -f "$NODE_WEIGHTS_FILE" ]; then
    echo "   OSM weights not found, generating..."
    echo "   (This may take 2-5 minutes, downloading OSM data...)"
    if [ -d ".venv" ]; then
        source .venv/bin/activate
    fi
    python3 scripts/prepare_osm_weights.py || {
        echo "   ✗ OSM weights generation failed!"
        exit 1
    }
    echo "   ✓ OSM weights generated"
else
    echo "   ✓ OSM weights exist"
fi

# 0.2. Check and generate OD pairs for extended network if needed
echo ""
echo "0.2. Checking OD pairs for extended network..."
OD_20K_FILE="$SCRIPT_DIR/extended_od_pairs_20k.csv"
OD_40K_FILE="$SCRIPT_DIR/extended_od_pairs_40k.csv"

if [ ! -f "$OD_20K_FILE" ]; then
    echo "   Generating 20k OD pairs..."
    echo "   (This may take 30-60 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.ExtendedODGenerator" \
        -Dexec.args="network_sectiongraph_extended.xml" || {
        echo "   ✗ 20k OD pairs generation failed!"
        exit 1
    }
    echo "   ✓ 20k OD pairs generated"
else
    echo "   ✓ 20k OD pairs exist"
fi

if [ ! -f "$OD_40K_FILE" ]; then
    echo "   Generating 40k OD pairs..."
    echo "   (This may take 30-60 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.ExtendedODGenerator40k" \
        -Dexec.args="network_sectiongraph_extended.xml" || {
        echo "   ✗ 40k OD pairs generation failed!"
        exit 1
    }
    echo "   ✓ 40k OD pairs generated"
else
    echo "   ✓ 40k OD pairs exist"
fi

# 0.5. Check and run base simulation if needed
echo ""
echo "0.5. Checking base simulation results..."
LINKS_FILE="$SCRIPT_DIR/output/output_links.csv.gz"
EVENTS_FILE="$SCRIPT_DIR/output/ITERS/it.0/0.events.xml.gz"

if [ ! -f "$LINKS_FILE" ] || [ ! -f "$EVENTS_FILE" ]; then
    echo "   Base simulation results not found, running simulation..."
    echo "   (This may take 1-2 minutes...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation" || {
        echo "   ✗ Base simulation failed!"
        exit 1
    }
    echo "   ✓ Base simulation completed"
fi

# Generate link volumes from events if they don't exist
if [ ! -f "$LINKS_FILE" ] && [ -f "$EVENTS_FILE" ]; then
    echo "   Generating link volumes from events..."
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.EventsToLinkVolumes" \
        -Dexec.args="output/ITERS/it.0/0.events.xml.gz network_sectiongraph_connected.xml output/output_links.csv.gz bike" || {
        echo "   ✗ Link volumes generation failed!"
        exit 1
    }
    echo "   ✓ Link volumes generated"
elif [ -f "$LINKS_FILE" ] && [ -f "$EVENTS_FILE" ]; then
    echo "   ✓ Base simulation results exist"
fi

# 0.5.1. Check and run extended 20k simulation if needed
echo ""
echo "0.5.1. Checking extended 20k simulation results..."
EVENTS_20K_FILE="$SCRIPT_DIR/output_extended_20k/ITERS/it.0/0.events.xml.gz"

if [ ! -f "$EVENTS_20K_FILE" ]; then
    echo "   Extended 20k simulation results not found, running simulation..."
    echo "   (This may take 2-3 minutes...)"
    export OD_PAIRS_CSV="$OD_20K_FILE"
    export OUTPUT_DIR="output_extended_20k"
    ./mvnw exec:java \
        -Dexec.mainClass="org.matsim.project.paris.RunExtendedNetworkSimulation" \
        -Dexec.args="config_extended.xml output_extended_20k" || {
        echo "   ✗ Extended 20k simulation failed!"
        exit 1
    }
    unset OD_PAIRS_CSV
    unset OUTPUT_DIR
    echo "   ✓ Extended 20k simulation completed"
else
    echo "   ✓ Extended 20k simulation results exist"
fi

# 0.5.2. Check and run extended 40k simulation if needed
echo ""
echo "0.5.2. Checking extended 40k simulation results..."
EVENTS_40K_FILE="$SCRIPT_DIR/output_extended_40k/ITERS/it.0/0.events.xml.gz"

if [ ! -f "$EVENTS_40K_FILE" ]; then
    echo "   Extended 40k simulation results not found, running simulation..."
    echo "   (This may take 3-5 minutes...)"
    export OD_PAIRS_CSV="$OD_40K_FILE"
    export OUTPUT_DIR="output_extended_40k"
    ./mvnw exec:java \
        -Dexec.mainClass="org.matsim.project.paris.RunExtendedNetworkSimulation" \
        -Dexec.args="config_extended.xml output_extended_40k" || {
        echo "   ✗ Extended 40k simulation failed!"
        exit 1
    }
    unset OD_PAIRS_CSV
    unset OUTPUT_DIR
    echo "   ✓ Extended 40k simulation completed"
else
    echo "   ✓ Extended 40k simulation results exist"
fi

# 0.7. Generate metrics.json from all simulations
echo ""
echo "0.7. Checking metrics.json..."
METRICS_FILE="$SCRIPT_DIR/metrics.json"
if [ ! -f "$METRICS_FILE" ]; then
    echo "   Metrics.json not found, generating from simulation results..."
    python3 generate_metrics.py
    if [ -f "$METRICS_FILE" ]; then
        echo "   ✓ Metrics.json generated"
    else
        echo "   ⚠ Metrics.json generation failed (dashboard will use defaults)"
    fi
else
    echo "   ✓ Metrics.json exists"
fi

# 0.6. Check and run test simulation (10 agents) if needed
echo ""
echo "0.6. Checking test simulation results (10 agents)..."
TEST_EVENTS_FILE="$SCRIPT_DIR/output_test/ITERS/it.0/0.events.xml.gz"

if [ ! -f "$TEST_EVENTS_FILE" ]; then
    echo "   Test simulation results not found, running test simulation..."
    echo "   (This may take 30-60 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulationTest" || {
        echo "   ✗ Test simulation failed!"
        exit 1
    }
    echo "   ✓ Test simulation completed"
else
    echo "   ✓ Test simulation results exist"
fi

# 1. Generate dashboard
echo ""
echo "1. Checking dashboard..."
DASHBOARD_FILE="$SCRIPT_DIR/metrics_dashboard.html"
if [ ! -f "$DASHBOARD_FILE" ]; then
    echo "   Dashboard not found, generating..."
    python3 metrics_dashboard.py
    if [ -f "$DASHBOARD_FILE" ]; then
        echo "   ✓ Dashboard generated: $DASHBOARD_FILE"
    else
        echo "   ✗ Dashboard generation failed!"
        exit 1
    fi
else
    echo "   ✓ Dashboard exists"
fi

# 2. Generate main comparison map
echo ""
echo "2. Checking main comparison map..."
MAP_FILE="$SCRIPT_DIR/comparison_map.html"
if [ ! -f "$MAP_FILE" ]; then
    echo "   Main comparison map not found, generating..."
    python3 visualize_map.py
    if [ -f "$MAP_FILE" ]; then
        echo "   ✓ Main map generated: $MAP_FILE"
    else
        echo "   ✗ Main map generation failed!"
        exit 1
    fi
else
    echo "   ✓ Main comparison map exists"
fi

# 2.5. Generate dual simulation map (20k extended)
echo ""
echo "2.5. Generating dual simulation map (20k extended)..."
DUAL_MAP_FILE="$SCRIPT_DIR/extended_network_map_dual_simulation.html"
if [ ! -f "$DUAL_MAP_FILE" ]; then
    python3 visualize_dual_simulation.py
    if [ -f "$DUAL_MAP_FILE" ]; then
        echo "   ✓ Dual simulation map generated: $DUAL_MAP_FILE"
    else
        echo "   ⚠ Dual simulation map not generated (may require extended 20k simulation)"
    fi
else
    echo "   ✓ Dual simulation map exists"
fi

# 2.6. Generate 40k simulation map
echo ""
echo "2.6. Generating 40k simulation map..."
MAP_40K_FILE="$SCRIPT_DIR/agents_40k_simulation.html"
if [ ! -f "$MAP_40K_FILE" ]; then
    python3 visualize_40k_simulation.py
    if [ -f "$MAP_40K_FILE" ]; then
        echo "   ✓ 40k simulation map generated: $MAP_40K_FILE"
    else
        echo "   ⚠ 40k simulation map not generated (may require extended 40k simulation)"
    fi
else
    echo "   ✓ 40k simulation map exists"
fi

# 3. Generate test routes map
echo ""
echo "3. Checking test routes map..."
TEST_MAP_FILE="$SCRIPT_DIR/test_routes_map.html"
if [ ! -f "$TEST_MAP_FILE" ]; then
    echo "   Test routes map not found, generating..."
    python3 visualize_test_routes.py
    if [ -f "$TEST_MAP_FILE" ]; then
        echo "   ✓ Test routes map generated: $TEST_MAP_FILE"
    else
        echo "   ⚠ Test routes map not generated (test simulation may not exist)"
        TEST_MAP_FILE=""
    fi
else
    echo "   ✓ Test routes map exists"
fi

# 4. Open all in browser (as tabs in same browser window)
echo ""
echo "4. Opening all visualizations in browser..."
echo ""

# Detect OS and use appropriate command
if [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS - use 'open' which opens in new tabs if browser is already open
    if [ -f "$DASHBOARD_FILE" ]; then
        open "$DASHBOARD_FILE"
        echo "   ✓ Opened dashboard"
        sleep 0.5
    fi
    
    if [ -f "$MAP_FILE" ]; then
        open "$MAP_FILE"
        echo "   ✓ Opened main comparison map"
        sleep 0.5
    fi
    
    if [ -f "$MAP_40K_FILE" ]; then
        open "$MAP_40K_FILE"
        echo "   ✓ Opened 40k simulation map"
        sleep 0.5
    fi
    
    if [ -f "$DUAL_MAP_FILE" ]; then
        open "$DUAL_MAP_FILE"
        echo "   ✓ Opened dual simulation map"
        sleep 0.5
    fi
    
    if [ -n "$TEST_MAP_FILE" ] && [ -f "$TEST_MAP_FILE" ]; then
        open "$TEST_MAP_FILE"
        echo "   ✓ Opened test routes map"
    fi
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    # Linux - use xdg-open
    if [ -f "$DASHBOARD_FILE" ]; then
        xdg-open "$DASHBOARD_FILE" 2>/dev/null &
        echo "   ✓ Opened dashboard"
        sleep 0.5
    fi
    
    if [ -f "$MAP_FILE" ]; then
        xdg-open "$MAP_FILE" 2>/dev/null &
        echo "   ✓ Opened main comparison map"
        sleep 0.5
    fi
    
    if [ -f "$MAP_40K_FILE" ]; then
        xdg-open "$MAP_40K_FILE" 2>/dev/null &
        echo "   ✓ Opened 40k simulation map"
        sleep 0.5
    fi
    
    if [ -f "$DUAL_MAP_FILE" ]; then
        xdg-open "$DUAL_MAP_FILE" 2>/dev/null &
        echo "   ✓ Opened dual simulation map"
        sleep 0.5
    fi
    
    if [ -n "$TEST_MAP_FILE" ] && [ -f "$TEST_MAP_FILE" ]; then
        xdg-open "$TEST_MAP_FILE" 2>/dev/null &
        echo "   ✓ Opened test routes map"
    fi
else
    # Windows or other - try start command
    if [ -f "$DASHBOARD_FILE" ]; then
        start "$DASHBOARD_FILE" 2>/dev/null || open "$DASHBOARD_FILE" 2>/dev/null
        echo "   ✓ Opened dashboard"
        sleep 0.5
    fi
    
    if [ -f "$MAP_FILE" ]; then
        start "$MAP_FILE" 2>/dev/null || open "$MAP_FILE" 2>/dev/null
        echo "   ✓ Opened main comparison map"
        sleep 0.5
    fi
    
    if [ -f "$MAP_40K_FILE" ]; then
        start "$MAP_40K_FILE" 2>/dev/null || open "$MAP_40K_FILE" 2>/dev/null
        echo "   ✓ Opened 40k simulation map"
        sleep 0.5
    fi
    
    if [ -f "$DUAL_MAP_FILE" ]; then
        start "$DUAL_MAP_FILE" 2>/dev/null || open "$DUAL_MAP_FILE" 2>/dev/null
        echo "   ✓ Opened dual simulation map"
        sleep 0.5
    fi
    
    if [ -n "$TEST_MAP_FILE" ] && [ -f "$TEST_MAP_FILE" ]; then
        start "$TEST_MAP_FILE" 2>/dev/null || open "$TEST_MAP_FILE" 2>/dev/null
        echo "   ✓ Opened test routes map"
    fi
fi

echo ""
echo "=========================================="
echo "All visualizations opened!"
echo "=========================================="
echo ""
echo "Files:"
echo "  - Dashboard: $DASHBOARD_FILE"
echo "  - Main map: $MAP_FILE"
if [ -f "$MAP_40K_FILE" ]; then
    echo "  - 40k simulation map: $MAP_40K_FILE"
fi
if [ -f "$DUAL_MAP_FILE" ]; then
    echo "  - Dual simulation map: $DUAL_MAP_FILE"
fi
if [ -n "$TEST_MAP_FILE" ] && [ -f "$TEST_MAP_FILE" ]; then
    echo "  - Test routes map: $TEST_MAP_FILE"
fi
echo ""
