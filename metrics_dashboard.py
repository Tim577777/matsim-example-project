#!/usr/bin/env python3
"""
Metrics dashboard comparing:
 - MATSim Agents Simulation (output/output_links.csv.gz)
 - Reference (Geovelo aggregate) (SectionStats + network_section_mapping)
"""
import json
import numpy as np
import pandas as pd
import gzip
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent
OUT_HTML = ROOT / "metrics_dashboard.html"
METRICS_JSON = ROOT / "metrics.json"

MATSIM_LINKS = ROOT / "output" / "output_links.csv.gz"
MATSIM_EVENTS = ROOT / "output" / "ITERS" / "it.0" / "0.events.xml.gz"
MATSIM_LINKS_20K = ROOT / "output_extended_20k" / "output_links.csv.gz"
MATSIM_EVENTS_20K = ROOT / "output_extended_20k" / "ITERS" / "it.0" / "0.events.xml.gz"
MATSIM_EVENTS_40K = ROOT / "output_extended_40k" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_STATS = ROOT / "SectionStatsParis2024Monthly.csv"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
NETWORK_XML = ROOT / "network_sectiongraph_connected.xml"
SECTION_MAPPING = ROOT / "network_sectiongraph_connected_section_mapping.csv"
SECTION_MAPPING_EXTENDED = ROOT / "network_sectiongraph_extended_section_mapping.csv"

# Focus only on arrondissements 1-4 to align with simulation demand
TARGET_ARR = {"1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"}

# Extended network arrondissements (1-12)
TARGET_ARR_1_12 = {
    "1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement",
    "5e Arrondissement", "6e Arrondissement", "7e Arrondissement", "8e Arrondissement",
    "9e Arrondissement", "10e Arrondissement", "11e Arrondissement", "12e Arrondissement"
}

# Pre-calculated largest component sections (arrondissements 1-4) - hardcoded for performance
# This is calculated once and doesn't change, so we can hardcode it to speed up dashboard generation
LARGEST_COMPONENT_SECTIONS_1_4_FILE = ROOT / "largest_component_sections_1_4.json"


def load_metrics():
    """Load metrics from metrics.json file. Returns dict with default values if file doesn't exist.
    IMPORTANT: If metrics.json doesn't exist or is invalid, this will use fallback values.
    Make sure to run generate_metrics.py first to generate accurate trip counts from events files."""
    if not METRICS_JSON.exists():
        print(f"ERROR: {METRICS_JSON} not found. Please run generate_metrics.py first to generate accurate trip counts.")
        print(f"Using fallback values (these may be incorrect!).")
        return {
            "simulations": {
                "base": {"trips_per_day": 40000, "trips_per_month": 1200000},
                "extended_20k": {"trips_per_day": 20000, "trips_per_month": 600000},
                "extended_40k": {"trips_per_day": 40000, "trips_per_month": 1200000},
            },
            "avg_links_per_trip_fallback": 43.55,
        }
    
    try:
        with open(METRICS_JSON, 'r') as f:
            metrics = json.load(f)
            # Validate that metrics contain actual data (not just zeros)
            for sim_name, sim_data in metrics.get("simulations", {}).items():
                trips_per_day = sim_data.get("trips_per_day", 0)
                trips_per_month = sim_data.get("trips_per_month", 0)
                if trips_per_day == 0 or trips_per_month == 0:
                    print(f"WARNING: {sim_name} has zero trips in metrics.json. This may indicate missing or incomplete events files.")
            return metrics
    except Exception as e:
        print(f"ERROR: Could not load {METRICS_JSON}: {e}. Using fallback values (these may be incorrect!).")
        return {
            "simulations": {
                "base": {"trips_per_day": 40000, "trips_per_month": 1200000},
                "extended_20k": {"trips_per_day": 20000, "trips_per_month": 600000},
                "extended_40k": {"trips_per_day": 40000, "trips_per_month": 1200000},
            },
            "avg_links_per_trip_fallback": 43.55,
        }


def load_links(path, convert_to_trip_volumes=False):
    # Try comma first, then semicolon (for backward compatibility)
    # Check which separator works by looking for volume column
    df = None
    for sep in [",", ";"]:
        try:
            test_df = pd.read_csv(path, sep=sep, nrows=1)
            # Check if we have a reasonable number of columns (more than 1)
            # and if volume column exists
            vol_col = next((c for c in ["vol_bike", "vol", "volume", "count"] if c in test_df.columns), None)
            if vol_col is not None and len(test_df.columns) > 1:
                df = pd.read_csv(path, sep=sep)
                break
        except:
            continue
    
    if df is None:
        raise RuntimeError(f"Could not read {path} with comma or semicolon separator")
    
    vol_col = next((c for c in ["vol_bike", "vol", "volume", "count"] if c in df.columns), None)
    if vol_col is None:
        raise RuntimeError(f"No volume column in {path}")
    df = df.rename(columns={vol_col: "volume"})
    # Ensure volume is numeric
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
    
    # Convert link volumes to trip volumes if requested
    if convert_to_trip_volumes:
        # Calculate average links per trip
        total_link_volumes = df["volume"].sum()
        metrics = load_metrics()
        trips_per_day = metrics["simulations"].get("base", {}).get("trips_per_day", 40000)
        avg_links_per_trip_fallback = metrics.get("avg_links_per_trip_fallback", 43.55)
        avg_links_per_trip = total_link_volumes / trips_per_day if trips_per_day > 0 else avg_links_per_trip_fallback
        # Convert to trip volumes and monthly
        df["volume"] = (df["volume"] / avg_links_per_trip) * 30.0
    
    return df[["link", "volume"]]


def load_geovelo_links(filtered_mapping):
    # SectionStats aggregate per section, filtered to target arrs
    # Geovelo data is per section_id, not per link, so we show it per section
    # We use mapping only to filter to target arrondissements, not to convert to links
    
    # First, get ALL sections in target arrondissements from SectionGraph
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = "arrondissement" if "arrondissement" in section_graph.columns else "city_name"
    target_arr = {"1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"}
    all_sections = section_graph[section_graph[arr_col].isin(target_arr)]["id"].astype(str).unique()
    
    # Load stats data
    stats = pd.read_csv(SECTION_STATS)
    if "section_id" not in stats.columns:
        raise RuntimeError("SectionStats missing section_id column")
    freq_cols = [c for c in ["onward_frequency", "backward_frequency"] if c in stats.columns]
    if not freq_cols:
        raise RuntimeError("SectionStats missing frequency columns")
    stats["freq_sum"] = stats[freq_cols].sum(axis=1)
    stats["section_id"] = stats["section_id"].astype(str)
    
    # Filter stats to target arrondissements
    stats_filtered = stats[stats["section_id"].isin(all_sections)]
    
    # Calculate monthly average per section
    section_sum = stats_filtered.groupby("section_id")["freq_sum"].mean().reset_index()
    
    # Keep as monthly average (do NOT divide by 30)
    # Both MATSim and Geovelo will be shown as monthly for consistency
    # MATSim: daily trips * 30 = monthly
    # Geovelo: monthly average (already monthly)
    
    # Create dataframe with ALL sections, setting volume=0 for sections without data
    all_sections_df = pd.DataFrame({"section_id": all_sections})
    all_sections_df = all_sections_df.merge(section_sum, on="section_id", how="left")
    all_sections_df["freq_sum"] = all_sections_df["freq_sum"].fillna(0.0)
    
    # Return as sections (not links) - use section_id as "link" for display purposes
    # This keeps Geovelo data independent of MATSim network structure
    df = all_sections_df.rename(columns={"section_id": "link", "freq_sum": "volume"})
    # Ensure volume is numeric
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
    return df[["link", "volume"]]


