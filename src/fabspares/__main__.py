"""Command line: plan stock levels, check a plan in simulation, or write example history files.

    python -m fabspares plan [--work-orders WO.csv --purchase-orders PO.csv] [--budget 3e6]
                             [--pipeline poisson|calibrated] [--out plan.csv]
    python -m fabspares check plan.csv [--runs 100]
    python -m fabspares example-history data/example_history
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from .catalog import DATA_DIR, load_catalog
from .experiments import calibrated_analytic, evaluate
from .fit import fit_catalog, load_history
from .metric import Analytic
from .optimize import abc_policy, fill_rate_policy, marginal_analysis
from .sim import FabSim, SimConfig


def cmd_plan(a):
    cat = load_catalog(a.data)
    note = "item-master parameters"
    if a.work_orders:
        wo, po = load_history(a.work_orders, a.purchase_orders)
        cat, rep = fit_catalog(cat, wo, po)
        note = f"fitted from {len(wo)} work-order rows and {len(po)} purchase orders"
    # buy with the planner chosen; forecast with the calibrated model, which matches simulation
    anc = calibrated_analytic(cat, seeds=range(1000, 1000 + a.calibration_runs))
    planner = Analytic(cat) if a.pipeline == "poisson" else anc
    st = marginal_analysis(planner, "slack", budget=a.budget).stock
    rows = []
    for p in cat.parts:
        s = st[p.sku]
        rows.append({"sku": p.sku, "name": p.name, "spares": s, "unit_cost": p.unit_cost,
                     "fill_rate": round(anc.fill_rate(p.sku, s), 4),
                     "expected_tools_waiting": round(anc.ebo(p.sku, s), 5),
                     "failures_per_year": round(anc.demand_per_year(p.sku), 2)})
    df = pd.DataFrame(rows)
    ev = anc.evaluate(st)
    print(df.to_string(index=False))
    print(f"\nPlan ({note}; {a.pipeline} pipelines). Investment ${ev['investment']:,.0f}; forecast downtime "
          f"cost (calibrated model) ${ev['downtime_cost']:,.0f}/yr; holding ${ev['holding_cost']:,.0f}/yr.")
    if a.out:
        df.to_csv(a.out, index=False)
        print(f"wrote {a.out}")


def cmd_check(a):
    cat = load_catalog(a.data)
    plan = pd.read_csv(a.plan)
    st = dict(zip(plan["sku"], plan["spares"].astype(int)))
    an = Analytic(cat)
    ref = {"Fill rate 95%": fill_rate_policy(an, 0.95), "Criticality 99/90": abc_policy(an), "Your plan": st}
    out = []
    for name, s in ref.items():
        d = evaluate(cat, s, range(a.runs), label=name)
        out.append({"policy": name, "investment": d["investment"].iloc[0], "downtime_cost": d["downtime_cost"].mean(),
                    "total_cost": d["total_cost"].mean(), "tool_hours_waiting": d["waiting_tool_hours"].mean()})
    print(pd.DataFrame(out).round(0).to_string(index=False))


def cmd_example(a):
    """Write a 3-year simulated CMMS/ERP export in the documented schema (timestamps, not hours)."""
    cat = load_catalog(a.data)
    sim = FabSim(cat, abc_policy(Analytic(cat)), a.seed, SimConfig(years=3, warmup_years=0, record=True))
    sim.run()
    out = Path(a.folder)
    out.mkdir(parents=True, exist_ok=True)
    t0 = pd.Timestamp("2023-01-01", tz="UTC")
    to_ts = lambda h: (t0 + pd.to_timedelta(h, unit="h")).dt.strftime("%Y-%m-%dT%H:%M")  # noqa: E731
    wo = pd.DataFrame(sim.work_orders)
    wo["failed_at"] = to_ts(wo["failed_at_h"]).where(wo["censored"] == 0, "")
    wo["installed_at"] = to_ts(wo["installed_at_h"])
    wo = wo[["tool_id", "group", "sku", "installed_at", "failed_at", "run_hours", "run_hours_at_log_start", "censored"]]
    wo["run_hours"] = wo["run_hours"].round(1)
    wo["run_hours_at_log_start"] = wo["run_hours_at_log_start"].round(1)
    po = pd.DataFrame(sim.purchase_orders)
    po["ordered_at"] = to_ts(po["ordered_at_h"])
    po["received_at"] = to_ts(po["received_at_h"])
    po[["order_id", "sku", "type", "ordered_at", "received_at"]].to_csv(out / "purchase_orders.csv", index=False)
    wo.to_csv(out / "work_orders.csv", index=False)
    print(f"wrote {len(wo)} work-order rows and {len(po)} purchase orders to {out}/ (simulated, seed {a.seed})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fabspares")
    ap.add_argument("--data", default=str(DATA_DIR), help="folder with tool_groups.csv, parts.csv, usage.csv")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="recommend spares per part")
    p.add_argument("--work-orders")
    p.add_argument("--purchase-orders")
    p.add_argument("--budget", type=float)
    p.add_argument("--pipeline", choices=["poisson", "calibrated"], default="poisson",
                   help="poisson (default) keeps a buffer that pays off in supply and repair shocks; calibrated "
                        "is about 1%% cheaper in normal supply and allocates a tight --budget better")
    p.add_argument("--calibration-runs", type=int, default=50)
    p.add_argument("--out")
    p.set_defaults(func=cmd_plan)
    c = sub.add_parser("check", help="simulate a plan against the rule-of-thumb policies")
    c.add_argument("plan")
    c.add_argument("--runs", type=int, default=100)
    c.set_defaults(func=cmd_check)
    e = sub.add_parser("example-history", help="write simulated work-order and purchase-order CSVs")
    e.add_argument("folder")
    e.add_argument("--seed", type=int, default=7)
    e.set_defaults(func=cmd_example)
    a = ap.parse_args(argv)
    if a.cmd == "plan" and bool(a.work_orders) != bool(a.purchase_orders):
        ap.error("--work-orders and --purchase-orders go together")
    a.func(a)


if __name__ == "__main__":
    main()
