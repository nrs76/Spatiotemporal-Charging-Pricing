"""Parts shared by the bilevel model and the uncoordinated baseline."""
from pathlib import Path

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

import Data

RESULTS_DIR = Path(__file__).resolve().parent / "results"

TIMES = range(Data.INTERVALS_PER_DAY)

BATTERY_CAPACITY = 40       # kWh
CONSUMPTION = 0.4           # kWh per mile
MAX_CHARGE = 4              # kWh per 15 minutes (16 kW charger)
SOC_MIN, SOC_MAX = 0, 1


class Fleet:
    """Index sets and trip parameters. EVs e and stops i are numbered from 1."""

    def __init__(self, chains):
        self.evs = range(1, len(chains) + 1)
        self.stops = {}         # stops of each EV
        self.zone = {}          # census tract of stop (e, i)
        self.loc_type = {}
        self.distance = {}      # miles driven to reach stop (e, i)
        self.depart = {}        # departure time of the trip to stop (e, i)
        self.arrive = {}
        self.has_charger = {}
        self.parked = {}        # intervals spent at stop (e, i)
        self.soc_times = {}     # the same intervals plus the departure from the stop

        for e, chain in zip(self.evs, chains):
            self.stops[e] = range(1, len(chain) + 1)
            for i, trip in zip(self.stops[e], chain):
                arrive, dwell = trip[Data.END], trip[Data.DWELL]
                times = [t - 96 if t > 95 else t for t in range(arrive, arrive + dwell + 1)]
                self.zone[e, i] = trip[Data.DEST]
                self.loc_type[e, i] = trip[Data.LOC_TYPE]
                self.distance[e, i] = trip[Data.DISTANCE]
                self.depart[e, i] = trip[Data.START]
                self.arrive[e, i] = arrive
                self.has_charger[e, i] = int(trip[Data.DEST] in Data.STATIONS)
                self.parked[e, i] = times[:-1]
                self.soc_times[e, i] = times

        self.ev_stops = [(e, i) for e in self.evs for i in self.stops[e]]
        self.zones = sorted(set(self.zone.values()))
        self.loc_types = sorted(set(self.loc_type.values()))


def add_charging_model(mdl, fleet):
    """Add the charging variables and constraints of all EVs, and the zonal loads.

    Returns the charging load l[e,t], state of charge soc[e,t] and zonal load Load[n,t].
    """
    l, soc, L, Load = {}, {}, {}, {}

    max_load = mdl.addVar(lb=-GRB.INFINITY, name="maxLtot")
    for n in fleet.zones:
        for t in TIMES:
            Load[n, t] = mdl.addVar(lb=-GRB.INFINITY, name=f"Load_{n}_{t}")
            for m in fleet.loc_types:
                L[n, m, t] = mdl.addVar(lb=-GRB.INFINITY, name=f"L_{n}_{m}_{t}")

    for e, i in fleet.ev_stops:
        n, m = fleet.zone[e, i], fleet.loc_type[e, i]
        for t in fleet.parked[e, i]:
            l[e, t] = mdl.addVar(name=f"l_{e}_{t}_{m}_{n}")
        for t in fleet.soc_times[e, i]:
            soc[e, t] = mdl.addVar(name=f"soc_{e}_{t}")

    # Zonal loads and their peak
    mdl.addConstrs(
        (L[n, m, t] == gp.quicksum(
            l[e, t] for e, i in fleet.ev_stops
            if fleet.zone[e, i] == n and fleet.loc_type[e, i] == m and t in fleet.parked[e, i])
         for n in fleet.zones for m in fleet.loc_types for t in TIMES),
        name="load_by_type")
    mdl.addConstrs(
        (Load[n, t] == gp.quicksum(L[n, m, t] for m in fleet.loc_types)
         for n in fleet.zones for t in TIMES),
        name="zonal_load")
    mdl.addConstrs((Load[n, t] <= max_load for n in fleet.zones for t in TIMES), name="peak_load")

    # Each EV recharges exactly what it uses over the day
    mdl.addConstrs(
        (gp.quicksum(fleet.distance[e, i] * CONSUMPTION for i in fleet.stops[e])
         == gp.quicksum(l[e, t] for i in fleet.stops[e] for t in fleet.parked[e, i])
         for e in fleet.evs),
        name="energy_conservation")

    # State of charge while parked and while driving
    mdl.addConstrs(
        (soc[e, t_next] == soc[e, t] + l[e, t] / BATTERY_CAPACITY
         for e, i in fleet.ev_stops
         for t, t_next in zip(fleet.soc_times[e, i], fleet.soc_times[e, i][1:])),
        name="soc_charging")
    mdl.addConstrs(
        (soc[e, fleet.arrive[e, i]] == soc[e, fleet.depart[e, i]]
         - fleet.distance[e, i] * CONSUMPTION / BATTERY_CAPACITY
         for e, i in fleet.ev_stops),
        name="soc_driving")

    # Charger power and battery limits
    mdl.addConstrs(
        (l[e, t] <= fleet.has_charger[e, i] * MAX_CHARGE
         for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        name="max_charge")
    mdl.addConstrs(
        (l[e, t] >= -fleet.has_charger[e, i] * MAX_CHARGE
         for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        name="min_charge")
    mdl.addConstrs(
        (soc[e, t] >= SOC_MIN for e, i in fleet.ev_stops for t in fleet.soc_times[e, i]),
        name="soc_min")
    mdl.addConstrs(
        (soc[e, t] <= SOC_MAX for e, i in fleet.ev_stops for t in fleet.soc_times[e, i]),
        name="soc_max")

    return l, soc, Load, max_load


def solve(mdl, mip_gap):
    """Solve the model. Returns True if an optimal solution was found."""
    mdl.setParam("DualReductions", 0)   # tell infeasible and unbounded models apart
    mdl.setParam("BarConvTol", 2e-6)
    mdl.setParam("NonConvex", 2)        # allow bilinear constraints
    mdl.setParam("MIPGap", mip_gap)
    mdl.optimize()

    if mdl.Status == GRB.OPTIMAL:
        print(f"Optimal objective value: {mdl.ObjVal:.4f}")
        return True

    print(f"No optimal solution found (Gurobi status {mdl.Status}).")
    if mdl.Status == GRB.INFEASIBLE:
        mdl.computeIIS()
        print("Conflicting linear constraints:")
        for constr in mdl.getConstrs():
            if constr.IISConstr:
                print(f"  {constr.ConstrName}")
    return False


def save_table(rows, columns, name):
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{name}.csv"
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False)
    print(f"Saved {path}")


def save_solution(mdl, name):
    """Save the objective value and all nonzero variables."""
    rows = [("Objective Value", mdl.ObjVal)]
    rows += [(var.VarName, var.X) for var in mdl.getVars() if var.X != 0]
    save_table(rows, ["Variable Name", "Variable Value"], name)
