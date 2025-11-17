# Optional Enhancements - Implementation Guide

This document describes the optional enhancements that have been integrated into the simulation analysis.

## Implemented Features

### 1. Weather Data (Open-Meteo) ✅

**Status**: Fully implemented

**Usage**:
```bash
# Fetch weather data for a specific date
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.WeatherDataFetcher" \
  -Dexec.args="2024-01-15"
```

**Integration**: Weather data can be used to:
- Understand seasonal/monthly variations in Geovelo usage
- Justify that simulation represents a "dry day" scenario
- Filter/weight Geovelo data by weather conditions

**Files**:
- `src/main/java/org/matsim/project/paris/WeatherDataFetcher.java`

### 2. Paris Neighborhood Boundaries (Quartiers) ✅

**Status**: Fully implemented

**Usage**:
```bash
# Fetch neighborhood boundaries
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.ParisDataFetcher" \
  -Dexec.args="quartiers scenarios/paris_small/external_data"
```

**Integration**: Neighborhood data can be used to:
- Aggregate simulated flows and Geovelo data by neighborhood
- Create neighborhood-level representativeness maps
- Identify which neighborhoods show better alignment

**Files**:
- `src/main/java/org/matsim/project/paris/ParisDataFetcher.java`
- `scenarios/paris_small/external_data/quartiers_paris.geojson`

### 3. Enhanced Comparison ✅

**Status**: Fully implemented

**Usage**:
```bash
# Create enhanced comparison with weather context
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.EnhancedComparison" \
  -Dexec.args="scenarios/paris_small/comparison_v2.csv scenarios/paris_small/enhanced_comparison.csv 2024-01-15"
```

**Features**:
- Adds weather context to comparison data
- Calculates difference and ratio metrics
- Prepares data for deeper analysis

**Files**:
- `src/main/java/org/matsim/project/paris/EnhancedComparison.java`
- `scenarios/paris_small/enhanced_comparison.csv`

## Not Implemented (API Issues)

### 3. Paris Bike Infrastructure (Pistes Cyclables) ❌

**Status**: API endpoint returns 404

**Reason**: The API endpoint may have changed or the dataset name is different.

**Workaround**: 
- Data can be downloaded manually from https://opendata.paris.fr
- Or use alternative data sources

### 4. Paris 30 km/h Speed Zones ❌

**Status**: API endpoint returns 404

**Reason**: The API endpoint may have changed or the dataset name is different.

**Workaround**:
- Data can be downloaded manually from https://opendata.paris.fr
- Or use alternative data sources

## Usage Examples

### Example 1: Weather Context Analysis

```bash
# Get weather for simulation date
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.WeatherDataFetcher" \
  -Dexec.args="2024-01-15"

# Create enhanced comparison
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.EnhancedComparison" \
  -Dexec.args="scenarios/paris_small/comparison_v2.csv scenarios/paris_small/enhanced_comparison.csv 2024-01-15"
```

### Example 2: Fetch All Available Data

```bash
# Fetch all available external data
./mvnw exec:java -Dexec.mainClass="org.matsim.project.paris.ParisDataFetcher" \
  -Dexec.args="all scenarios/paris_small/external_data"
```

## Future Enhancements

1. **GeoJSON Parsing**: Add full GeoJSON parsing for quartiers to enable spatial aggregation
2. **Infrastructure Density**: Calculate bike infrastructure density per section (if data available)
3. **Speed Zone Integration**: Update network freespeed based on 30 km/h zones (if data available)
4. **Weather Weighting**: Apply weather-based weighting to Geovelo data for fairer comparison

## Notes

- Weather API is free and requires no API key
- All APIs are rate-limited (be reasonable with requests)
- GeoJSON files can be large (hundreds of KB to MB)
- Some API endpoints may change - check opendata.paris.fr for updates

