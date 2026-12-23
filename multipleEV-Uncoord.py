"""Uncoordinated charging baseline.

There are no prices. EVs charge as early as possible, which is modeled by
maximizing the total state of charge while parked.
"""
import gurobipy as gp
from gurobipy import GRB

import common
from Data import load_chains

MIP_GAP = 0.01


def main():
    fleet = common.Fleet(load_chains())
    print(f"Uncoordinated charging model with {len(fleet.evs)} EVs")

    mdl = gp.Model("uncoordinated_charging")
    _, soc, load, _ = common.add_charging_model(mdl, fleet)
    mdl.setObjective(
        gp.quicksum(soc[e, t] for e, i in fleet.ev_stops for t in fleet.parked[e, i]),
        GRB.MAXIMIZE)

    if common.solve(mdl, MIP_GAP):
        common.save_solution(mdl, "uncoordinated_solution")
        common.save_table([(*key, var.X) for key, var in load.items()],
                          ["n", "t", "L_value"], "uncoordinated_zonal_load")


if __name__ == "__main__":
    main()
