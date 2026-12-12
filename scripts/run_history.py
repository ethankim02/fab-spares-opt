"""Plan from history instead of from known truth.

For each of 10 independent 3-year maintenance histories (work orders and
purchase orders logged by the simulator under the criticality policy), fit
lives and lead times, plan, and judge the plan in the true fab. The oracle plan
uses the true parameters (one unhedged, one hedged, so each fitted plan has a
like-for-like comparison). This measures what estimation error costs.
"""
import time

import _common  # noqa: F401
import pandas as pd

from fabspares.experiments import RESULTS, calibrated_analytic, evaluate, hedged_analytic, planners
from fabspares.fit import fit_catalog
from fabspares.metric import Analytic
from fabspares.optimize import abc_policy, marginal_analysis
from fabspares.sim import FabSim, SimConfig

HISTORY_SEEDS = range(3000, 3010)
HISTORY_YEARS = 3.0
EVAL = range(0, 100)

t0 = time.time()
cat, an, anc = planners()
oracle = marginal_analysis(anc, "slack").stock
current = abc_policy(an)
rows, fits = [], []
base = evaluate(cat, oracle, EVAL, label="Oracle (true parameters)")
base["history_seed"] = -1
rows.append(base)
# the fair comparison for the hedged fitted plan is the hedged plan made with the true values
oracle_h = marginal_analysis(hedged_analytic(anc, seeds=range(1000, 1040)), "slack").stock
base_h = evaluate(cat, oracle_h, EVAL, label="Oracle, disruption-hedged (true parameters)")
base_h["history_seed"] = -2
rows.append(base_h)
for h in HISTORY_SEEDS:
    sim = FabSim(cat, current, h, SimConfig(years=HISTORY_YEARS, warmup_years=0.0, record=True))
    sim.run()
    wo, po = pd.DataFrame(sim.work_orders), pd.DataFrame(sim.purchase_orders)
    est_w, rep = fit_catalog(cat, wo, po, "weibull")
    est_e, _ = fit_catalog(cat, wo, po, "exponential")
    rep["history_seed"] = h
    fits.append(rep)
    cal = calibrated_analytic(est_w, seeds=range(1000, 1040))
    plans = {
        "Weibull fit, calibrated": marginal_analysis(cal, "slack").stock,
        "Weibull fit, calibrated, disruption-hedged": marginal_analysis(
            hedged_analytic(cal, seeds=range(1000, 1040)), "slack").stock,
        "Weibull fit, Poisson": marginal_analysis(Analytic(est_w), "slack").stock,
        "MTBF only (exponential), Poisson": marginal_analysis(Analytic(est_e), "slack").stock,
    }
    for name, st in plans.items():
        d = evaluate(cat, st, EVAL, label=name)
        d["history_seed"] = h
        rows.append(d)
    print(h, f"{time.time() - t0:.0f}s", flush=True)
df = pd.concat(rows)
df.to_csv(RESULTS / "history.csv", index=False)
pd.concat(fits).to_csv(RESULTS / "history_fit.csv", index=False)
print(df.groupby("policy")[["investment", "total_cost"]].mean())
print(f"done in {time.time() - t0:.0f}s")
