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

ROOT = Path(__file__).resolve().parent
OUT_HTML = ROOT / "metrics_dashboard.html"

MATSIM_LINKS = ROOT / "output" / "output_links.csv.gz"
MATSIM_EVENTS = ROOT / "output" / "ITERS" / "it.0" / "0.events.xml.gz"
SECTION_STATS = ROOT / "SectionStatsParis2024Monthly.csv"
SECTION_GRAPH = ROOT / "SectionGraphParis.csv"
NETWORK_XML = ROOT / "network_sectiongraph_connected.xml"
SECTION_MAPPING = ROOT / "network_sectiongraph_connected_section_mapping.csv"

# Focus only on arrondissements 1-4 to align with simulation demand
TARGET_ARR = {"1er Arrondissement", "2e Arrondissement", "3e Arrondissement", "4e Arrondissement"}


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
        trips_per_day = 40000  # From simulation
        avg_links_per_trip = total_link_volumes / trips_per_day if trips_per_day > 0 else 43.55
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
            for event, elem in ET.iterparse(f, events=('end',)):
                if elem.tag == 'event' and elem.get('type') == 'departure':
                    if elem.get('legMode') == 'bike':
                        trips += 1
                elem.clear()
    except Exception:
        return 0
    # Convert to monthly if requested
    if monthly:
        trips = trips * 30
    return trips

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
    # Use actual trips count if provided, otherwise sum volumes (for Geovelo)
    total_trips = actual_trips if actual_trips is not None else df["volume"].sum()
    n_links = len(df)
    nonzero = int((df["volume"] > 0).sum())
    # Mean per link: if actual_trips is provided, use it to calculate mean per active link
    # Otherwise, use the mean of volumes (for Geovelo which already has trip volumes)
    if actual_trips is not None and actual_trips > 0:
        # For MATSim: mean per active link = total trips / active links
        mean_v = total_trips / nonzero if nonzero > 0 else 0.0
    else:
        # For Geovelo: mean per active link = mean of volumes (already trip volumes)
        mean_v = df[df["volume"] > 0]["volume"].mean() if nonzero > 0 else 0.0
    p90 = df["volume"].quantile(0.9)
    p99 = df["volume"].quantile(0.99)
    gini = gini_coeff(df["volume"].values)
    coverage = nonzero / n_links if n_links else 0
    return {
        "total_trips": int(total_trips),
        "links": int(n_links),
        "links_with_traffic": nonzero,
        "coverage": coverage,
        "mean_per_link": float(mean_v),
        "p90": float(p90),
        "p99": float(p99),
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


def analyze_network_stats():
    """Analyze MATSim network statistics (nodes and links)."""
    if not NETWORK_XML.exists():
        return {
            'total_nodes': 0,
            'total_links': 0,
            'links_with_traffic': 0,
            'nodes_with_traffic': 0
        }
    
    try:
        # Parse XML to count nodes and links
        tree = ET.parse(NETWORK_XML)
        root = tree.getroot()
        
        # Count nodes
        nodes = root.findall('.//node')
        total_nodes = len(nodes)
        
        # Count links
        links = root.findall('.//link')
        total_links = len(links)
        
        # Count links with traffic (from MATSim output)
        links_with_traffic = 0
        nodes_with_traffic = set()
        if MATSIM_LINKS.exists():
            try:
                matsim_df = load_links(MATSIM_LINKS, convert_to_trip_volumes=False)
                links_with_traffic = len(matsim_df[matsim_df['volume'] > 0])
                
                # Get nodes with traffic from links
                # Load mapping to get section info, then infer nodes
                # For simplicity, we'll just count links with traffic
                # Nodes with traffic would require more complex analysis
            except:
                pass
        
        link_coverage = (links_with_traffic / total_links * 100) if total_links > 0 else 0
        
        return {
            'total_nodes': total_nodes,
            'total_links': total_links,
            'links_with_traffic': links_with_traffic,
            'link_coverage': link_coverage
        }
    except Exception as e:
        print(f"Warning: Could not analyze network: {e}")
        return {
            'total_nodes': 0,
            'total_links': 0,
            'links_with_traffic': 0,
            'link_coverage': 0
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
    # This ensures fair comparison even when datasets have different sizes
    k_a = max(1, int(0.05 * len(df_a)))
    k_b = max(1, int(0.05 * len(df_b)))
    top_a = set(df_a.nlargest(k_a, "volume")["link"])
    top_b = set(df_b.nlargest(k_b, "volume")["link"])
    
    # Now merge for correlation and MAE calculations
    merged = df_a.merge(df_b, on="link", how="outer", suffixes=("_a", "_b")).fillna(0)
    a = merged["volume_a"].values
    b = merged["volume_b"].values
    if (a == 0).all() or (b == 0).all():
        corr_p = 0.0
        corr_s = 0.0
    else:
        corr_p = float(pd.Series(a).corr(pd.Series(b), method="pearson"))
        corr_s = float(pd.Series(a).corr(pd.Series(b), method="spearman"))
    mae = float(np.mean(np.abs(a - b)))
    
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
        # Top-5% of common sections in each dataset
        df_a_common = df_a[df_a["link"].isin(common_sections)]
        df_b_common = df_b[df_b["link"].isin(common_sections)]
        k_a_common = max(1, int(0.05 * len(df_a_common)))
        k_b_common = max(1, int(0.05 * len(df_b_common)))
        top_a_common = set(df_a_common.nlargest(k_a_common, "volume")["link"])
        top_b_common = set(df_b_common.nlargest(k_b_common, "volume")["link"])
        overlap_common = len(top_a_common & top_b_common)
        jacc_common = overlap_common / len(top_a_common | top_b_common) if top_a_common | top_b_common else 0.0
        precision_common = overlap_common / len(top_a_common) if len(top_a_common) > 0 else 0.0
    else:
        jacc_common = 0.0
        precision_common = 0.0
    
    return {
        "pearson": corr_p, 
        "spearman": corr_s, 
        "mae": mae, 
        "top5_overlap": jacc,
        "top5_precision": precision,  # Of MATSim top-5%, how many in Geovelo top-5%?
        "top5_recall": recall,  # Of Geovelo top-5%, how many in MATSim top-5%?
        "top5_overlap_common": jacc_common,  # Overlap in common sections only
        "top5_precision_common": precision_common  # Precision in common sections only
    }


def main():
    filtered_mapping = load_filtered_mapping()
    if filtered_mapping.empty:
        print("Warning: filtered mapping is empty; skipping filtering and geovelo comparison.")
        filtered_mapping = None

    # Load MATSim simulation results
    # Convert to trip volumes (monthly) to match Geovelo format
    try:
        matsim_df = load_links(MATSIM_LINKS, convert_to_trip_volumes=True)
        if filtered_mapping is not None:
            matsim_df = matsim_df[matsim_df["link"].isin(filtered_mapping["link"])]
    except Exception as e:
        print(f"Warning: Could not load MATSim links: {e}")
        matsim_df = pd.DataFrame(columns=["link", "volume"])

    # Load Reference (Geovelo aggregate) - per section, not per link
    ref_df = load_geovelo_links(filtered_mapping) if filtered_mapping is not None else None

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

    # Count actual trips from events file for MATSim
    # Convert to monthly to match Geovelo (which shows monthly averages)
    matsim_trips_daily = count_trips_from_events(MATSIM_EVENTS, monthly=False)
    matsim_trips_monthly = matsim_trips_daily * 30
    
    # MUUTOS: Käytä sectioneja statistiikassa, ei linkkejä
    # Tämä antaa molemmille 13,437 sectionia (sama kuin Geovelo)
    stats_matsim = compute_stats(matsim_df_for_stats, actual_trips=matsim_trips_monthly)
    stats_ref = compute_stats(ref_df) if ref_df is not None else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }

    cmp_matsim_ref = align_and_compare(matsim_df_for_comparison, ref_df) if ref_df is not None else {
        "pearson": 0, "spearman": 0, "mae": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }

    # Analyze section components
    section_graph = pd.read_csv(SECTION_GRAPH)
    arr_col = "arrondissement" if "arrondissement" in section_graph.columns else "city_name"
    section_graph_filtered = section_graph[section_graph[arr_col].isin(TARGET_ARR)]
    section_stats = analyze_section_components(section_graph_filtered)
    
    # Get largest component sections for fair comparison
    # Use components from section_stats (already calculated)
    components_dict = section_stats.get('components', {})
    sorted_components = sorted(
        components_dict.items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    )
    largest_component_sections = set(str(sid) for sid in sorted_components[0][1]) if sorted_components else set()
    
    # Filter MATSim and Geovelo data to largest component only
    matsim_largest = matsim_df_for_comparison[matsim_df_for_comparison["link"].astype(str).isin(largest_component_sections)].copy()
    ref_largest = ref_df[ref_df["link"].astype(str).isin(largest_component_sections)].copy() if ref_df is not None else None
    
    # Calculate comparison metrics for largest component only
    cmp_largest_component = align_and_compare(matsim_largest, ref_largest) if ref_largest is not None and not ref_largest.empty else {
        "pearson": 0, "spearman": 0, "mae": 0, "top5_overlap": 0,
        "top5_precision": 0, "top5_recall": 0, "top5_overlap_common": 0, "top5_precision_common": 0
    }
    
    # Calculate stats for largest component
    stats_matsim_largest = compute_stats(matsim_largest, actual_trips=matsim_trips_monthly) if not matsim_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    stats_ref_largest = compute_stats(ref_largest) if ref_largest is not None and not ref_largest.empty else {
        "total_trips": 0, "links": 0, "links_with_traffic": 0,
        "coverage": 0, "mean_per_link": 0, "p90": 0, "p99": 0, "gini": 0
    }
    
    # Analyze network stats
    network_stats = analyze_network_stats()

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
    const stats_matsim = {json.dumps(stats_matsim, indent=2)};
    const stats_ref = {json.dumps(stats_ref, indent=2)};
    const cmp_matsim_ref = {json.dumps(cmp_matsim_ref, indent=2)};
    const stats_matsim_largest = {json.dumps(stats_matsim_largest, indent=2)};
    const stats_ref_largest = {json.dumps(stats_ref_largest, indent=2)};
    const cmp_largest_component = {json.dumps(cmp_largest_component, indent=2)};
    const section_stats = {json.dumps(section_stats, indent=2)};
    const network_stats = {json.dumps(network_stats, indent=2)};

    function fill(prefix, data) {{
      for (const [k,v] of Object.entries(data)) {{
        const el = document.getElementById(prefix + k);
        if (el) {{
            if (typeof v === 'number') {{
            // Format percentages with 1 decimal, others with 3 decimals
            if (k.includes('coverage') || k.includes('Coverage') || k.includes('precision') || k.includes('recall') || k.includes('overlap')) {{
              // Coverage, precision, recall, overlap are stored as decimal (0.0-1.0), convert to percentage
              el.innerText = (v * 100).toLocaleString(undefined, {{maximumFractionDigits: 1}}) + '%';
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
      fill("matsim_", stats_matsim);
      fill("ref_", stats_ref);
      fill("cmp_", cmp_matsim_ref);
      fill("matsim_largest_", stats_matsim_largest);
      fill("ref_largest_", stats_ref_largest);
      fill("cmp_largest_", cmp_largest_component);
      fill("section_", section_stats);
      fill("network_", network_stats);
    }};
  </script>
</head>
<body>
  <h1>MATSim Metrics Dashboard</h1>

  <h2>MATSim Agents Simulation</h2>
  <div class="grid">
    <div class="card"><div class="label">Total trips</div><div class="value" id="matsim_total_trips"></div></div>
    <div class="card"><div class="label">Links</div><div class="value" id="matsim_links"></div></div>
    <div class="card"><div class="label">Links with traffic</div><div class="value" id="matsim_links_with_traffic"></div></div>
    <div class="card"><div class="label">Coverage</div><div class="value" id="matsim_coverage"></div></div>
    <div class="card"><div class="label">Mean per link</div><div class="value" id="matsim_mean_per_link"></div></div>
    <div class="card"><div class="label">p90</div><div class="value" id="matsim_p90"></div></div>
    <div class="card"><div class="label">p99</div><div class="value" id="matsim_p99"></div></div>
    <div class="card"><div class="label">Gini</div><div class="value" id="matsim_gini"></div></div>
  </div>

  <h2>Reference (Geovelo aggregate)</h2>
  <div class="grid">
    <div class="card"><div class="label">Total trips</div><div class="value" id="ref_total_trips"></div></div>
    <div class="card"><div class="label">Links</div><div class="value" id="ref_links"></div></div>
    <div class="card"><div class="label">Links with traffic</div><div class="value" id="ref_links_with_traffic"></div></div>
    <div class="card"><div class="label">Coverage</div><div class="value" id="ref_coverage"></div></div>
    <div class="card"><div class="label">Mean per link</div><div class="value" id="ref_mean_per_link"></div></div>
    <div class="card"><div class="label">p90</div><div class="value" id="ref_p90"></div></div>
    <div class="card"><div class="label">p99</div><div class="value" id="ref_p99"></div></div>
    <div class="card"><div class="label">Gini</div><div class="value" id="ref_gini"></div></div>
  </div>

  <h2>Comparison vs Reference</h2>
  <table>
    <tr><th></th><th>Pearson</th><th>Spearman</th><th>MAE</th><th>Top-5% Jaccard</th><th>Top-5% Precision</th><th>Top-5% Recall</th></tr>
    <tr><th>MATSim Agents vs Ref</th><td id="cmp_pearson"></td><td id="cmp_spearman"></td><td id="cmp_mae"></td><td id="cmp_top5_overlap"></td><td id="cmp_top5_precision"></td><td id="cmp_top5_recall"></td></tr>
  </table>
  
  <h3>Top-5% Overlap (Common Sections Only)</h3>
  <p>These metrics only consider sections that exist in both MATSim and Geovelo datasets.</p>
  <div class="grid">
    <div class="card"><div class="label">Top-5% Jaccard (Common)</div><div class="value" id="cmp_top5_overlap_common"></div></div>
    <div class="card"><div class="label">Top-5% Precision (Common)</div><div class="value" id="cmp_top5_precision_common"></div></div>
  </div>

  <h2>Comparison: Largest Component Only (Fair Comparison)</h2>
  <p>These metrics compare MATSim and Geovelo data only on the largest connected component (7,694 sections), making the comparison more fair since MATSim agents are restricted to this component.</p>
  
  <h3>MATSim - Largest Component</h3>
  <div class="grid">
    <div class="card"><div class="label">Total trips</div><div class="value" id="matsim_largest_total_trips"></div></div>
    <div class="card"><div class="label">Links</div><div class="value" id="matsim_largest_links"></div></div>
    <div class="card"><div class="label">Links with traffic</div><div class="value" id="matsim_largest_links_with_traffic"></div></div>
    <div class="card"><div class="label">Coverage</div><div class="value" id="matsim_largest_coverage"></div></div>
    <div class="card"><div class="label">Mean per link</div><div class="value" id="matsim_largest_mean_per_link"></div></div>
    <div class="card"><div class="label">p90</div><div class="value" id="matsim_largest_p90"></div></div>
    <div class="card"><div class="label">p99</div><div class="value" id="matsim_largest_p99"></div></div>
    <div class="card"><div class="label">Gini</div><div class="value" id="matsim_largest_gini"></div></div>
  </div>

  <h3>Geovelo - Largest Component</h3>
  <div class="grid">
    <div class="card"><div class="label">Total trips</div><div class="value" id="ref_largest_total_trips"></div></div>
    <div class="card"><div class="label">Links</div><div class="value" id="ref_largest_links"></div></div>
    <div class="card"><div class="label">Links with traffic</div><div class="value" id="ref_largest_links_with_traffic"></div></div>
    <div class="card"><div class="label">Coverage</div><div class="value" id="ref_largest_coverage"></div></div>
    <div class="card"><div class="label">Mean per link</div><div class="value" id="ref_largest_mean_per_link"></div></div>
    <div class="card"><div class="label">p90</div><div class="value" id="ref_largest_p90"></div></div>
    <div class="card"><div class="label">p99</div><div class="value" id="ref_largest_p99"></div></div>
    <div class="card"><div class="label">Gini</div><div class="value" id="ref_largest_gini"></div></div>
  </div>

  <h3>Comparison: Largest Component Only</h3>
  <table>
    <tr><th></th><th>Pearson</th><th>Spearman</th><th>MAE</th><th>Top-5% Jaccard</th><th>Top-5% Precision</th><th>Top-5% Recall</th></tr>
    <tr><th>MATSim vs Geovelo (Largest Component)</th><td id="cmp_largest_pearson"></td><td id="cmp_largest_spearman"></td><td id="cmp_largest_mae"></td><td id="cmp_largest_top5_overlap"></td><td id="cmp_largest_top5_precision"></td><td id="cmp_largest_top5_recall"></td></tr>
  </table>

  <h2>Network Structure</h2>
  <div class="grid">
    <div class="card"><div class="label">Total Sections</div><div class="value" id="section_total_sections"></div></div>
    <div class="card"><div class="label">Total Components</div><div class="value" id="section_total_components"></div></div>
    <div class="card"><div class="label">Sections in Largest Component</div><div class="value" id="section_largest_component_size"></div></div>
    <div class="card"><div class="label">Sections in 2nd Largest Component</div><div class="value" id="section_second_largest_size"></div></div>
    <div class="card"><div class="label">Sections in 3rd Largest Component</div><div class="value" id="section_third_largest_size"></div></div>
    <div class="card"><div class="label">Isolated Sections</div><div class="value" id="section_isolated_count"></div></div>
    <div class="card"><div class="label">Connected Components</div><div class="value" id="section_connected_components_count"></div></div>
  </div>

  <h2>Network Links & Nodes</h2>
  <div class="grid">
    <div class="card"><div class="label">Total Nodes</div><div class="value" id="network_total_nodes"></div></div>
    <div class="card"><div class="label">Total Links</div><div class="value" id="network_total_links"></div></div>
    <div class="card"><div class="label">Links with Traffic</div><div class="value" id="network_links_with_traffic"></div></div>
    <div class="card"><div class="label">Link Coverage (%)</div><div class="value" id="network_link_coverage"></div></div>
  </div>

</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Metrics written to {OUT_HTML}")


if __name__ == "__main__":
    main()

