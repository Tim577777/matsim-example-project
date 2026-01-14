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

# 0. Check and generate network if needed
echo ""
echo "0. Checking network..."
NETWORK_FILE="$SCRIPT_DIR/network_sectiongraph_connected.xml"
if [ ! -f "$NETWORK_FILE" ]; then
    echo "   Network not found, generating..."
    echo "   (This may take 10-20 seconds...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.BuildSectionGraphNetwork" \
        -Dexec.args="SectionGraphParis.csv network_sectiongraph_connected.xml \"1er Arrondissement,2e Arrondissement,3e Arrondissement,4e Arrondissement\"" || {
        echo "   ✗ Network generation failed!"
        exit 1
    }
    echo "   ✓ Network generated"
else
    echo "   ✓ Network exists"
fi

# 0.5. Check and run simulation if needed
echo ""
echo "0.5. Checking simulation results..."
LINKS_FILE="$SCRIPT_DIR/output/output_links.csv.gz"
EVENTS_FILE="$SCRIPT_DIR/output/ITERS/it.0/0.events.xml.gz"

if [ ! -f "$LINKS_FILE" ] || [ ! -f "$EVENTS_FILE" ]; then
    echo "   Simulation results not found, running simulation..."
    echo "   (This may take 1-2 minutes...)"
    ./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation" || {
        echo "   ✗ Simulation failed!"
        exit 1
    }
    echo "   ✓ Simulation completed"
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
    echo "   ✓ Simulation results exist"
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
echo "1. Generating dashboard..."
python3 metrics_dashboard.py
DASHBOARD_FILE="$SCRIPT_DIR/metrics_dashboard.html"
if [ -f "$DASHBOARD_FILE" ]; then
    echo "   ✓ Dashboard generated: $DASHBOARD_FILE"
else
    echo "   ✗ Dashboard generation failed!"
    exit 1
fi

# 2. Generate main comparison map
echo ""
echo "2. Generating main comparison map..."
python3 visualize_map.py
MAP_FILE="$SCRIPT_DIR/comparison_map.html"
if [ -f "$MAP_FILE" ]; then
    echo "   ✓ Main map generated: $MAP_FILE"
else
    echo "   ✗ Main map generation failed!"
    exit 1
fi

# 3. Generate test routes map
echo ""
echo "3. Generating test routes map..."
python3 visualize_test_routes.py
TEST_MAP_FILE="$SCRIPT_DIR/test_routes_map.html"
if [ -f "$TEST_MAP_FILE" ]; then
    echo "   ✓ Test routes map generated: $TEST_MAP_FILE"
else
    echo "   ⚠ Test routes map not generated (test simulation may not exist)"
    TEST_MAP_FILE=""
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
if [ -n "$TEST_MAP_FILE" ] && [ -f "$TEST_MAP_FILE" ]; then
    echo "  - Test routes map: $TEST_MAP_FILE"
fi
echo ""

