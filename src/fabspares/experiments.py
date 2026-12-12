"""Shared pieces of the experiment scripts: planners, the policy set, and evaluation."""
from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .calibrate import measured_pipelines, two_moment
from .catalog import Catalog, load_catalog
from .metric import Analytic, ScenarioAnalytic
from .optimize import abc_policy, fill_rate_policy, marginal_analysis
from .sim import SimConfig, simulate

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"

CALIBRATION_SEEDS = range(1000, 1100)   # 100 runs x 20 years = 2,000 simulated fab-years
CALIBRATION_YEARS = 20.0
EVAL_SEEDS = range(0, 200)              # 200 runs x 5 years, after a 2-year warm-up
EVAL_YEARS = 5.0

# planning assumption for the hedged variant: new-buy lead times double, 10% of the time
# (added after the stress test exposed the calibrated plan; judged on shocks not used in its design)
DISRUPTION_WEIGHT = 0.10
DISRUPTION_LEAD_MULT = 2.0

# The plan to buy: slack-aware with Poisson pipelines. In normal supply the calibrated
# plans cost about $20-35k a year less; in the supply and repair shocks tested, the Poisson
# plan's extra wear-out stock is worth $0.1-6M a year more (README section 6). The calibrated
# model is used to forecast cost and to allocate a capped budget.
RECOMMENDED = "Slack-aware, Poisson"
BASELINE = "Fill rate 95%"
POLICY_ORDER = [
    "Fill rate 95%",
    "Criticality 99/90",
    "METRIC (every tool-hour costs)",
    "Slack-aware, Poisson",
    "Slack-aware, calibrated",
    "Slack-aware, calibrated, disruption-hedged",
    "Slack-aware, calibrated, same $ as fill rate 95%",
]


def _cache_key(cat: Catalog, seeds, years) -> str:
    h = hashlib.sha1()
    h.update(repr((cat.groups, cat.parts, cat.swap_cv, list(seeds), years)).encode())
    for f in ("sim.py", "calibrate.py", "catalog.py"):
        h.update((Path(__file__).parent / f).read_bytes())
    return h.hexdigest()[:16]


def calibrated_analytic(cat: Catalog, seeds=CALIBRATION_SEEDS, years=CALIBRATION_YEARS,
                        cache: bool = True) -> Analytic:
    """Analytic model whose pipelines come from simulation (two-moment smoothed).

    The measured pipelines are cached under results/cache/ keyed by the catalog,
    the seeds and the simulator source, so a stale cache is never used.
    """
    path = RESULTS / "cache" / f"pipelines_{_cache_key(cat, seeds, years)}.npz"
    if cache and path.exists():
        z = np.load(path)
        pipes = {k: z[k] for k in z.files}
    else:
        pipes = measured_pipelines(cat, seeds, years)
        if cache:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(path, **pipes)
    return Analytic(cat, pipelines={k: two_moment(v) for k, v in pipes.items()})


def planners(cat: Catalog | None = None):
    cat = cat or load_catalog()
    return cat, Analytic(cat), calibrated_analytic(cat)


def hedged_analytic(anc: Analytic, weight: float = DISRUPTION_WEIGHT, mult: float = DISRUPTION_LEAD_MULT,
                    seeds=CALIBRATION_SEEDS, years=CALIBRATION_YEARS) -> ScenarioAnalytic:
    """Expected cost over normal supply and a supplier disruption (new-buy lead times x `mult`)."""
    disrupted = calibrated_analytic(anc.cat.scaled(new_buy_lead=mult), seeds, years)
    return ScenarioAnalytic([(1.0 - weight, anc), (weight, disrupted)])


def policy_set(an: Analytic, anc: Analytic) -> dict[str, dict[str, int]]:
    fill = fill_rate_policy(an, 0.95)
    budget = an.investment(fill)
    return {
        "Fill rate 95%": fill,
        "Criticality 99/90": abc_policy(an),
        "METRIC (every tool-hour costs)": marginal_analysis(an, "linear").stock,
        "Slack-aware, Poisson": marginal_analysis(an, "slack").stock,
        "Slack-aware, calibrated": marginal_analysis(anc, "slack").stock,
        "Slack-aware, calibrated, disruption-hedged": marginal_analysis(hedged_analytic(anc), "slack").stock,
        "Slack-aware, calibrated, same $ as fill rate 95%": marginal_analysis(anc, "slack", budget=budget).stock,
    }


def evaluate(cat: Catalog, stock: dict[str, int], seeds=EVAL_SEEDS, cfg: SimConfig | None = None,
             label: str = "") -> pd.DataFrame:
    cfg = cfg or SimConfig(years=EVAL_YEARS)
    inv = sum(cat.part(k).unit_cost * s for k, s in stock.items())
    rows = []
    for seed in seeds:
        r = simulate(cat, stock, seed, cfg)
        hold = cat.holding_rate * inv
        rows.append({
            "policy": label, "seed": seed, "investment": inv, "holding_cost": hold,
            "downtime_cost": r.downtime_cost, "expedite_cost": r.expedite_cost,
            "total_cost": hold + r.downtime_cost + r.expedite_cost,
            "waiting_tool_hours": r.waiting_tool_hours, "repair_tool_hours": r.repair_tool_hours,
            "fill_rate": r.fill_rate, "expedites": r.expedites,
            "p95_wait_h": float(np.percentile(r.waits_h, 95)) if r.waits_h else 0.0,
            "max_wait_h": r.max_wait_h,
            **{f"cost_{g}": v for g, v in r.group_cost.items()},
        })
    return pd.DataFrame(rows)


def mean_ci(x: np.ndarray, level: float = 0.95) -> tuple[float, float]:
    x = np.asarray(x, float)
    if len(x) < 2:
        return float(x.mean()), float("nan")
    h = stats.t.ppf(0.5 + level / 2, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return float(x.mean()), float(h)


def paired_summary(df: pd.DataFrame, baseline: str, metrics=("total_cost", "downtime_cost")) -> pd.DataFrame:
    """Mean of each metric per policy, and the paired difference to `baseline` with a 95% CI.

    Policies share seeds (common random numbers), so the difference is taken seed by seed.
    """
    base = df[df["policy"] == baseline].set_index("seed")
    rows = []
    for pol, d in df.groupby("policy", sort=False):
        d = d.set_index("seed")
        row = {"policy": pol, "runs": len(d), "investment": d["investment"].iloc[0]}
        for m in df.columns:
            if m in ("policy", "seed"):
                continue
            row[m] = d[m].mean()
        for m in metrics:
            diff = (d[m] - base.loc[d.index, m]).to_numpy()
            mu, h = mean_ci(diff)
            row[f"{m}_vs_base"] = mu
            row[f"{m}_vs_base_ci"] = h
            row[f"{m}_vs_base_wins"] = float(np.mean(diff < 0))
        rows.append(row)
    return pd.DataFrame(rows)


def stock_table(cat: Catalog, policies: dict[str, dict[str, int]]) -> pd.DataFrame:
    rows = []
    for p in cat.parts:
        row = {"sku": p.sku, "name": p.name, "unit_cost": p.unit_cost,
               "groups": "+".join(p.usage), "critical": cat.is_critical(p)}
        for name, st in policies.items():
            row[name] = st[p.sku]
        rows.append(row)
    return pd.DataFrame(rows)


def config_dict(cfg: SimConfig) -> dict:
    return asdict(cfg)
