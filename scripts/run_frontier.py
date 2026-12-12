"""Investment vs downtime: the system approach's efficient frontier against the item approach.

The analytic frontier comes from marginal analysis; selected points are then
checked in simulation, so the plotted 'simulated' curve is not the planner's
own forecast.
"""
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import RESULTS, evaluate, planners
from fabspares.optimize import fill_rate_policy, marginal_analysis

SIM_SEEDS = range(0, 60)
LEVELS = [1.0e6, 1.5e6, 2.0e6, 2.5e6, 3.0e6, 3.5e6, 4.0e6, 5.0e6]

t0 = time.time()
cat, an, anc = planners()
curves, sims = [], []
for label, model, kind in [("METRIC (every tool-hour costs)", an, "linear"),
                           ("Slack-aware, Poisson", an, "slack"),
                           ("Slack-aware, calibrated", anc, "slack")]:
    res = marginal_analysis(model, kind, extend_to=max(LEVELS))
    fr = pd.DataFrame(res.frontier)
    stock = {k: 0 for k in model.models}
    snaps = []
    for row in res.frontier[1:]:
        stock[row["sku"]] += 1
        snaps.append(dict(stock))
    # report every frontier point on the calibrated (most accurate) analytic model too
    fr["downtime_calibrated_model"] = [anc.evaluate({k: 0 for k in model.models})["downtime_cost"]] + \
        [anc.evaluate(s)["downtime_cost"] for s in snaps]
    fr["planner"] = label
    curves.append(fr)
    for lev in LEVELS:
        idx = max(i for i, r in enumerate(res.frontier[1:]) if r["investment"] <= lev)
        d = evaluate(cat, snaps[idx], SIM_SEEDS, label=label)
        d["level"] = lev
        sims.append(d)
for tgt in [0.80, 0.85, 0.90, 0.95, 0.98, 0.99, 0.995]:
    st = fill_rate_policy(an, tgt)
    d = evaluate(cat, st, SIM_SEEDS, label="Fill rate (item approach)")
    d["level"] = tgt
    sims.append(d)
pd.concat(curves).to_csv(RESULTS / "frontier_analytic.csv", index=False)
sim = pd.concat(sims)
sim.groupby(["policy", "level"]).agg(investment=("investment", "first"), downtime_cost=("downtime_cost", "mean"),
                                     total_cost=("total_cost", "mean"), runs=("seed", "count"),
                                     downtime_sd=("downtime_cost", "std")).reset_index() \
    .to_csv(RESULTS / "frontier_sim.csv", index=False)
print(f"done in {time.time() - t0:.0f}s")
