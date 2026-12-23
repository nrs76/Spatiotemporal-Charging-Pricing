"""Bilevel spatiotemporal pricing model for EV charging.

Upper level: set prices by zone and time to minimize the peak zonal charging load.
Lower level: each EV minimizes its charging and battery degradation cost.

The lower level is replaced by its KKT conditions, which gives a single-level
problem with bilinear complementarity constraints.
"""
import gurobipy as gp
from gurobipy import GRB

import common
from common import MAX_CHARGE, SOC_MAX, SOC_MIN, TIMES
from Data import load_chains

# Electricity price ($/kWh)
PRICE_AVG = 0.2
PRICE_MIN = 0.1
PRICE_MAX = 0.3

# Battery degradation cost
DEGRADATION_ENERGY = 0.001      # $/kWh
DEGRADATION_POWER = 0.000005    # $/kWh^2

COMPLEMENTARITY_TOL = 0
MIP_GAP = 0.005


def add_prices(mdl, fleet):
    """Add prices p[n,m,t] with a fixed daily average."""
    p = {(n, m, t): mdl.addVar(lb=-GRB.INFINITY, name=f"p_{n}_{m}_{t}")
         for n in fleet.zones for m in fleet.loc_types for t in TIMES}
    mdl.addConstrs(
        (gp.quicksum(p[n, m, t] for t in TIMES) == PRICE_AVG * len(TIMES)
         for n in fleet.zones for m in fleet.loc_types),
        name="price_avg")
    mdl.addConstrs((price >= PRICE_MIN for price in p.values()), name="price_min")
    mdl.addConstrs((price <= PRICE_MAX for price in p.values()), name="price_max")
    return p


def add_kkt_conditions(mdl, fleet, p, l, soc):
    """Require every EV's charging to be optimal for the given prices."""
    # Duals of equalities: energy conservation, SOC while charging, SOC while driving
    gamma1, gamma2, gamma3 = {}, {}, {}
    # Duals of inequalities: minimum and maximum charge, minimum and maximum SOC
    lambda1, lambda2, lambda3, lambda4 = {}, {}, {}, {}

    for e in fleet.evs:
        gamma1[e] = mdl.addVar(lb=-GRB.INFINITY, name=f"gamma1_{e}")
    for e, i in fleet.ev_stops:
        gamma3[e, i] = mdl.addVar(lb=-GRB.INFINITY, name=f"gamma3_{e}_{i}")
        for t in fleet.parked[e, i]:
            gamma2[e, t] = mdl.addVar(lb=-GRB.INFINITY, name=f"gamma2_{e}_{t}")
            lambda1[e, t] = mdl.addVar(name=f"lambda1_{e}_{t}")
            lambda2[e, t] = mdl.addVar(name=f"lambda2_{e}_{t}")
        for t in fleet.soc_times[e, i]:
            lambda3[e, t] = mdl.addVar(name=f"lambda3_{e}_{t}")
            lambda4[e, t] = mdl.addVar(name=f"lambda4_{e}_{t}")

    # Stationarity with respect to charging
    mdl.addConstrs(
        (p[fleet.zone[e, i], fleet.loc_type[e, i], t]
         + 2 * DEGRADATION_POWER * l[e, t] + DEGRADATION_ENERGY
         + gamma1[e] + gamma2[e, t] - lambda1[e, t] + lambda2[e, t] == 0
         for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        name="stationarity_charge")

    # Stationarity with respect to SOC at departure, at arrival and while parked
    mdl.addConstrs(
        (-gamma2[e, (fleet.depart[e, i] - 1) % len(TIMES)] + gamma3[e, i]
         - lambda3[e, fleet.depart[e, i]] + lambda4[e, fleet.depart[e, i]] == 0
         for e, i in fleet.ev_stops),
        name="stationarity_soc_depart")
    mdl.addConstrs(
        (gamma2[e, fleet.arrive[e, i]] - gamma3[e, i]
         - lambda3[e, fleet.arrive[e, i]] + lambda4[e, fleet.arrive[e, i]] == 0
         for e, i in fleet.ev_stops),
        name="stationarity_soc_arrive")
    mdl.addConstrs(
        (gamma2[e, t] - gamma2[e, t_prev] - lambda3[e, t] + lambda4[e, t] == 0
         for e, i in fleet.ev_stops
         for t_prev, t in zip(fleet.parked[e, i], fleet.parked[e, i][1:])),
        name="stationarity_soc_parked")

    # Complementary slackness
    mdl.addConstrs(
        (lambda1[e, t] * (l[e, t] + fleet.has_charger[e, i] * MAX_CHARGE) <= COMPLEMENTARITY_TOL
         for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        name="complementarity_min_charge")
    mdl.addConstrs(
        (lambda2[e, t] * (-l[e, t] + fleet.has_charger[e, i] * MAX_CHARGE) <= COMPLEMENTARITY_TOL
         for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        name="complementarity_max_charge")
    mdl.addConstrs(
        (lambda3[e, t] * (soc[e, t] - SOC_MIN) <= COMPLEMENTARITY_TOL
         for e, i in fleet.ev_stops for t in fleet.soc_times[e, i]),
        name="complementarity_soc_min")
    mdl.addConstrs(
        (lambda4[e, t] * (SOC_MAX - soc[e, t]) <= COMPLEMENTARITY_TOL
         for e, i in fleet.ev_stops for t in fleet.soc_times[e, i]),
        name="complementarity_soc_max")


def main():
    fleet = common.Fleet(load_chains())
    print(f"Bilevel pricing model with {len(fleet.evs)} EVs")

    mdl = gp.Model("bilevel_pricing")
    l, soc, load, max_load = common.add_charging_model(mdl, fleet)
    p = add_prices(mdl, fleet)
    add_kkt_conditions(mdl, fleet, p, l, soc)
    mdl.setObjective(max_load, GRB.MINIMIZE)

    if common.solve(mdl, MIP_GAP):
        common.save_solution(mdl, "bilevel_solution")
        common.save_table([(*key, var.X) for key, var in p.items()],
                          ["n", "m", "t", "p_value"], "bilevel_prices")
        common.save_table([(*key, var.X) for key, var in l.items()],
                          ["e", "t", "l_value"], "bilevel_ev_load")
        common.save_table([(*key, var.X) for key, var in load.items()],
                          ["n", "t", "L_value"], "bilevel_zonal_load")


if __name__ == "__main__":
    main()
