# Simulation Results - Version 3 (Improved)

## Improvements Made

1. **Shopping Activity**: 20% of agents do shopping after work
2. **Leisure Activity**: 10% of agents do leisure after work
3. **Spatial Analysis**: New tool to identify spatial patterns

**Note**: Network-based routing was attempted but requires fully connected network. Using teleportation for now.

## Results Summary

### Version 3 (5000 agents, shopping/leisure):
- **Matched sections**: 1437 (↑ from 1354)
- **Correlation coefficient**: 0.0493 (↓ from 0.0615)
- **Mean Absolute Error**: 58.94 (↑ from 55.88)
- **Mean simulated frequency**: 14.17 daily / 425.18 monthly est. (↑ from 13.09/392.66)
- **Mean Geovelo frequency**: 58.94 monthly average
- **Ratio (sim monthly / geo)**: 7.21 (↑ from 6.96)
- **Estimated Geovelo coverage**: ~13.9% of simulated cyclists (↓ from 14.4%)
- **Total bike trips**: 11,529 (↑ significantly)

### Version 2 (5000 agents, home-work-home only):
- **Matched sections**: 1354
- **Correlation coefficient**: 0.0615
- **Mean Absolute Error**: 55.88
- **Mean simulated frequency**: 13.09 daily / 392.66 monthly est.
- **Mean Geovelo frequency**: 56.46 monthly average
- **Ratio (sim monthly / geo)**: 6.96
- **Estimated Geovelo coverage**: ~14.4% of simulated cyclists

## Analysis

### Improvements:
- ✅ **More trips**: 11,529 vs ~6,500 (shopping/leisure activities working)
- ✅ **More sections matched**: 1437 vs 1354 (better coverage)
- ✅ **Spatial analysis available**: Can identify where differences occur

### Trade-offs:
- ⚠️ **Slightly lower correlation**: 0.0493 vs 0.0615 (more trips but not better aligned)
- ⚠️ **Higher MAE**: 58.94 vs 55.88 (more variation)

### Spatial Analysis Results:
- **Similar (within 20%)**: 80 sections (5.6%)
- **Simulated higher**: 231 sections (16.1%)
- **Geovelo higher**: 1126 sections (78.4%)

## Interpretation

The additional activities (shopping/leisure) increase trip volume but don't necessarily improve correlation with Geovelo data. This suggests:

1. **More trips ≠ better alignment**: Adding trips doesn't automatically match Geovelo patterns
2. **Geovelo may represent different trip types**: Geovelo data might include different activity patterns
3. **Need better calibration**: Trip distribution needs adjustment, not just more trips

## Next Steps

1. **Network-based routing**: Fix network connectivity issues to enable proper routing
2. **Better OD pairs**: Use real origin-destination data instead of random
3. **Mode share calibration**: Scale down to realistic cycling share (e.g., 20%)
4. **Activity timing**: Better match real activity patterns

## Files

- `simulated_frequencies_v3.csv` - Extracted simulation results
- `comparison_v3.csv` - Comparison with Geovelo
- `spatial_analysis_v3.csv` - Spatial pattern analysis
- `population_v3.xml` - Population with shopping/leisure activities

