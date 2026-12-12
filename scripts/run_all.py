"""Every number and figure in the README: policy comparison, sensitivity, figures.

    python scripts/run_all.py            # 500 replications (README numbers)
    python scripts/run_all.py --reps 20  # quick smoke run, writes results/quick_*
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd

from fabspares.analysis import Scenario, compare_policies, paired_ci, robust_analysis, sensitivity
from fabspares.config import ROOT, load_config, with_overrides
from fabspares.data import load_labels
from fabspares.reliability import dispersion_index, excursions

SETTINGS = [
    # (group, config key, value)  -- one assumption changed at a time
    ("A2 share of excursions that use a part", "mapping__p_replace", 0.25),
    ("A2 share of excursions that use a part", "mapping__p_replace", 0.75),
    ("A2 share of excursions that use a part", "mapping__p_replace", 1.0),
    ("A1 merge window (h)", "mapping__merge_window_h", 0),
    ("A1 merge window (h)", "mapping__merge_window_h", 1),
    ("A1 merge window (h)", "mapping__merge_window_h", 12),
    ("A1 merge window (h)", "mapping__merge_window_h", 24),
    ("A3 family attribution", "mapping__attribution", "uniform"),
    ("Demand process", "demand__model", "poisson"),
    ("Lead time median (days)", "leadtime__median_days", 7),
    ("Lead time median (days)", "leadtime__median_days", 28),
    ("Lead time CV", "leadtime__cv", 0.25),
    ("Lead time CV", "leadtime__cv", 1.0),
    ("Line-down cost ($/h)", "costs__line_down_per_hour", 1000),
    ("Line-down cost ($/h)", "costs__line_down_per_hour", 20000),
    ("Holding rate (/yr)", "costs__holding_rate_per_year", 0.15),
    ("Holding rate (/yr)", "costs__holding_rate_per_year", 0.35),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=None)
    ap.add_argument("--skip-sensitivity", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    prefix = ""
    if args.reps:
        cfg = with_overrides(cfg, simulation__replications=args.reps)
        prefix = "quick_"
    res = ROOT / "results"
    res.mkdir(exist_ok=True)
    t0 = time.time()

    scn = Scenario.from_config(cfg)
    labels = load_labels(cfg["data"]["raw_dir"])
    exc = excursions(labels, cfg["mapping"]["merge_window_h"])
    log = scn.log
    summary = dict(
        lots=int(len(labels)), fail_lots=int(labels["fail"].sum()),
        first=str(labels["ts"].min()), last=str(labels["ts"].max()), days=log.n_days,
        excursions=int(len(exc)), excursions_per_family=np.bincount(log.family, minlength=log.n_families).tolist(),
        dispersion_daily_excursions=dispersion_index(log.daily_counts()),
        dispersion_daily_fail_lots=dispersion_index(
            labels.set_index("ts")["fail"].resample("D").sum().to_numpy()),
        replacements_per_year=[scn.demand.rate_per_day(f) * 365 for f in range(log.n_families)],
        mean_leadtime_days=scn.leadtime.mean_days(),
        replications=cfg["simulation"]["replications"],
    )

    per_rep, curves, chosen = compare_policies(scn)
    per_rep.to_csv(res / f"{prefix}policy_reps.csv", index=False)
    curves.drop(columns="policy").to_csv(res / f"{prefix}base_stock_curves.csv", index=False)

    # policy table: mean over TEST reps, summed over families (paired by rep)
    tot = per_rep.groupby(["policy", "rep"])[["holding", "ordering", "downtime", "total", "wait_days"]].sum()
    fills = per_rep.groupby(["policy", "rep"]).apply(
        lambda g: 1 - g["n_stockouts"].sum() / max(g["n_demands"].sum(), 1), include_groups=False)
    tot["fill_rate"] = fills
    ref = tot.xs("Cost-optimal base stock", level="policy")["total"]
    rows = []
    for pol, g in tot.groupby(level="policy"):
        g = g.droplevel("policy")
        d, hw = paired_ci((g["total"] - ref).to_numpy())
        params = "; ".join(per_rep[(per_rep.policy == pol) & (per_rep.rep == 0)]
                           .sort_values("family")["params"])
        rows.append(dict(policy=pol, params=params, **g.mean().to_dict(),
                         vs_best_base_stock=d, vs_best_base_stock_hw=hw))
    table = pd.DataFrame(rows).sort_values("total")
    table.to_csv(res / f"{prefix}policy_comparison.csv", index=False)
    print(table.to_string())

    if not args.skip_sensitivity:
        base_pols = {f: chosen[(f, "Cost-optimal base stock")] for f in range(log.n_families)}
        base_rows = sensitivity(cfg, [("Base case", "mapping__p_replace", cfg["mapping"]["p_replace"])],
                                base_pols, with_overrides)
        sens = pd.concat([base_rows, sensitivity(cfg, SETTINGS, base_pols, with_overrides)],
                         ignore_index=True)
        sens.to_csv(res / f"{prefix}sensitivity.csv", index=False)

        # robust choices: smallest worst-case regret over the data-mapping
        # assumptions A1-A3 (picked on TUNE, scored on TEST); regret is measured
        # against the best (s,S) policy under each assumption
        mapping = [x for x in SETTINGS if x[1].startswith("mapping__")]
        fixed = {"base-case optimal base stock": base_pols,
                 "base-case optimal (s,S)": {f: chosen[(f, "Cost-optimal (s,S)")] for f in range(log.n_families)}}
        robust, rob = robust_analysis(cfg, mapping, with_overrides, fixed)
        rob.to_csv(res / f"{prefix}robust.csv", index=False)
        summary["robust"] = {k: [v[f].name for f in range(log.n_families)] for k, v in robust.items()}
        print(rob.groupby(["policy"], sort=False)["regret"].agg(["max", "mean"]).to_string())
        print(rob.pivot_table(index=["group", "value"], columns="policy", values="regret",
                              aggfunc="sum", sort=False).round(0).to_string())

    summary["runtime_s"] = round(time.time() - t0, 1)
    (res / f"{prefix}summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