def load_filtered_mapping():
    geom = pd.read_csv(SECTION_GRAPH)
    arr_col = "arrondissement" if "arrondissement" in geom.columns else "city_name"
    keep_sections = set(geom[geom[arr_col].isin(TARGET_ARR)]["id"].astype(str))

    # Use SectionGraph mapping for Geovelo data (OSM mapping is for OSM-network simulations)
    # Use network_sectiongraph_connected_section_mapping.csv for MATSim network (matches network_sectiongraph_connected.xml)
    mapping_path = ROOT / "network_sectiongraph_connected_section_mapping.csv"
    if not mapping_path.exists():
        raise FileNotFoundError(
            f"Mapping file not found: {mapping_path}\n"
            f"Please run './open_all_visualizations.sh' to generate networks and mappings."
        )
    mapping = pd.read_csv(mapping_path)
    mapping = mapping.rename(columns={"link_id": "link", "section_id": "section_id"})
    mapping = mapping[mapping["section_id"].astype(str).isin(keep_sections)]
    mapping = mapping[["link", "section_id"]]
    return mapping


def count_trips_from_events(events_file, monthly=False):
    """Count actual trips from MATSim events file."""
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
    except ET.ParseError:
        # File may be incomplete/corrupted, return what we counted
        pass
    except Exception:
        return 0
    # Convert to monthly if requested
    if monthly:
        trips = trips * 30
    return trips

def calculate_section_volumes_from_events(events_file, section_mapping_file):
    """
    Calculate section volumes by counting unique agents per section from events file.
    Same logic as visualize_dual_simulation.py
    
    Args:
        events_file: Path to MATSim events XML file
        section_mapping_file: Path to section mapping CSV (link_id -> section_id)
    
    Returns:
        Dictionary mapping section_id to volume (number of unique agents, daily)
    """
    if not events_file.exists():
        return {}
    
    # Load section mapping: link_id -> section_id
    mapping = pd.read_csv(section_mapping_file)
    if 'link_id' in mapping.columns:
        mapping = mapping.rename(columns={'link_id': 'link'})
    mapping['section_id'] = mapping['section_id'].astype(str)
    mapping['link'] = mapping['link'].astype(str)
    link_to_section = dict(zip(mapping['link'], mapping['section_id']))
    
    # Track unique agents per section
    section_agents = defaultdict(set)  # section_id -> set of agent_ids
    
    # Read events file
    event_count = 0
    link_enter_count = 0
    last_progress_print = 0
    progress_interval = 50000  # Print progress every 50k events
    
    try:
        print(f"  Reading events from {events_file.name}...")
        with gzip.open(events_file, 'rb') as f:
            parser = ET.XMLParser()
            for event, elem in ET.iterparse(f, events=('end',), parser=parser):
                event_count += 1
                
                # Print progress every progress_interval events
                if event_count - last_progress_print >= progress_interval:
                    print(f"    Processed {event_count:,} events, {link_enter_count:,} link entries...")
                    last_progress_print = event_count
                
                if elem.tag == 'event' and elem.get('type') == 'entered link':
                    link_enter_count += 1
                    vehicle_id = elem.get('vehicle')
                    link_id = elem.get('link')
                    
                    # Extract person_id from vehicle_id (e.g., "agent_9999_bike" -> "agent_9999")
                    person_id = None
                    if vehicle_id:
                        person_id = vehicle_id.replace('_bike', '')
                    
                    if person_id and link_id:
                        # Map link to section
                        if link_id in link_to_section:
                            section_id = link_to_section[link_id]
                            section_agents[section_id].add(person_id)
                
                elem.clear()
        
        print(f"  ✓ Processed {event_count:,} events, {link_enter_count:,} link entries total")
    except ET.ParseError as e:
        print(f"  Warning: XML parse error in events file (file may be incomplete): {e}")
        print(f"  Processed {event_count:,} events, {link_enter_count:,} link entries before error")
        # Return what we have so far
    except Exception as e:
        print(f"  Warning: Error reading events file: {e}")
        return {}
    
    # Calculate volumes: number of unique agents per section
    section_volumes = {
        section_id: len(agents) 
        for section_id, agents in section_agents.items()
    }
    
    return section_volumes

def compute_stats(df, actual_trips=None):
    if df.empty:
        return {
            "total_trips": 0,
            "links": 0,
            "links_with_traffic": 0,
            "coverage": 0,
            "mean_per_link": 0,
            "p90": 0,
            "p99": 0,
            "gini": 0,
        }
    # Use actual trips count if provided (monthly for MATSim), otherwise sum volumes (for Geovelo)
    total_trips = actual_trips if actual_trips is not None else df["volume"].sum()
    n_links = len(df)
    nonzero = int((df["volume"] > 0).sum())
    
    # Calculate total volume sum for normalization (makes values comparable across datasets)
    # For both MATSim and Geovelo, normalize by volume sum, not by agent count
    total_volume_sum = df["volume"].sum()
    
    # Mean per link and p90/p99: 
    # For both MATSim and Geovelo: volumes are monthly, use them as-is
    # This makes the values directly comparable across datasets
    volumes_for_stats = df[df["volume"] > 0]["volume"].values if nonzero > 0 else np.array([])
    volumes_for_percentiles = df["volume"].values
    mean_v = float(np.mean(volumes_for_stats)) if len(volumes_for_stats) > 0 else 0.0
    
    p90 = float(np.quantile(volumes_for_percentiles, 0.9))
    p99 = float(np.quantile(volumes_for_percentiles, 0.99))
    
    # Normalize by total_volume_sum (monthly) to get relative values (comparable across datasets)
    # This gives the proportion of total traffic volume that goes through a section
    # Using volume sum instead of agent count makes the values directly comparable
    mean_v_normalized = mean_v / total_volume_sum if total_volume_sum > 0 else 0.0
    p90_normalized = p90 / total_volume_sum if total_volume_sum > 0 else 0.0
    p99_normalized = p99 / total_volume_sum if total_volume_sum > 0 else 0.0
    
    gini = gini_coeff(df["volume"].values)
    # Coverage: proportion of sections (links) that have traffic (volume > 0)
    # This is calculated as: sections with traffic / total sections
    coverage = nonzero / n_links if n_links else 0
    return {
        "total_trips": int(total_trips),
        "links": int(n_links),
        "links_with_traffic": nonzero,
        "coverage": coverage,
        "mean_per_link": float(mean_v_normalized),  # Normalized: proportion of total volume
        "p90": float(p90_normalized),  # Normalized: proportion of total volume
        "p99": float(p99_normalized),  # Normalized: proportion of total volume
        "gini": float(gini),
    }


def gini_coeff(x):
    x = np.array(x, dtype=float)
    if np.amin(x) < 0:
        x -= np.amin(x)
    if np.amin(x) == 0:
        x = x + 1e-9
    x = np.sort(x)
    n = x.size
    index = np.arange(1, n + 1)
    return float((np.sum((2 * index - n - 1) * x)) / (n * np.sum(x)))


def parse_osm_nodes(nodes_str):
    """Parse OSM node IDs from string. Uses same logic as visualize_map.py."""
    if pd.isna(nodes_str) or nodes_str == '':
        return []
    
    # Remove { and } (same as visualize_map.py)
    cleaned = str(nodes_str).replace("{", "").replace("}", "").strip()
    if not cleaned:
        return []
    
    # Split by comma
    node_ids = [nid.strip() for nid in cleaned.split(",") if nid.strip()]
    return node_ids


