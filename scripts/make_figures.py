"""Figures for the README, from results/*.csv and the SECOM labels."""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from fabspares.analysis import Scenario
from fabspares.config import ROOT, load_config
from fabspares.data import load_labels

RES, FIG = ROOT / "results", ROOT / "docs" / "figures"
FAM = ["#257de0", "#f47230", "#00b894"]       # categorical slots 1-3, fixed order
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "legend.frameon": False, "savefig.dpi": 160, "savefig.bbox": "tight",
})


def demand_timeline(cfg):
    labels = load_labels(cfg["data"]["raw_dir"])
    log = Scenario.from_config(cfg).log
    t0 = labels["ts"].min().normalize()
    days = pd.date_range(t0, periods=log.n_days, freq="D")
    fails = labels.set_index("ts")["fail"].resample("D").sum().reindex(days, fill_value=0)
    lots = labels.set_index("ts")["fail"].resample("D").size().reindex(days, fill_value=0)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 5.2), sharex=True,
                                 gridspec_kw=dict(height_ratios=[1, 1], hspace=0.25))
    a1.bar(days, lots, width=0.8, color="#c9c9c9", label="lots tested")
    a1.bar(days, fails, width=0.8, color=INK2, label="lots failed")
    a1.set_ylabel("lots per day")
    a1.legend(loc="upper right", ncol=2)
    a1.set_title("SECOM: 1,567 lots, 104 yield fails, 19 Jul - 17 Oct 2008", loc="left", color=INK)
    bottom = np.zeros(log.n_days)
    for f in range(log.n_families):
        c = log.daily_counts(f)
        a2.bar(days, c, bottom=bottom, width=0.8, color=FAM[f], edgecolor="white", linewidth=0.6,
               label=f"F{f + 1} ({c.sum()})")
        bottom += c
    a2.set_ylabel("excursions per day")
    a2.legend(loc="upper right", ncol=3, title=None)
    a2.set_title(f"After merging fails < {cfg['mapping']['merge_window_h']} h apart: "
                 f"{len(log.day)} excursions, charged to part families F1-F3 (assumptions A1, A3)",
                 loc="left", color=INK)
    a2.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    fig.savefig(FIG / "demand_events.png")
    plt.close(fig)


def cost_curves(cfg):
    cur = pd.read_csv(RES / "base_stock_curves.csv")
    cur["S"] = cur["name"].str.extract(r"S=(\d+)").astype(int)
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for f, ax in enumerate(axes):
        c = cur[cur.family == f].sort_values("S")
        ax.plot(c.S, c.holding + c.ordering, color=INK2, lw=2, ls="--", label="holding + ordering")
        ax.plot(c.S, c.downtime.clip(lower=1), color=INK2, lw=2, ls=":", label="line-down")
        ax.plot(c.S, c.total, color=FAM[f], lw=2, label="total")
        b = c.loc[c.total.idxmin()]
        ax.plot(b.S, b.total, "o", ms=8, color=FAM[f], mec="white", mew=2)
        ax.annotate(f"S* = {b.S}\n${b.total / 1e3:,.0f}k/yr", (b.S, b.total), xytext=(6, 14),
                    textcoords="offset points", color=INK, fontsize=9)
        ax.set_yscale("log")
        ax.set_ylim(1e3, 1e9)
        ax.set_xlabel("base-stock level S (units)")
        part = cfg["costs"]["part_cost"][f]
        ax.set_title(f"F{f + 1}: ${part / 1e3:.0f}k part", loc="left", color=INK)
    axes[0].set_ylabel("expected cost, $ per year (log)")
    axes[0].legend(loc="upper right", fontsize=8.5)
    fig.savefig(FIG / "cost_curves.png")
    plt.close(fig)


def policy_comparison():
    t = pd.read_csv(RES / "policy_comparison.csv").sort_values("total", ascending=False)
    fig, ax = plt.subplots(figsize=(9.5, 3.6))
    y = np.arange(len(t))
    best = t.policy.eq("Cost-optimal base stock")
    ax.barh(y, t.total, height=0.6, color=np.where(best, FAM[0], "#9c9c9c"))
    for yi, (_, r) in zip(y, t.iterrows()):
        ax.text(r.total * 1.15, yi, f"${r.total / 1e3:,.0f}k  (fill {r.fill_rate:.2%})",
                va="center", fontsize=9, color=INK)
    ax.set_yticks(y, t.policy)
    ax.set_xscale("log")
    ax.set_xlim(3e4, 3e9)
    ax.set_xlabel("expected cost over three part families, $ per year (log scale)")
    ax.grid(axis="y", visible=False)
    ax.set_title("Policies tuned on 500 replications, scored on 500 independent ones", loc="left", color=INK)
    fig.savefig(FIG / "policy_comparison.png")
    plt.close(fig)


def sensitivity_plot():
    s = pd.read_csv(RES / "sensitivity.csv")
    s["label"] = s.apply(lambda r: "Base case" if r.group == "Base case"
                         else f"{r.group} = {r.value}", axis=1)
    order = list(dict.fromkeys(s.label))
    reg = s.groupby("label", sort=False).agg(regret=("regret", "sum"),
                                             hw=("regret_hw", lambda h: np.sqrt((h ** 2).sum())))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 6.4), sharey=True,
                                 gridspec_kw=dict(width_ratios=[1, 1.2], wspace=0.05))
    y = {lab: i for i, lab in enumerate(order[::-1])}
    for f, off in zip(range(3), (-0.2, 0, 0.2)):
        d = s[s.family == f]
        a1.plot(d.S_opt, [y[l] + off for l in d.label], "o", ms=7, color=FAM[f], mec="white",
                mew=1.5, label=f"F{f + 1}")
    base = s[s.group == "Base case"]
    for f in range(3):
        a1.axvline(base[base.family == f].S_opt.iloc[0], color=FAM[f], lw=1, alpha=0.35)
    a1.set_yticks(list(y.values()), list(y.keys()))
    a1.set_xlabel("re-optimized base-stock level S*")
    a1.legend(loc="lower left", bbox_to_anchor=(0, 1.04), ncol=3, borderaxespad=0)
    a1.set_title("Best stock level under each assumption", loc="left", color=INK, pad=24)
    r = reg.loc[order[::-1]]
    a2.barh(range(len(r)), r.regret / 1e3, height=0.55, color="#9c9c9c",
            xerr=r.hw / 1e3, error_kw=dict(ecolor=INK2, lw=1, capsize=2))
    a2.axvline(0, color=INK2, lw=1)
    a2.set_xscale("symlog", linthresh=10)
    a2.set_xlabel("regret of keeping the base-case stock levels, $k per year (symlog)")
    a2.set_title("Cost of being wrong about it (95% CI)", loc="left", color=INK, pad=24)
    a2.set_xlim(left=-10)
    a2.grid(axis="y", visible=False)
    fig.savefig(FIG / "sensitivity.png")
    plt.close(fig)


def main():
    cfg = load_config()
    FIG.mkdir(parents=True, exist_ok=True)
    demand_timeline(cfg)
    cost_curves(cfg)
    policy_comparison()
    sensitivity_plot()
    print("figures written to", FIG)


if __name__ == "__main__":
    main()
