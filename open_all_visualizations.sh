#!/bin/bash
# Open all visualizations: dashboard, main map, and test routes map
# Opens all three in browser tabs

set -e

echo "=========================================="
echo "Opening all visualizations"
echo "=========================================="

# Get the project root directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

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

