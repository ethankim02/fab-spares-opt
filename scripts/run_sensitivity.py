"""How the recommended plan (slack-aware, Poisson) and its saving move with downtime cost,
lead time and holding rate (simulated, same 200 runs as the benchmark).

The same-budget column re-allocates the fill-rate plan's own dollars with the calibrated
model, which spends a capped budget better.
"""
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.catalog import load_catalog
from fabspares.experiments import EVAL_SEEDS, RESULTS, calibrated_analytic, evaluate, mean_ci
from fabspares.metric import Analytic
from fabspares.optimize import fill_rate_policy, marginal_analysis

SEEDS = EVAL_SEEDS
t0 = time.time()
base = load_catalog()
rows = []
for kind, mults in (("downtime cost", [0.25, 0.5, 1.0, 2.0, 4.0]), ("lead time", [0.5, 1.0, 1.5, 2.0]),
                    ("holding rate", [0.10, 0.20, 0.30])):
    for m in mults:
        if kind == "downtime cost":
            cat = base.scaled(cost=m)
        elif kind == "lead time":
            cat = base.scaled(lead=m)
        else:
            cat = base.scaled(holding_rate=m)
        an = Analytic(cat)
        anc = calibrated_analytic(cat, seeds=range(1000, 1050))
        fill = fill_rate_policy(an, 0.95)
        rec = marginal_analysis(an, "slack").stock
        same = marginal_analysis(anc, "slack", budget=an.investment(fill)).stock
        a = evaluate(cat, fill, SEEDS, label="fill")
        b = evaluate(cat, rec, SEEDS, label="rec")
        c = evaluate(cat, same, SEEDS, label="same")
        mu, h = mean_ci((b["total_cost"] - a["total_cost"]).to_numpy())
        mu2, h2 = mean_ci((c["downtime_cost"] - a["downtime_cost"]).to_numpy())
        rows.append({"factor": kind, "multiplier": m, "fill95_investment": a["investment"].iloc[0],
                     "recommended_investment": b["investment"].iloc[0],
                     "fill95_total": a["total_cost"].mean(), "recommended_total": b["total_cost"].mean(),
                     "total_saving": -mu, "total_saving_ci": h,
                     "same_budget_downtime_saving": -mu2, "same_budget_downtime_saving_ci": h2})
        print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv(RESULTS / "sensitivity.csv", index=False)
print(f"done in {time.time() - t0:.0f}s")