def analyze_section_components(section_graph):
    """Analyze which sections are connected via shared OSM nodes.
    Uses same logic as visualize_map.py to ensure consistency."""
    # Build mapping: OSM node ID -> list of section IDs that use it
    osm_node_to_sections = {}
    section_to_osm_nodes = {}
    
    for _, row in section_graph.iterrows():
        section_id = str(row['id'])
        nodes_str = row.get('nodes', '')
        osm_nodes = parse_osm_nodes(nodes_str)
        
        section_to_osm_nodes[section_id] = set(osm_nodes)
        
        for osm_node in osm_nodes:
            if osm_node not in osm_node_to_sections:
                osm_node_to_sections[osm_node] = []
            osm_node_to_sections[osm_node].append(section_id)
    
    # Find connected components using BFS (same logic as visualize_map.py)
    visited = set()
    components = {}
    component_counter = 0
    
    def find_component(section_id, current_component_id):
        """BFS to find all sections connected to this one."""
        queue = [section_id]
        component = set()
        
        while queue:
            sid = queue.pop(0)
            if sid in visited:
                continue
            visited.add(sid)
            component.add(sid)
            
            # Find all sections that share OSM nodes with this section
            osm_nodes = section_to_osm_nodes.get(sid, set())
            for osm_node in osm_nodes:
                connected_sections = osm_node_to_sections.get(osm_node, [])
                for connected_section in connected_sections:
                    if connected_section not in visited:
                        queue.append(connected_section)
        
        return component
    
    # Find all components (same logic as visualize_map.py)
    for section_id in section_to_osm_nodes.keys():
        if section_id not in visited:
            component = find_component(section_id, component_counter)
            if component:
                components[f"component_{component_counter}"] = list(component)
                component_counter += 1
    
    # Sort components by size
    sorted_components = sorted(
        components.items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    )
    
    largest_component_size = len(sorted_components[0][1]) if sorted_components else 0
    second_largest_size = len(sorted_components[1][1]) if len(sorted_components) > 1 else 0
    third_largest_size = len(sorted_components[2][1]) if len(sorted_components) > 2 else 0
    isolated_count = sum(1 for comp in components.values() if len(comp) == 1)
    connected_components_count = sum(1 for comp in components.values() if len(comp) > 1)
    
    return {
        'total_sections': len(section_graph),
        'total_components': len(components),
        'largest_component_size': largest_component_size,
        'second_largest_size': second_largest_size,
        'third_largest_size': third_largest_size,
        'isolated_count': isolated_count,
        'connected_components_count': connected_components_count,
        'components': components  # Include full component data for filtering
    }



def align_and_compare(df_a, df_b):
    # Ensure both dataframes have link as string for comparison
    df_a = df_a.copy()
    df_b = df_b.copy()
    df_a["link"] = df_a["link"].astype(str)
    df_b["link"] = df_b["link"].astype(str)
    
    # Ensure volume columns are numeric (safety check)
    df_a["volume"] = pd.to_numeric(df_a["volume"], errors="coerce").fillna(0.0)
    df_b["volume"] = pd.to_numeric(df_b["volume"], errors="coerce").fillna(0.0)
    
    # Calculate top-5% from each dataset separately BEFORE merging
    # IMPORTANT: Only consider sections with traffic (volume > 0) for top-5% calculation
    # This ensures fair comparison when datasets have different numbers of zero-volume sections
    df_a_with_traffic = df_a[df_a["volume"] > 0]
    df_b_with_traffic = df_b[df_b["volume"] > 0]
    
    k_a = max(1, int(0.05 * len(df_a_with_traffic))) if len(df_a_with_traffic) > 0 else 0
    k_b = max(1, int(0.05 * len(df_b_with_traffic))) if len(df_b_with_traffic) > 0 else 0
    
    if k_a > 0:
        top_a = set(df_a_with_traffic.nlargest(k_a, "volume")["link"])
    else:
        top_a = set()
    
    if k_b > 0:
        top_b = set(df_b_with_traffic.nlargest(k_b, "volume")["link"])
    else:
        top_b = set()
    
    # Now merge for correlation calculations
    merged = df_a.merge(df_b, on="link", how="outer", suffixes=("_a", "_b")).fillna(0)
    a = merged["volume_a"].values
    b = merged["volume_b"].values
    if (a == 0).all() or (b == 0).all():
        corr_p = 0.0
    else:
        corr_p = float(pd.Series(a).corr(pd.Series(b), method="pearson"))
    
    # Top-5% overlap metrics
    # 1. Jaccard similarity (overlap / union)
    jacc = len(top_a & top_b) / len(top_a | top_b) if top_a | top_b else 0.0
    
    # 2. Precision: Of MATSim's top-5%, how many are in Geovelo's top-5%?
    precision = len(top_a & top_b) / len(top_a) if len(top_a) > 0 else 0.0
    
    # 3. Recall: Of Geovelo's top-5%, how many are in MATSim's top-5%?
    recall = len(top_a & top_b) / len(top_b) if len(top_b) > 0 else 0.0
    
    # 4. Overlap in common sections only: Calculate overlap only for sections present in both datasets
    common_sections = set(df_a["link"]) & set(df_b["link"])
    if len(common_sections) > 0:
        # Top-5% of common sections in each dataset (only sections with traffic)
        df_a_common = df_a[df_a["link"].isin(common_sections)]
        df_b_common = df_b[df_b["link"].isin(common_sections)]
        df_a_common_with_traffic = df_a_common[df_a_common["volume"] > 0]
        df_b_common_with_traffic = df_b_common[df_b_common["volume"] > 0]
        
        k_a_common = max(1, int(0.05 * len(df_a_common_with_traffic))) if len(df_a_common_with_traffic) > 0 else 0
        k_b_common = max(1, int(0.05 * len(df_b_common_with_traffic))) if len(df_b_common_with_traffic) > 0 else 0
        
        if k_a_common > 0:
            top_a_common = set(df_a_common_with_traffic.nlargest(k_a_common, "volume")["link"])
        else:
            top_a_common = set()
        
        if k_b_common > 0:
            top_b_common = set(df_b_common_with_traffic.nlargest(k_b_common, "volume")["link"])
        else:
            top_b_common = set()
        overlap_common = len(top_a_common & top_b_common)
        jacc_common = overlap_common / len(top_a_common | top_b_common) if top_a_common | top_b_common else 0.0
        precision_common = overlap_common / len(top_a_common) if len(top_a_common) > 0 else 0.0
    else:
        jacc_common = 0.0
        precision_common = 0.0
    
    return {
        "pearson": corr_p, 
        "top5_overlap": jacc,
        "top5_precision": precision,  # Of MATSim top-5%, how many in Geovelo top-5%?
        "top5_recall": recall,  # Of Geovelo top-5%, how many in MATSim top-5%?
        "top5_overlap_common": jacc_common,  # Overlap in common sections only
        "top5_precision_common": precision_common  # Precision in common sections only
    }


