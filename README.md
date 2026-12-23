# Spatiotemporal Pricing for EV Charging to Mitigate Zonal Power Demand Peaks

Code for the paper by Nima Rashgi Shishvan and Zhaomiao Guo, *2025 IEEE Power & Energy Society General Meeting (PESGM)*. [doi:10.1109/PESGM52009.2025.11225726](https://doi.org/10.1109/PESGM52009.2025.11225726)

When many EVs charge as soon as they park, demand in a zone can peak sharply. This project finds electricity prices, by zone and 15-minute interval, that lead EVs to spread their charging out.

## Method

The problem is a bilevel program:

- **Upper level:** sets prices to minimize the peak zonal charging load. Prices stay within a range and have a fixed daily average.
- **Lower level:** each EV minimizes its charging and battery degradation cost, given the prices, its trips and its battery limits.

The lower level is replaced by its KKT optimality conditions. This gives a single-level problem with bilinear complementarity constraints, which is solved with Gurobi.

## Results

Peak load with the settings in this repository (23 EVs, two census tracts with chargers):

| Zone | Uncoordinated charging | With spatiotemporal prices |
| --- | --- | --- |
| 17-31-770201 | 61.1 kW | 8.2 kW |
| 17-31-770202 | 32.0 kW | 8.2 kW |

## Files

| File | Purpose |
| --- | --- |
| `multipleEV.py` | Bilevel pricing model |
| `multipleEV-Uncoord.py` | Baseline without prices, where EVs charge as early as possible |
| `common.py` | Charging constraints, solver settings and output shared by both models |
| `Data.py` | Loads and filters the trip chains |
| `Chainlist-new.txt` | Trip-chain input data |

## Running

Requires Python 3.9 or later and a [Gurobi](https://www.gurobi.com/) license. The models are too large for the limited license that comes with `gurobipy`. Free academic licenses are available.

```
pip install -r requirements.txt
python multipleEV.py
python multipleEV-Uncoord.py
```

Results are written as CSV files to `results/`: all nonzero variables, prices (bilevel model only), the load of each EV (bilevel model only) and the load of each zone. Loads are in kWh per 15-minute interval.

## Data

`Chainlist-new.txt` is a list of trip chains derived from the public [My Daily Travel survey](https://www.cmap.illinois.gov/data/transportation/travel-survey) by the Chicago Metropolitan Agency for Planning (CMAP). Each trip is stored as:

```
[traveler info, origin tract, destination tract, start interval, end interval, distance (miles), destination type]
```

Intervals are 15 minutes long, 96 per day. `Data.py` shifts them so that the day starts at 3 AM, merges stops that are too short to charge, and keeps travelers who visit the charging zones at least twice.

## Citation

```bibtex
@INPROCEEDINGS{11225726,
  author={Shishvan, Nima Rashgi and Guo, Zhaomiao},
  booktitle={2025 IEEE Power & Energy Society General Meeting (PESGM)},
  title={Spatiotemporal Pricing for EV Charging to Mitigate Zonal Power Demand Peaks},
  year={2025},
  pages={1-5},
  doi={10.1109/PESGM52009.2025.11225726}}
```
