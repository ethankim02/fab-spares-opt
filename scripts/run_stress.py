"""Stress tests: plans made on the base assumptions, judged in a world that differs.

1. Supplier disruption: new-buy lead times x2.5 for one year (repairs unaffected).
   The disruption-hedged plan was designed after seeing this test (planning for x2,
   10% of the time), so the shocks below that were never used in any plan's design
   are the fair out-of-sample checks.
2. Out-of-sample shocks: a short, sharp disruption (x4 for six months), repair
   turnaround twice as long as planned, parts wearing out 30% faster than planned.
3. No slack after all: every tool group loses output from its first down tool.
4. Downtime cost misjudged by 2x in either direction.
"""
import time
from dataclasses import replace

import _common  # noqa: F401
import pandas as pd

from fabspares.catalog import Catalog
from fabspares.experiments import EVAL_SEEDS, EVAL_YEARS, RESULTS, evaluate, planners, policy_set
from fabspares.sim import SimConfig

t0 = time.time()
cat, an, anc = planners()
pols = policy_set(an, anc)
slow_repair = Catalog(cat.groups, [replace(p, repair_tat_days=p.repair_tat_days * 2) for p in cat.parts],
                      cat.holding_rate, cat.swap_cv)
no_slack = Catalog({k: replace(g, slack=0) for k, g in cat.groups.items()}, cat.parts, cat.holding_rate, cat.swap_cv)
worlds = {
    "Base case": (cat, SimConfig(years=EVAL_YEARS)),
    "Supplier disruption (new-buy lead x2.5 for 1 year)": (cat, SimConfig(years=EVAL_YEARS, disruption=(1.0, 2.0, 2.5))),
    "Short, sharp disruption (new-buy lead x4 for 6 months)": (cat, SimConfig(years=EVAL_YEARS, disruption=(1.0, 1.5, 4.0))),
    "Repair turnaround twice the plan's figure": (slow_repair, SimConfig(years=EVAL_YEARS)),
    "Parts wear out 30% faster than planned": (cat.scaled(life=0.7), SimConfig(years=EVAL_YEARS)),
    "No slack in any tool group": (no_slack, SimConfig(years=EVAL_YEARS)),
    "Downtime cost is half the plan's figure": (cat.scaled(cost=0.5), SimConfig(years=EVAL_YEARS)),
    "Downtime cost is twice the plan's figure": (cat.scaled(cost=2.0), SimConfig(years=EVAL_YEARS)),
}
rows = []
for wname, (truth, cfg) in worlds.items():
    for pname, st in pols.items():
        d = evaluate(truth, st, EVAL_SEEDS, cfg, label=pname)
        d["world"] = wname
        rows.append(d)
df = pd.concat(rows)
df.to_csv(RESULTS / "stress.csv", index=False)
print(df.groupby(["world", "policy"], sort=False)["total_cost"].mean().unstack().T.round(-3))
print(f"done in {time.time() - t0:.0f}s")
