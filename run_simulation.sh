#!/bin/bash

# Run Paris Cycling Simulation with headless mode
# This script ensures graphics are disabled to prevent macOS issues

echo "Starting Paris Cycling Simulation..."
echo "Running in headless mode (no graphics)..."
echo ""

# Set headless mode and run with Maven
export MAVEN_OPTS="-Djava.awt.headless=true -Xmx4G"

./mvnw clean compile
mvn exec:java -Dexec.mainClass="org.matsim.project.paris.RunParisCyclingSimulation" \
    -Dexec.args="" \
    -Djava.awt.headless=true

echo ""
echo "Simulation complete!"

