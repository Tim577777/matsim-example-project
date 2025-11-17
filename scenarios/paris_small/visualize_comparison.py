#!/usr/bin/env python3
"""
Simple scatter plot visualization for simulated vs Geovelo frequencies.
Requires: matplotlib (pip install matplotlib)
"""

import csv
import sys

try:
    import matplotlib.pyplot as plt
except ImportError:
    print("Error: matplotlib is required. Install with: pip install matplotlib")
    print("\nAlternatively, you can view the comparison.csv file directly.")
    sys.exit(1)

def calculate_correlation(x, y):
    """Calculate Pearson correlation coefficient."""
    n = len(x)
    if n == 0:
        return 0.0
    
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    
    numerator = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n))
    denom_x = sum((x[i] - mean_x) ** 2 for i in range(n))
    denom_y = sum((y[i] - mean_y) ** 2 for i in range(n))
    
    if denom_x == 0 or denom_y == 0:
        return 0.0
    
    return numerator / ((denom_x * denom_y) ** 0.5)

def main():
    if len(sys.argv) < 2:
        print("Usage: python visualize_comparison.py <comparison.csv>")
        sys.exit(1)
    
    comparison_file = sys.argv[1]
    
    # Read comparison data
    geovelo_freqs = []
    simulated_freqs = []
    
    with open(comparison_file, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                geo = float(row['geovelo_frequency'])
                sim = float(row['simulated_frequency'])
                geovelo_freqs.append(geo)
                simulated_freqs.append(sim)
            except (ValueError, KeyError):
                continue
    
    if len(geovelo_freqs) == 0:
        print("No valid data found in comparison file")
        sys.exit(1)
    
    # Create scatter plot
    plt.figure(figsize=(10, 8))
    plt.scatter(geovelo_freqs, simulated_freqs, alpha=0.5, s=20)
    plt.xlabel('Geovelo Frequency (monthly average)')
    plt.ylabel('Simulated Frequency (daily)')
    plt.title('Simulated vs Geovelo Cycling Frequencies\n1er Arrondissement, Paris')
    plt.grid(True, alpha=0.3)
    
    # Add diagonal line for reference
    max_val = max(max(geovelo_freqs), max(simulated_freqs))
    plt.plot([0, max_val], [0, max_val], 'r--', alpha=0.5, label='y=x')
    plt.legend()
    
    # Calculate and display correlation
    correlation = calculate_correlation(geovelo_freqs, simulated_freqs)
    plt.text(0.05, 0.95, f'Correlation: {correlation:.4f}', 
             transform=plt.gca().transAxes, 
             bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5),
             verticalalignment='top')
    
    # Save plot
    output_file = comparison_file.replace('.csv', '_scatter.png')
    plt.savefig(output_file, dpi=150, bbox_inches='tight')
    print(f"Scatter plot saved to: {output_file}")
    
    # Also show basic statistics
    mean_geo = sum(geovelo_freqs) / len(geovelo_freqs)
    mean_sim = sum(simulated_freqs) / len(simulated_freqs)
    print(f"\nStatistics:")
    print(f"  Correlation coefficient: {correlation:.4f}")
    print(f"  Mean Geovelo frequency: {mean_geo:.2f}")
    print(f"  Mean Simulated frequency: {mean_sim:.2f}")
    print(f"  Number of matched sections: {len(geovelo_freqs)}")

if __name__ == '__main__':
    main()

