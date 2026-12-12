"""Does the calibrated plan's fragility come only from one consumable?

The edge ring (ETCH-RING) is a consumable that a fab would replace on a PM
schedule and buy through MRP, not plan as a run-to-failure spare. Here every
slack-aware plan keeps the same number of rings (the Poisson plan's 16), and the
shocks are re-run. If the calibrated plan still loses in a shock, its fragility
is not just an artifact of how the ring is modeled.
"""
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import EVAL_SEEDS, EVAL_YEARS, RESULTS, evaluate, planners, policy_set
from fabspares.sim import SimConfig

RING = "ETCH-RING"
t0 = time.time()
cat, an, anc = planners()
pols = policy_set(an, anc)
keep = ["Slack-aware, Poisson", "Slack-aware, calibrated", "Slack-aware, calibrated, disruption-hedged"]
ring = pols["Slack-aware, Poisson"][RING]
worlds = {
    "Base case": SimConfig(years=EVAL_YEARS),
    "Supplier disruption (new-buy lead x2.5 for 1 year)": SimConfig(years=EVAL_YEARS, disruption=(1.0, 2.0, 2.5)),
    "Short, sharp disruption (new-buy lead x4 for 6 months)": SimConfig(years=EVAL_YEARS, disruption=(1.0, 1.5, 4.0)),
}
rows = []
for wname, cfg in worlds.items():
    for pname in keep:
        st = dict(pols[pname])
        st[RING] = ring
        d = evaluate(cat, st, EVAL_SEEDS, cfg, label=pname)
        d["world"] = wname
        d["ring_stock"] = ring
        rows.append(d)
df = pd.concat(rows)
df.to_csv(RESULTS / "stress_consumables.csv", index=False)
print(df.groupby(["world", "policy"], sort=False)["total_cost"].mean().unstack().round(-3))
print(f"done in {time.time() - t0:.0f}s")