def main():
    print("="*60)
    print("Generating metrics dashboard...")
    print("="*60)
    print("\nStep 1/8: Loading base network mapping...")
    filtered_mapping = load_filtered_mapping()
    if filtered_mapping.empty:
        print("Warning: filtered mapping is empty; skipping filtering and geovelo comparison.")
        filtered_mapping = None
    else:
        print(f"  ✓ Loaded {len(filtered_mapping)} link-section mappings")

    print("\nStep 2/8: Loading base MATSim simulation data...")
    # Load MATSim simulation results
    # Convert to trip volumes (monthly) to match Geovelo format
    try:
        matsim_df = load_links(MATSIM_LINKS, convert_to_trip_volumes=True)
        if filtered_mapping is not None:
            matsim_df = matsim_df[matsim_df["link"].isin(filtered_mapping["link"])]
        print(f"  ✓ Loaded {len(matsim_df)} MATSim links")
    except Exception as e:
        print(f"Warning: Could not load MATSim links: {e}")
        matsim_df = pd.DataFrame(columns=["link", "volume"])

    print("\nStep 3/8: Loading Geovelo reference data...")
    # Load Reference (Geovelo aggregate) - per section, not per link
    ref_df = load_geovelo_links(filtered_mapping) if filtered_mapping is not None else None
    if ref_df is not None and not ref_df.empty:
        print(f"  ✓ Loaded {len(ref_df)} Geovelo sections")

    # MUUTOS: Aggregoi MATSim data per section ENNEN statistiikkaa
    # Tämä vastaa Geovelon tapaa (sectionit, ei linkit) ja tekee vertailun johdonmukaiseksi
    matsim_df_for_stats = matsim_df.copy()
    if filtered_mapping is not None and not filtered_mapping.empty:
        # Aggregate MATSim link volumes per section_id
        # Tämä yhdistää forward- ja reverse-linkit samaan sectioniin
        matsim_with_sections = matsim_df.merge(filtered_mapping, on="link", how="inner")
        matsim_per_section = matsim_with_sections.groupby("section_id")["volume"].sum().reset_index()
        # Convert section_id to string to match Geovelo format
        matsim_per_section["section_id"] = matsim_per_section["section_id"].astype(str)
        matsim_per_section = matsim_per_section.rename(columns={"section_id": "link"})
        matsim_df_for_stats = matsim_per_section
    # Jos ei mappingia, käytä linkkejä suoraan (ei pitäisi tapahtua)
    
    # For comparison, use the same section-aggregated data
    matsim_df_for_comparison = matsim_df_for_stats.copy()

    print("\nStep 4/8: Counting trips from base simulation events...")
    # Count actual trips from events file for MATSim
    # Convert to monthly to match Geovelo (which shows monthly averages)
    matsim_trips_daily = count_trips_from_events(MATSIM_EVENTS, monthly=False)
    matsim_trips_monthly = matsim_trips_daily * 30
    print(f"  ✓ Found {matsim_trips_monthly:,} monthly trips")
    
    print("\nStep 5/8: Loading largest component sections...")
    # Load largest component sections (arrondissements 1-4) - use pre-calculated file for performance
    largest_component_sections = set()
    if LARGEST_COMPONENT_SECTIONS_1_4_FILE.exists():
        try:
            with open(LARGEST_COMPONENT_SECTIONS_1_4_FILE, 'r') as f:
                largest_component_sections = set(json.load(f))
            print(f"  Loaded largest component sections from cache: {len(largest_component_sections)} sections")
        except Exception as e:
            print(f"  Warning: Could not load cached largest component sections: {e}")
            # Fallback to calculation
            section_graph = pd.read_csv(SECTION_GRAPH)
            arr_col = "arrondissement" if "arrondissement" in section_graph.columns else "city_name"
            section_graph_filtered = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
            section_stats = analyze_section_components(section_graph_filtered)
            components_dict = section_stats.get('components', {})
            sorted_components = sorted(components_dict.items(), key=lambda x: len(x[1]), reverse=True)
            largest_component_sections = set(str(sid) for sid in sorted_components[0][1]) if sorted_components else set()
            print(f"  Calculated largest component sections: {len(largest_component_sections)} sections")
    else:
        # Calculate if cache doesn't exist
        section_graph = pd.read_csv(SECTION_GRAPH)
        arr_col = "arrondissement" if "arrondissement" in section_graph.columns else "city_name"
        section_graph_filtered = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
        section_stats = analyze_section_components(section_graph_filtered)
        components_dict = section_stats.get('components', {})
        sorted_components = sorted(components_dict.items(), key=lambda x: len(x[1]), reverse=True)
        largest_component_sections = set(str(sid) for sid in sorted_components[0][1]) if sorted_components else set()
        # Save to cache for next time
        try:
            with open(LARGEST_COMPONENT_SECTIONS_1_4_FILE, 'w') as f:
                json.dump(sorted(list(largest_component_sections)), f)
            print(f"  Calculated and cached largest component sections: {len(largest_component_sections)} sections")
        except Exception as e:
            print(f"  Calculated largest component sections: {len(largest_component_sections)} sections (could not cache: {e})")
    
    print("\nStep 6/8: Processing 20k simulation (arrondissements 1-4)...")
    print("="*60)
    
    # Load extended mapping filtered to arrondissements 1-4
    extended_mapping = None
    if SECTION_MAPPING_EXTENDED.exists():
        try:
            extended_mapping = pd.read_csv(SECTION_MAPPING_EXTENDED)
            extended_mapping = extended_mapping.rename(columns={"link_id": "link", "section_id": "section_id"})
            # Filter to arrondissements 1-4
            geom = pd.read_csv(SECTION_GRAPH)
            arr_col = "arrondissement" if "arrondissement" in geom.columns else "city_name"
            keep_sections_1_4 = set(geom[geom[arr_col].isin(TARGET_ARR)]["id"].astype(str))
            extended_mapping = extended_mapping[extended_mapping["section_id"].astype(str).isin(keep_sections_1_4)]
            extended_mapping = extended_mapping[["link", "section_id"]]
            print(f"Loaded extended mapping: {len(extended_mapping)} link-section pairs (arr 1-4)")
        except Exception as e:
            print(f"Warning: Could not load extended mapping: {e}")
            extended_mapping = None
    
    # Load 20k MATSim data (arrondissements 1-4) using new events-based logic
    matsim_df_20k = None
    matsim_trips_20k_monthly = 0
    if MATSIM_EVENTS_20K.exists() and extended_mapping is not None:
        try:
            print("  Calculating section volumes from events (unique agents per section)...")
            # Calculate section volumes from events (unique agents per section, daily)
            section_volumes_20k = calculate_section_volumes_from_events(MATSIM_EVENTS_20K, SECTION_MAPPING_EXTENDED)
            
            # Convert to DataFrame
            if section_volumes_20k:
                matsim_per_section_20k = pd.DataFrame([
                    {'section_id': str(sid), 'volume': vol}
                    for sid, vol in section_volumes_20k.items()
                ])
                
                # Filter to arrondissements 1-4
                keep_sections_1_4 = set(extended_mapping["section_id"].astype(str))
                matsim_per_section_20k = matsim_per_section_20k[
                    matsim_per_section_20k["section_id"].astype(str).isin(keep_sections_1_4)
                ]
                
                # Convert daily volumes to monthly volumes (multiply by 30)
                matsim_per_section_20k["volume"] = matsim_per_section_20k["volume"] * 30.0
                matsim_per_section_20k = matsim_per_section_20k.rename(columns={"section_id": "link"})
                
                matsim_df_20k = matsim_per_section_20k
                print(f"  Loaded 20k MATSim data: {len(matsim_df_20k)} sections (arr 1-4)")
                
                # Total trips: from metrics.json (calculated from events file by generate_metrics.py)
                metrics = load_metrics()
                matsim_trips_20k_monthly = metrics["simulations"].get("extended_20k", {}).get("trips_per_month", 600000)
                if matsim_trips_20k_monthly == 600000:
                    print(f"  WARNING: Using fallback value 600000 for 20k trips. Run generate_metrics.py to calculate actual trips from events file.")
                print(f"  20k simulation trips: {matsim_trips_20k_monthly:,} monthly (from metrics.json)")
            else:
                matsim_df_20k = pd.DataFrame(columns=["link", "volume"])
        except Exception as e:
            print(f"Warning: Could not load 20k MATSim data: {e}")
            matsim_df_20k = pd.DataFrame(columns=["link", "volume"])
    
    # Calculate stats for 20k simulation
    stats_matsim_20k = compute_stats(matsim_df_20k, actual_trips=matsim_trips_20k_monthly) if matsim_df_20k is not None and not matsim_df_20k.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }

    # Compare 20k with Geovelo (same ref_df as before)
    cmp_20k_ref = align_and_compare(matsim_df_20k, ref_df) if matsim_df_20k is not None and ref_df is not None and not matsim_df_20k.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }

    # Filter 20k to largest component for fair comparison
    # Use the same largest_component_sections from the original analysis (arrondissements 1-4)
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic
    # This ensures fair comparison with Geovelo which includes all sections
    if matsim_df_20k is not None and not matsim_df_20k.empty:
        # Start with all sections in largest component
        all_largest_sections = pd.DataFrame({"link": list(largest_component_sections)})
        # Merge with MATSim data (this adds volumes for sections with traffic)
        matsim_20k_largest = all_largest_sections.merge(
            matsim_df_20k[matsim_df_20k["link"].astype(str).isin(largest_component_sections)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no traffic)
        matsim_20k_largest["volume"] = matsim_20k_largest["volume"].fillna(0.0)
    else:
        matsim_20k_largest = pd.DataFrame(columns=["link", "volume"])
    
    # Filter Geovelo to largest component (same as original comparison)
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic in Geovelo
    if ref_df is not None and not ref_df.empty:
        # Start with all sections in largest component
        all_largest_sections = pd.DataFrame({"link": list(largest_component_sections)})
        # Merge with Geovelo data (this adds volumes for sections with data)
        ref_largest_for_20k = all_largest_sections.merge(
            ref_df[ref_df["link"].astype(str).isin(largest_component_sections)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no Geovelo data)
        ref_largest_for_20k["volume"] = ref_largest_for_20k["volume"].fillna(0.0)
    else:
        ref_largest_for_20k = None
    
    # Calculate actual trips for filtered data (arrondissements 1-4, largest component only)
    # Total trips = from metrics.json (same as full simulation, since trips are counted at agent level, not section level)
    metrics = load_metrics()
    matsim_20k_largest_trips = metrics["simulations"].get("extended_20k", {}).get("trips_per_month", 600000)
    if matsim_20k_largest_trips == 600000:
        print(f"  WARNING: Using fallback value 600000 for 20k trips. Run generate_metrics.py to calculate actual trips from events file.")
    
    # Compare 20k (largest component) with Geovelo (largest component)
    cmp_20k_largest_component = align_and_compare(matsim_20k_largest, ref_largest_for_20k) if ref_largest_for_20k is not None and not matsim_20k_largest.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    stats_matsim_20k_largest = compute_stats(matsim_20k_largest, actual_trips=matsim_20k_largest_trips) if not matsim_20k_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    stats_ref_largest_for_20k = compute_stats(ref_largest_for_20k) if ref_largest_for_20k is not None and not ref_largest_for_20k.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    # NEW: Compare 20k (arrondissements 1-12) vs Geovelo (arrondissements 1-12), largest component only
    print("\nProcessing 20k simulation vs Geovelo (arrondissements 1-12, largest component)...")
    print("="*60)
    
    # Load 20k data for arrondissements 1-12 (all extended network)
    matsim_df_20k_1_12 = None
    if MATSIM_EVENTS_20K.exists() and SECTION_MAPPING_EXTENDED.exists():
        try:
            print("  Calculating section volumes from events (arrondissements 1-12)...")
            section_volumes_20k_full = calculate_section_volumes_from_events(MATSIM_EVENTS_20K, SECTION_MAPPING_EXTENDED)
            
            if section_volumes_20k_full:
                matsim_per_section_20k_full = pd.DataFrame([
                    {'section_id': str(sid), 'volume': vol}
                    for sid, vol in section_volumes_20k_full.items()
                ])
                
                # Filter to arrondissements 1-12
                geom = pd.read_csv(SECTION_GRAPH)
                arr_col = "arrondissement" if "arrondissement" in geom.columns else "city_name"
                keep_sections_1_12 = set(geom[geom[arr_col].isin(TARGET_ARR_1_12)]["id"].astype(str))
                matsim_per_section_20k_full = matsim_per_section_20k_full[
                    matsim_per_section_20k_full["section_id"].astype(str).isin(keep_sections_1_12)
                ]
                
                # Convert daily volumes to monthly volumes (multiply by 30)
                matsim_per_section_20k_full["volume"] = matsim_per_section_20k_full["volume"] * 30.0
                matsim_per_section_20k_full = matsim_per_section_20k_full.rename(columns={"section_id": "link"})
                
                matsim_df_20k_1_12 = matsim_per_section_20k_full
                print(f"  Loaded 20k MATSim data: {len(matsim_df_20k_1_12)} sections (arr 1-12)")
        except Exception as e:
            print(f"Warning: Could not load 20k MATSim data (1-12): {e}")
            matsim_df_20k_1_12 = pd.DataFrame(columns=["link", "volume"])
    
    # Load Geovelo data for arrondissements 1-12 (ALL sections, not just those with data)
    ref_df_1_12 = None
    if SECTION_STATS.exists() and SECTION_GRAPH.exists():
        try:
            print("  Loading Geovelo data (arrondissements 1-12, all sections)...")
            # First, get ALL sections in arrondissements 1-12 from SectionGraph
            geom = pd.read_csv(SECTION_GRAPH)
            arr_col = "arrondissement" if "arrondissement" in geom.columns else "city_name"
            all_sections_1_12 = geom[geom[arr_col].isin(TARGET_ARR_1_12)]["id"].astype(str).unique()
            
            # Load stats data
            stats = pd.read_csv(SECTION_STATS)
            stats['freq_sum'] = stats['onward_frequency'] + stats['backward_frequency']
            stats['section_id'] = stats['section_id'].astype(str)
            
            # Filter stats to arrondissements 1-12
            stats_filtered = stats[stats['section_id'].isin(all_sections_1_12)]
            geovelo_per_section_1_12 = stats_filtered.groupby('section_id')['freq_sum'].mean().reset_index()
            geovelo_per_section_1_12 = geovelo_per_section_1_12.rename(columns={'section_id': 'link', 'freq_sum': 'volume'})
            
            # Start with ALL sections in arrondissements 1-12
            all_sections_df = pd.DataFrame({"link": all_sections_1_12})
            # Merge with Geovelo data (this adds volumes for sections with data)
            ref_df_1_12 = all_sections_df.merge(geovelo_per_section_1_12, on="link", how="left")
            # Fill missing volumes with 0 (sections with no Geovelo data)
            ref_df_1_12["volume"] = ref_df_1_12["volume"].fillna(0.0)
            
            print(f"  Loaded Geovelo data: {len(ref_df_1_12)} sections (arr 1-12, all sections)")
            print(f"    Sections with data: {len(geovelo_per_section_1_12)}")
            print(f"    Sections without data: {len(ref_df_1_12) - len(geovelo_per_section_1_12)}")
        except Exception as e:
            print(f"Warning: Could not load Geovelo data (1-12): {e}")
            ref_df_1_12 = pd.DataFrame(columns=["link", "volume"])
    
    # Find largest component for extended network (arrondissements 1-12)
    # The extended network is already filtered to largest component, so use all sections in mapping
    largest_component_sections_1_12 = set()
    if SECTION_MAPPING_EXTENDED.exists():
        try:
            print("  Finding largest component for extended network...")
            mapping_extended = pd.read_csv(SECTION_MAPPING_EXTENDED)
            mapping_extended['section_id'] = mapping_extended['section_id'].astype(str)
            
            # Extended network mapping already contains only sections from largest component
            largest_component_sections_1_12 = set(mapping_extended["section_id"].astype(str))
            print(f"  Largest component: {len(largest_component_sections_1_12)} sections")
        except Exception as e:
            print(f"Warning: Could not find largest component: {e}")
    
    # Filter both to largest component
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic
    # This ensures fair comparison with Geovelo which includes all sections
    if matsim_df_20k_1_12 is not None and not matsim_df_20k_1_12.empty:
        # Start with all sections in largest component
        all_largest_sections_1_12 = pd.DataFrame({"link": list(largest_component_sections_1_12)})
        # Merge with MATSim data (this adds volumes for sections with traffic)
        matsim_20k_1_12_largest = all_largest_sections_1_12.merge(
            matsim_df_20k_1_12[matsim_df_20k_1_12["link"].astype(str).isin(largest_component_sections_1_12)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no traffic)
        matsim_20k_1_12_largest["volume"] = matsim_20k_1_12_largest["volume"].fillna(0.0)
    else:
        matsim_20k_1_12_largest = pd.DataFrame(columns=["link", "volume"])
    
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic in Geovelo
    # This ensures fair comparison with MATSim which includes all sections
    if ref_df_1_12 is not None and not ref_df_1_12.empty:
        # Start with all sections in largest component
        all_largest_sections_1_12 = pd.DataFrame({"link": list(largest_component_sections_1_12)})
        # Merge with Geovelo data (this adds volumes for sections with data)
        ref_1_12_largest = all_largest_sections_1_12.merge(
            ref_df_1_12[ref_df_1_12["link"].astype(str).isin(largest_component_sections_1_12)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no Geovelo data)
        ref_1_12_largest["volume"] = ref_1_12_largest["volume"].fillna(0.0)
    else:
        ref_1_12_largest = pd.DataFrame(columns=["link", "volume"])
    
    # Compare 20k (1-12, largest component) with Geovelo (1-12, largest component)
    cmp_20k_1_12_largest = align_and_compare(matsim_20k_1_12_largest, ref_1_12_largest) if not ref_1_12_largest.empty and not matsim_20k_1_12_largest.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    # Calculate actual trips for filtered data (arrondissements 1-12, largest component only)
    # Total trips = from metrics.json (same as full simulation, since trips are counted at agent level, not section level)
    metrics = load_metrics()
    matsim_20k_1_12_largest_trips = metrics["simulations"].get("extended_20k", {}).get("trips_per_month", 600000)
    if matsim_20k_1_12_largest_trips == 600000:
        print(f"  WARNING: Using fallback value 600000 for 20k trips. Run generate_metrics.py to calculate actual trips from events file.")
    
    stats_matsim_20k_1_12_largest = compute_stats(matsim_20k_1_12_largest, actual_trips=matsim_20k_1_12_largest_trips) if not matsim_20k_1_12_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    stats_ref_1_12_largest = compute_stats(ref_1_12_largest) if not ref_1_12_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    # Calculate stats for Geovelo arr 1-4 all sections
    stats_ref_1_4_all = compute_stats(ref_df) if ref_df is not None and not ref_df.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    # Calculate stats for Geovelo arr 1-12 all sections (no largest component filter)
    stats_ref_1_12_all = compute_stats(ref_df_1_12) if ref_df_1_12 is not None and not ref_df_1_12.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    # Compare 20k (1-12, all sections) with Geovelo (1-12, all sections)
    cmp_20k_1_12_all = align_and_compare(matsim_df_20k_1_12, ref_df_1_12) if ref_df_1_12 is not None and not ref_df_1_12.empty and matsim_df_20k_1_12 is not None and not matsim_df_20k_1_12.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    print("\nStep 7/8: Processing 40k simulation (arrondissements 1-4)...")
    print("="*60)
    
    # Load 40k MATSim data (arrondissements 1-4) using new events-based logic
    matsim_df_40k = None
    matsim_trips_40k_monthly = 0
    if MATSIM_EVENTS_40K.exists() and extended_mapping is not None:
        try:
            print("  Calculating section volumes from events (unique agents per section)...")
            # Calculate section volumes from events (unique agents per section, daily)
            section_volumes_40k = calculate_section_volumes_from_events(MATSIM_EVENTS_40K, SECTION_MAPPING_EXTENDED)
            
            # Convert to DataFrame
            if section_volumes_40k:
                matsim_per_section_40k = pd.DataFrame([
                    {'section_id': str(sid), 'volume': vol}
                    for sid, vol in section_volumes_40k.items()
                ])
                
                # Filter to arrondissements 1-4
                keep_sections_1_4 = set(extended_mapping["section_id"].astype(str))
                matsim_per_section_40k = matsim_per_section_40k[
                    matsim_per_section_40k["section_id"].astype(str).isin(keep_sections_1_4)
                ]
                
                # Convert daily volumes to monthly volumes (multiply by 30)
                matsim_per_section_40k["volume"] = matsim_per_section_40k["volume"] * 30.0
                matsim_per_section_40k = matsim_per_section_40k.rename(columns={"section_id": "link"})
                
                matsim_df_40k = matsim_per_section_40k
                print(f"  Loaded 40k MATSim data: {len(matsim_df_40k)} sections (arr 1-4)")
                
                # Total trips: from metrics.json (calculated from events file by generate_metrics.py)
                metrics = load_metrics()
                matsim_trips_40k_monthly = metrics["simulations"].get("extended_40k", {}).get("trips_per_month", 1200000)
                if matsim_trips_40k_monthly == 1200000:
                    print(f"  WARNING: Using fallback value 1200000 for 40k trips. Run generate_metrics.py to calculate actual trips from events file.")
                print(f"  40k simulation trips: {matsim_trips_40k_monthly:,} monthly (from metrics.json)")
            else:
                matsim_df_40k = pd.DataFrame(columns=["link", "volume"])
        except Exception as e:
            print(f"Warning: Could not load 40k MATSim data: {e}")
            matsim_df_40k = pd.DataFrame(columns=["link", "volume"])
    
    # Compare 40k with Geovelo (arrondissements 1-4, all sections)
    # Note: This compares 40k simulation data (which is only in largest component) 
    # with Geovelo data (all sections in arr 1-4)
    cmp_40k_ref = align_and_compare(matsim_df_40k, ref_df) if matsim_df_40k is not None and ref_df is not None and not matsim_df_40k.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    # Filter 40k to largest component for fair comparison
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic
    # This ensures fair comparison with Geovelo which includes all sections
    if matsim_df_40k is not None and not matsim_df_40k.empty:
        # Start with all sections in largest component
        all_largest_sections = pd.DataFrame({"link": list(largest_component_sections)})
        # Merge with MATSim data (this adds volumes for sections with traffic)
        matsim_40k_largest = all_largest_sections.merge(
            matsim_df_40k[matsim_df_40k["link"].astype(str).isin(largest_component_sections)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no traffic)
        matsim_40k_largest["volume"] = matsim_40k_largest["volume"].fillna(0.0)
    else:
        matsim_40k_largest = pd.DataFrame(columns=["link", "volume"])
    
    # Calculate actual trips for filtered data (arrondissements 1-4, largest component only)
    # Total trips = from metrics.json (same as full simulation, since trips are counted at agent level, not section level)
    metrics = load_metrics()
    matsim_40k_largest_trips = metrics["simulations"].get("extended_40k", {}).get("trips_per_month", 1200000)
    if matsim_40k_largest_trips == 1200000:
        print(f"  WARNING: Using fallback value 1200000 for 40k trips. Run generate_metrics.py to calculate actual trips from events file.")
    
    # Compare 40k (largest component) with Geovelo (largest component)
    cmp_40k_largest_component = align_and_compare(matsim_40k_largest, ref_largest_for_20k) if ref_largest_for_20k is not None and not matsim_40k_largest.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    stats_matsim_40k_largest = compute_stats(matsim_40k_largest, actual_trips=matsim_40k_largest_trips) if not matsim_40k_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    print("\nStep 8/8: Processing 40k simulation vs Geovelo (arrondissements 1-12, largest component)...")
    print("="*60)
    
    # Load 40k data for arrondissements 1-12 (all extended network)
    matsim_df_40k_1_12 = None
    if MATSIM_EVENTS_40K.exists() and SECTION_MAPPING_EXTENDED.exists():
        try:
            print("  Calculating section volumes from events (arrondissements 1-12)...")
            section_volumes_40k_full = calculate_section_volumes_from_events(MATSIM_EVENTS_40K, SECTION_MAPPING_EXTENDED)
            
            if section_volumes_40k_full:
                matsim_per_section_40k_full = pd.DataFrame([
                    {'section_id': str(sid), 'volume': vol}
                    for sid, vol in section_volumes_40k_full.items()
                ])
                
                # Filter to arrondissements 1-12
                geom = pd.read_csv(SECTION_GRAPH)
                arr_col = "arrondissement" if "arrondissement" in geom.columns else "city_name"
                keep_sections_1_12 = set(geom[geom[arr_col].isin(TARGET_ARR_1_12)]["id"].astype(str))
                matsim_per_section_40k_full = matsim_per_section_40k_full[
                    matsim_per_section_40k_full["section_id"].astype(str).isin(keep_sections_1_12)
                ]
                
                # Convert daily volumes to monthly volumes (multiply by 30)
                matsim_per_section_40k_full["volume"] = matsim_per_section_40k_full["volume"] * 30.0
                matsim_per_section_40k_full = matsim_per_section_40k_full.rename(columns={"section_id": "link"})
                
                matsim_df_40k_1_12 = matsim_per_section_40k_full
                print(f"  Loaded 40k MATSim data: {len(matsim_df_40k_1_12)} sections (arr 1-12)")
        except Exception as e:
            print(f"Warning: Could not load 40k MATSim data (1-12): {e}")
            matsim_df_40k_1_12 = pd.DataFrame(columns=["link", "volume"])
    
    # Compare 40k (1-12, all sections) with Geovelo (1-12, all sections)
    cmp_40k_1_12_all = align_and_compare(matsim_df_40k_1_12, ref_df_1_12) if ref_df_1_12 is not None and not ref_df_1_12.empty and matsim_df_40k_1_12 is not None and not matsim_df_40k_1_12.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    # Filter 40k (1-12) to largest component for fair comparison
    # IMPORTANT: Include ALL sections in largest component, even those with zero traffic
    if matsim_df_40k_1_12 is not None and not matsim_df_40k_1_12.empty:
        # Start with all sections in largest component
        all_largest_sections_1_12 = pd.DataFrame({"link": list(largest_component_sections_1_12)})
        # Merge with MATSim data (this adds volumes for sections with traffic)
        matsim_40k_1_12_largest = all_largest_sections_1_12.merge(
            matsim_df_40k_1_12[matsim_df_40k_1_12["link"].astype(str).isin(largest_component_sections_1_12)],
            on="link",
            how="left"
        )
        # Fill missing volumes with 0 (sections with no traffic)
        matsim_40k_1_12_largest["volume"] = matsim_40k_1_12_largest["volume"].fillna(0.0)
    else:
        matsim_40k_1_12_largest = pd.DataFrame(columns=["link", "volume"])
    
    # Calculate actual trips for filtered data (arrondissements 1-12, largest component only)
    # Total trips = from metrics.json (same as full simulation, since trips are counted at agent level, not section level)
    metrics = load_metrics()
    matsim_40k_1_12_largest_trips = metrics["simulations"].get("extended_40k", {}).get("trips_per_month", 1200000)
    if matsim_40k_1_12_largest_trips == 1200000:
        print(f"  WARNING: Using fallback value 1200000 for 40k trips. Run generate_metrics.py to calculate actual trips from events file.")
    
    # Compare 40k (1-12, largest component) with Geovelo (1-12, largest component)
    cmp_40k_1_12_largest = align_and_compare(matsim_40k_1_12_largest, ref_1_12_largest) if not ref_1_12_largest.empty and not matsim_40k_1_12_largest.empty else {
        "pearson": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    stats_matsim_40k_1_12_largest = compute_stats(matsim_40k_1_12_largest, actual_trips=matsim_40k_1_12_largest_trips) if not matsim_40k_1_12_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }

    html = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>MATSim Metrics Dashboard</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; }}
    h1 {{ margin-bottom: 8px; }}
    h2 {{ margin-top: 24px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }}
    .card {{ border: 1px solid #ccc; border-radius: 8px; padding: 12px; }}
    .value {{ font-size: 1.4em; font-weight: 600; }}
    .label {{ color: #555; }}
    table {{ border-collapse: collapse; margin-top: 12px; }}
    th, td {{ border: 1px solid #ddd; padding: 6px 10px; text-align: right; }}
    th {{ background: #f5f5f5; }}
  </style>
  <script>
    const stats_ref_1_12_largest = {json.dumps(stats_ref_1_12_largest, indent=2)};
    const stats_ref_1_12_all = {json.dumps(stats_ref_1_12_all, indent=2)};
    const stats_ref_largest_for_20k = {json.dumps(stats_ref_largest_for_20k, indent=2)};
    const stats_ref_1_4_all = {json.dumps(stats_ref_1_4_all, indent=2)};
    const stats_matsim_20k_1_12_largest = {json.dumps(stats_matsim_20k_1_12_largest, indent=2)};
    const stats_matsim_20k_largest = {json.dumps(stats_matsim_20k_largest, indent=2)};
    const stats_matsim_40k_largest = {json.dumps(stats_matsim_40k_largest, indent=2)};
    const stats_matsim_40k_1_12_largest = {json.dumps(stats_matsim_40k_1_12_largest, indent=2)};
    const cmp_20k_ref = {json.dumps(cmp_20k_ref, indent=2)};
    const cmp_20k_largest_component = {json.dumps(cmp_20k_largest_component, indent=2)};
    const cmp_20k_1_12_largest = {json.dumps(cmp_20k_1_12_largest, indent=2)};
    const cmp_20k_1_12_all = {json.dumps(cmp_20k_1_12_all, indent=2)};
    const cmp_40k_ref = {json.dumps(cmp_40k_ref, indent=2)};
    const cmp_40k_largest_component = {json.dumps(cmp_40k_largest_component, indent=2)};
    const cmp_40k_1_12_largest = {json.dumps(cmp_40k_1_12_largest, indent=2)};
    const cmp_40k_1_12_all = {json.dumps(cmp_40k_1_12_all, indent=2)};
    function fill(prefix, data) {{
      for (const [k,v] of Object.entries(data)) {{
        const el = document.getElementById(prefix + k);
        if (el) {{
            if (typeof v === 'number') {{
            // Format percentages with 1 decimal, others with 3 decimals
            if (k.includes('coverage') || k.includes('Coverage') || k.includes('precision') || k.includes('recall') || k.includes('overlap')) {{
              // Coverage, precision, recall, overlap are stored as decimal (0.0-1.0), convert to percentage
              el.innerText = (v * 100).toLocaleString(undefined, {{maximumFractionDigits: 1}}) + '%';
            }} else if (k.includes('mean_per_link') || k.includes('p90') || k.includes('p99')) {{
              // Mean per link, p90, p99 are normalized (proportion of total trips), convert to percentage
              el.innerText = (v * 100).toLocaleString(undefined, {{maximumFractionDigits: 3}}) + '%';
            }} else {{
              el.innerText = v.toLocaleString(undefined, {{maximumFractionDigits: 3}});
            }}
          }} else {{
            el.innerText = v;
          }}
        }}
      }}
    }}
    window.onload = () => {{
      fill("geovelo_1_12_largest_", stats_ref_1_12_largest);
      fill("geovelo_1_12_all_", stats_ref_1_12_all);
      fill("geovelo_1_4_largest_", stats_ref_largest_for_20k);
      fill("geovelo_1_4_all_", stats_ref_1_4_all);
      fill("matsim_20k_1_12_largest_", stats_matsim_20k_1_12_largest);
      fill("matsim_20k_1_4_largest_", stats_matsim_20k_largest);
      fill("matsim_40k_1_4_largest_", stats_matsim_40k_largest);
      fill("matsim_40k_1_12_largest_", stats_matsim_40k_1_12_largest);
      fill("cmp_20k_1_4_all_", cmp_20k_ref);
      fill("cmp_20k_1_4_largest_", cmp_20k_largest_component);
      fill("cmp_20k_1_12_largest_", cmp_20k_1_12_largest);
      fill("cmp_20k_1_12_all_", cmp_20k_1_12_all);
      fill("cmp_40k_1_4_all_", cmp_40k_ref);
      fill("cmp_40k_1_4_largest_", cmp_40k_largest_component);
      fill("cmp_40k_1_12_largest_", cmp_40k_1_12_largest);
      fill("cmp_40k_1_12_all_", cmp_40k_1_12_all);
    }};
  </script>
</head>
<body>
  <h1>MATSim Metrics Dashboard</h1>

  <h2>Statistics Summary</h2>
  <table>
    <tr>
      <th>Scenario</th>
      <th>Total trips</th>
      <th>Links</th>
      <th>Links with traffic</th>
      <th>Coverage</th>
      <th>Mean per link (% of total)</th>
      <th>p90 (% of total)</th>
      <th>p99 (% of total)</th>
      <th>Gini</th>
    </tr>
    <tr>
      <th>Geovelo (Arr 1-12, Largest Component)</th>
      <td id="geovelo_1_12_largest_total_trips"></td>
      <td id="geovelo_1_12_largest_links"></td>
      <td id="geovelo_1_12_largest_links_with_traffic"></td>
      <td id="geovelo_1_12_largest_coverage"></td>
      <td id="geovelo_1_12_largest_mean_per_link"></td>
      <td id="geovelo_1_12_largest_p90"></td>
      <td id="geovelo_1_12_largest_p99"></td>
      <td id="geovelo_1_12_largest_gini"></td>
    </tr>
    <tr>
      <th>Geovelo (Arr 1-12, All Sections)</th>
      <td id="geovelo_1_12_all_total_trips"></td>
      <td id="geovelo_1_12_all_links"></td>
      <td id="geovelo_1_12_all_links_with_traffic"></td>
      <td id="geovelo_1_12_all_coverage"></td>
      <td id="geovelo_1_12_all_mean_per_link"></td>
      <td id="geovelo_1_12_all_p90"></td>
      <td id="geovelo_1_12_all_p99"></td>
      <td id="geovelo_1_12_all_gini"></td>
    </tr>
    <tr>
      <th>Geovelo (Arr 1-4, Largest Component)</th>
      <td id="geovelo_1_4_largest_total_trips"></td>
      <td id="geovelo_1_4_largest_links"></td>
      <td id="geovelo_1_4_largest_links_with_traffic"></td>
      <td id="geovelo_1_4_largest_coverage"></td>
      <td id="geovelo_1_4_largest_mean_per_link"></td>
      <td id="geovelo_1_4_largest_p90"></td>
      <td id="geovelo_1_4_largest_p99"></td>
      <td id="geovelo_1_4_largest_gini"></td>
    </tr>
    <tr>
      <th>Geovelo (Arr 1-4, All Sections)</th>
      <td id="geovelo_1_4_all_total_trips"></td>
      <td id="geovelo_1_4_all_links"></td>
      <td id="geovelo_1_4_all_links_with_traffic"></td>
      <td id="geovelo_1_4_all_coverage"></td>
      <td id="geovelo_1_4_all_mean_per_link"></td>
      <td id="geovelo_1_4_all_p90"></td>
      <td id="geovelo_1_4_all_p99"></td>
      <td id="geovelo_1_4_all_gini"></td>
    </tr>
    <tr>
      <th>Agent Simulation 20k (Arr 1-12, Largest Component)</th>
      <td id="matsim_20k_1_12_largest_total_trips"></td>
      <td id="matsim_20k_1_12_largest_links"></td>
      <td id="matsim_20k_1_12_largest_links_with_traffic"></td>
      <td id="matsim_20k_1_12_largest_coverage"></td>
      <td id="matsim_20k_1_12_largest_mean_per_link"></td>
      <td id="matsim_20k_1_12_largest_p90"></td>
      <td id="matsim_20k_1_12_largest_p99"></td>
      <td id="matsim_20k_1_12_largest_gini"></td>
    </tr>
    <tr>
      <th>Agent Simulation 20k (Arr 1-4, Largest Component)</th>
      <td id="matsim_20k_1_4_largest_total_trips"></td>
      <td id="matsim_20k_1_4_largest_links"></td>
      <td id="matsim_20k_1_4_largest_links_with_traffic"></td>
      <td id="matsim_20k_1_4_largest_coverage"></td>
      <td id="matsim_20k_1_4_largest_mean_per_link"></td>
      <td id="matsim_20k_1_4_largest_p90"></td>
      <td id="matsim_20k_1_4_largest_p99"></td>
      <td id="matsim_20k_1_4_largest_gini"></td>
    </tr>
    <tr>
      <th>Agent Simulation 40k (Arr 1-4, Largest Component)</th>
      <td id="matsim_40k_1_4_largest_total_trips"></td>
      <td id="matsim_40k_1_4_largest_links"></td>
      <td id="matsim_40k_1_4_largest_links_with_traffic"></td>
      <td id="matsim_40k_1_4_largest_coverage"></td>
      <td id="matsim_40k_1_4_largest_mean_per_link"></td>
      <td id="matsim_40k_1_4_largest_p90"></td>
      <td id="matsim_40k_1_4_largest_p99"></td>
      <td id="matsim_40k_1_4_largest_gini"></td>
    </tr>
    <tr>
      <th>Agent Simulation 40k (Arr 1-12, Largest Component)</th>
      <td id="matsim_40k_1_12_largest_total_trips"></td>
      <td id="matsim_40k_1_12_largest_links"></td>
      <td id="matsim_40k_1_12_largest_links_with_traffic"></td>
      <td id="matsim_40k_1_12_largest_coverage"></td>
      <td id="matsim_40k_1_12_largest_mean_per_link"></td>
      <td id="matsim_40k_1_12_largest_p90"></td>
      <td id="matsim_40k_1_12_largest_p99"></td>
      <td id="matsim_40k_1_12_largest_gini"></td>
    </tr>
  </table>
  
  <h2>Comparison Metrics</h2>
  <table>
    <tr>
      <th>Comparison</th>
      <th>Linear correlation</th>
      <th>Top-5% Precision</th>
    </tr>
    <tr>
      <th>20k Agents vs Geovelo (Arr 1-4, All Sections)</th>
      <td id="cmp_20k_1_4_all_pearson"></td>
      <td id="cmp_20k_1_4_all_top5_precision"></td>
    </tr>
    <tr>
      <th>20k Agents vs Geovelo (Arr 1-4, Largest Component)</th>
      <td id="cmp_20k_1_4_largest_pearson"></td>
      <td id="cmp_20k_1_4_largest_top5_precision"></td>
    </tr>
    <tr>
      <th>20k Agents vs Geovelo (Arr 1-12, Largest Component)</th>
      <td id="cmp_20k_1_12_largest_pearson"></td>
      <td id="cmp_20k_1_12_largest_top5_precision"></td>
    </tr>
    <tr>
      <th>20k Agents vs Geovelo (Arr 1-12, All Sections)</th>
      <td id="cmp_20k_1_12_all_pearson"></td>
      <td id="cmp_20k_1_12_all_top5_precision"></td>
    </tr>
    <tr>
      <th>40k Agents vs Geovelo (Arr 1-4, All Sections)</th>
      <td id="cmp_40k_1_4_all_pearson"></td>
      <td id="cmp_40k_1_4_all_top5_precision"></td>
    </tr>
    <tr>
      <th>40k Agents vs Geovelo (Arr 1-4, Largest Component)</th>
      <td id="cmp_40k_1_4_largest_pearson"></td>
      <td id="cmp_40k_1_4_largest_top5_precision"></td>
    </tr>
    <tr>
      <th>40k Agents vs Geovelo (Arr 1-12, Largest Component)</th>
      <td id="cmp_40k_1_12_largest_pearson"></td>
      <td id="cmp_40k_1_12_largest_top5_precision"></td>
    </tr>
    <tr>
      <th>40k Agents vs Geovelo (Arr 1-12, All Sections)</th>
      <td id="cmp_40k_1_12_all_pearson"></td>
      <td id="cmp_40k_1_12_all_top5_precision"></td>
    </tr>
  </table>

</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print("\n" + "="*60)
    print(f"✓ Dashboard generated successfully: {OUT_HTML}")
    print("="*60)


if __name__ == "__main__":
    main()

