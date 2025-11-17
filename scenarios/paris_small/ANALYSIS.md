# Analysis of Simulation Results

## Summary

This document analyzes the comparison between MATSim simulation results and Geovelo data.

## Results Comparison

### Version 1 (1000 agents):
- Matched sections: 552
- Correlation: 0.0835
- MAE: 59.56
- Mean simulated (daily): 6.50
- Mean Geovelo (monthly): 62.13

### Version 2 (5000 agents):
- Matched sections: 1354
- Correlation: 0.0615
- MAE: 55.88
- Mean simulated (daily): 13.09
- Mean simulated (monthly est.): 392.66
- Mean Geovelo (monthly): 56.46
- Ratio (sim monthly / geo): 6.96

## Key Issues Identified

### 1. Routing Method
**Problem**: MATSim bike mode uses direct routing (teleportation) without intermediate links.
- Only start and end links are counted
- No intermediate links in routes
- This underestimates link usage

**Impact**: We can only count trips that start/end on each link, not trips passing through.

### 2. Time Scale Mismatch
**Problem**: 
- Simulation: Single day
- Geovelo: Monthly average

**Impact**: Direct comparison is problematic. Monthly average includes:
- Weekday/weekend variations
- Weather effects
- Seasonal variations
- Multiple days of data

### 3. Population Size
**Problem**: Even with 5000 agents, simulation produces ~6.96x more trips than Geovelo data suggests.

**Possible reasons**:
- Geovelo data may represent only a subset of cyclists (app users)
- Simulation assumes all agents cycle (100% mode share)
- Real cycling mode share is lower
- Geovelo data may be filtered/processed differently

### 4. Activity Patterns
**Problem**: Only home-work-home patterns
- Missing: shopping, leisure, school trips
- Missing: complex activity chains
- Missing: time-of-day variations

### 5. OD Pairs
**Problem**: Random home/work locations
- Not based on real data
- May not reflect actual travel patterns
- No consideration of land use

## Recommendations

### For Better Comparison:

1. **Use daily Geovelo data** (if available) instead of monthly averages
2. **Scale down simulation** to match Geovelo volume (apply mode share factor)
3. **Improve routing**: Use network-based routing for bikes to capture intermediate links
4. **Add more activity types**: Include shopping, leisure, school activities
5. **Use real OD data**: If available, use actual origin-destination pairs
6. **Normalize properly**: Account for weekday/weekend, weather, etc.

### For Representativeness Analysis:

The low correlation (0.06) suggests:
- **Simulation is too simplified** to answer representativeness question
- **Need better calibration** before meaningful comparison
- **Geovelo data may be representative**, but we can't verify with this basic simulation

## Conclusion

The proof-of-concept demonstrates:
- ✅ Technical implementation works
- ✅ Can extract and compare data
- ❌ Simulation too simplified for meaningful representativeness analysis
- ❌ Need significant improvements before drawing conclusions about Geovelo data

