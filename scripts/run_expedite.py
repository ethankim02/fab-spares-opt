"""Expedite decisions on top of a stocking policy: never, always, or when the downtime saved beats the premium."""
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import BASELINE, EVAL_SEEDS, EVAL_YEARS, RECOMMENDED, RESULTS, evaluate, planners, policy_set
from fabspares.optimize import marginal_analysis
from fabspares.sim import SimConfig

t0 = time.time()
cat, an, anc = planners()
pols = policy_set(an, anc)
rec_inv = anc.investment(pols[RECOMMENDED])
# a tight budget is where the calibrated model allocates better (frontier), so the lean plan uses it
lean = marginal_analysis(anc, "slack", budget=0.6 * rec_inv).stock
stocks = {BASELINE: pols[BASELINE], RECOMMENDED: pols[RECOMMENDED], "Lean (60% of the recommended $)": lean}
rows = []
for sname, st in stocks.items():
    for mode in ("none", "always", "cost"):
        d = evaluate(cat, st, EVAL_SEEDS, SimConfig(years=EVAL_YEARS, expedite=mode), label=sname)
        d["expedite_mode"] = mode
        rows.append(d)
df = pd.concat(rows)
df.to_csv(RESULTS / "expedite.csv", index=False)
print(df.groupby(["policy", "expedite_mode"])[["total_cost", "downtime_cost", "expedite_cost", "expedites"]].mean())
print(f"done in {time.time() - t0:.0f}s")
