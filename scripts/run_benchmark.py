"""Main benchmark: seven stocking policies, 200 simulated 5-year runs each (common random numbers)."""
import json
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import (BASELINE, EVAL_SEEDS, POLICY_ORDER, RESULTS, evaluate, paired_summary,
                                   planners, policy_set, stock_table)

t0 = time.time()
cat, an, anc = planners()
pols = policy_set(an, anc)
ample = {p.sku: 60 for p in cat.parts}
frames = [evaluate(cat, st, EVAL_SEEDS, label=name) for name, st in pols.items()]
frames.append(evaluate(cat, ample, EVAL_SEEDS, label="Ample stock (reference)"))
df = pd.concat(frames, ignore_index=True)
df.to_csv(RESULTS / "benchmark.csv", index=False)
summ = paired_summary(df, BASELINE)
# what the planner's model predicted for each policy (calibrated analytic)
pred = {name: anc.evaluate(st)["downtime_cost"] for name, st in pols.items()}
pred_poisson = {name: an.evaluate(st)["downtime_cost"] for name, st in pols.items()}
summ["predicted_downtime_calibrated"] = summ["policy"].map(pred)
summ["predicted_downtime_poisson"] = summ["policy"].map(pred_poisson)
summ.to_csv(RESULTS / "benchmark_summary.csv", index=False)
stock_table(cat, pols).to_csv(RESULTS / "stock_levels.csv", index=False)
with open(RESULTS / "policies.json", "w") as f:
    json.dump(pols, f, indent=1)
print(summ[["policy", "investment", "downtime_cost", "total_cost", "total_cost_vs_base", "total_cost_vs_base_ci",
            "waiting_tool_hours", "fill_rate"]].to_string())
print(f"done in {time.time() - t0:.0f}s; order check: {all(p in POLICY_ORDER for p in pols)}")
