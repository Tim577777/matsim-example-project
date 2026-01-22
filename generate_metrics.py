#!/usr/bin/env python3
"""
Generate metrics.json file with trip counts and other simulation metadata.
This file is used by metrics_dashboard.py to avoid hardcoded values.
"""
import json
import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Define all simulation outputs to check
SIMULATIONS = {
    "base": {
        "events_file": ROOT / "output" / "ITERS" / "it.0" / "0.events.xml.gz",
        "trips_per_day": None,  # Will be calculated
        "trips_per_month": None,  # Will be calculated
    },
    "extended_20k": {
        "events_file": ROOT / "output_extended_20k" / "ITERS" / "it.0" / "0.events.xml.gz",
        "trips_per_day": None,
        "trips_per_month": None,
    },
    "extended_40k": {
        "events_file": ROOT / "output_extended_40k" / "ITERS" / "it.0" / "0.events.xml.gz",
        "trips_per_day": None,
        "trips_per_month": None,
    },
}

# For link volume conversion (used in dashboard)
# This is the average links per trip for the base simulation
AVG_LINKS_PER_TRIP_FALLBACK = 43.55


def count_trips_from_events(events_file):
    """Count actual trips from MATSim events file (daily)."""
    if not events_file.exists():
        return 0
    trips = 0
    try:
        with gzip.open(events_file, 'rb') as f:
            parser = ET.XMLParser()
            for event, elem in ET.iterparse(f, events=('end',), parser=parser):
                if elem.tag == 'event' and elem.get('type') == 'departure':
                    if elem.get('legMode') == 'bike':
                        trips += 1
                elem.clear()
    except ET.ParseError as e:
        # File may be incomplete/corrupted, return what we counted
        print(f"  Warning: XML parse error in {events_file.name} (file may be incomplete): {e}")
        print(f"  Counted {trips} trips before error - using this value")
        return trips
    except Exception as e:
        print(f"  Warning: Could not count trips from {events_file}: {e}")
        return 0
    return trips


def main():
    print("Generating metrics.json from simulation results...")
    print("=" * 60)
    
    metrics = {
        "simulations": {},
        "avg_links_per_trip_fallback": AVG_LINKS_PER_TRIP_FALLBACK,
    }
    
    # Count trips for each simulation
    for sim_name, sim_config in SIMULATIONS.items():
        print(f"\nProcessing {sim_name}...")
        events_file = sim_config["events_file"]
        
        if events_file.exists():
            trips_daily = count_trips_from_events(events_file)
            trips_monthly = trips_daily * 30
            
            metrics["simulations"][sim_name] = {
                "trips_per_day": trips_daily,
                "trips_per_month": trips_monthly,
                "events_file": str(events_file.relative_to(ROOT)),
            }
            
            print(f"  ✓ Found {trips_daily:,} trips/day ({trips_monthly:,} trips/month)")
        else:
            print(f"  ⚠ Events file not found: {events_file}")
            metrics["simulations"][sim_name] = {
                "trips_per_day": 0,
                "trips_per_month": 0,
                "events_file": str(events_file.relative_to(ROOT)),
            }
    
    # Write metrics.json
    metrics_file = ROOT / "metrics.json"
    with open(metrics_file, 'w') as f:
        json.dump(metrics, f, indent=2)
    
    print(f"\n✓ Metrics written to {metrics_file}")
    print(f"  Total simulations: {len(metrics['simulations'])}")
    
    return metrics


if __name__ == "__main__":
    main()
