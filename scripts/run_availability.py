"""Readiness view: share of time each tool group runs below the capacity it needs.

A group is short when more tools are down (in repair or waiting for a part) than
its slack. Computed with the calibrated model, whose line-down forecasts match the
simulator within 1-2% for these plans (results/summary.md, model check); the
numbers are model estimates, not simulated hours. The
number reported is P(tools down > slack) per group, the fab's equivalent of
"not mission capable" time.
"""
import json

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import RESULTS, planners

cat, an, anc = planners()
pols = json.loads((RESULTS / "policies.json").read_text())
keep = ["Fill rate 95%", "METRIC (every tool-hour costs)", "Slack-aware, Poisson", "Slack-aware, calibrated",
        "Slack-aware, calibrated, disruption-hedged"]
rows = []
for name in keep:
    st = pols[name]
    for g, grp in cat.groups.items():
        pmf = anc.group_down_pmf(g, st)
        p_short = float(pmf[grp.slack + 1:].sum())
        # same probability with unlimited spares: the floor set by hands-on swap time
        floor = anc.group_down_pmf(g, {k: 200 for k in st})
        rows.append({"policy": name, "group": g, "n_tools": grp.n_tools, "slack": grp.slack,
                     "share_of_time_short": p_short, "floor_share_short": float(floor[grp.slack + 1:].sum()),
                     "cost_per_hour": grp.cost_per_hour})
df = pd.DataFrame(rows)
df.to_csv(RESULTS / "availability.csv", index=False)
print(df.pivot(index="group", columns="policy", values="share_of_time_short").round(4).to_string())
