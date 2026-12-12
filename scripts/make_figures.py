"""Draw the README figures from results/*.csv (run the experiment scripts first)."""
import _common  # noqa: F401
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from fabspares.calibrate import pipeline_stats  # noqa: E402
from fabspares.catalog import load_catalog  # noqa: E402
from fabspares.experiments import (BASELINE, CALIBRATION_SEEDS, CALIBRATION_YEARS, RECOMMENDED,  # noqa: E402
                                   RESULTS, _cache_key)

FIG = RESULTS.parents[0] / "docs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

# reference categorical palette, fixed order; gray for context
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#9a9a9a"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold",
    "axes.titlesize": 11, "axes.titlelocation": "left", "legend.frameon": False, "savefig.dpi": 160,
})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIG / name, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", FIG / name)


def benchmark():
    s = pd.read_csv(RESULTS / "benchmark_summary.csv")
    ample = s[s.policy.str.startswith("Ample")].downtime_cost.iloc[0]
    s = s[~s.policy.str.startswith("Ample")].iloc[::-1]
    fig, ax = plt.subplots(figsize=(8.2, 3.6))
    y = np.arange(len(s))
    colors = [BLUE if p == RECOMMENDED else ORANGE if p == BASELINE else GRAY for p in s.policy]
    ax.barh(y, s.holding_cost / 1e6, color=colors, alpha=0.45, height=0.6, label="Holding (20% of stock $/yr)")
    ax.barh(y, s.downtime_cost / 1e6, left=s.holding_cost / 1e6, color=colors, height=0.6,
            label="Line-down cost (simulated)")
    ax.errorbar((s.total_cost) / 1e6, y, xerr=s.total_cost_vs_base_ci / 1e6, fmt="none", ecolor=TEXT, lw=1, capsize=3)
    for yi, (_, r) in zip(y, s.iterrows()):
        ax.text((r.total_cost + r.total_cost_vs_base_ci) / 1e6 + 0.06, yi, f"\\${r.total_cost / 1e6:.2f}M/yr  (stock \\${r.investment / 1e6:.2f}M)",
                va="center", fontsize=9, color=TEXT)
    floor = (s.holding_cost + ample) / 1e6
    ax.vlines(floor, y - 0.36, y + 0.36, color=TEXT, lw=1.6, label="Floor: line-down cost with unlimited spares")
    ax.set_yticks(y, [p + " (recommended)" if p == RECOMMENDED else p for p in s.policy])
    ax.set_xlim(0, s.total_cost.max() / 1e6 * 1.5)
    ax.set_xlabel("Annual cost, \\$M  (mean of 200 simulated 5-year runs; whisker = 95% CI of the paired difference vs fill rate 95%)")
    ax.set_title("Same fab, seven stocking policies: holding cost + line-down cost")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.2), ncol=3, fontsize=8)
    save(fig, "benchmark.png")


def frontier():
    an = pd.read_csv(RESULTS / "frontier_analytic.csv")
    sim = pd.read_csv(RESULTS / "frontier_sim.csv")
    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    for label, c, mk in [(RECOMMENDED, BLUE, "o"), ("Slack-aware, calibrated", AQUA, "D"),
                         ("METRIC (every tool-hour costs)", GRAY, "s")]:
        d = an[an.planner == label]
        ax.plot(d.investment / 1e6, d.downtime_calibrated_model / 1e6, color=c, lw=1.6,
                label=f"{label}: calibrated-model forecast")
        p = sim[sim.policy == label]
        ax.plot(p.investment / 1e6, p.downtime_cost / 1e6, mk, color=c, ms=7, mec="white", mew=1.5,
                label=f"{label}: simulated")
    f = sim[sim.policy.str.startswith("Fill rate")].sort_values("investment")
    ax.plot(f.investment / 1e6, f.downtime_cost / 1e6, "s-", color=ORANGE, ms=7, mec="white", mew=1.5, lw=1.2,
            label="Same fill-rate target on every part: simulated")
    for _, r in f.iterrows():
        if r.level in (0.8, 0.95, 0.995):
            ax.annotate(f"{r.level:.1%}".replace(".0%", "%"), (r.investment / 1e6, r.downtime_cost / 1e6),
                        textcoords="offset points", xytext=(6, 6), fontsize=8, color=TEXT2)
    ax.set_xlim(1.4, 5.1)
    ax.set_yscale("log")
    ticks = [2, 3, 4, 6, 10, 15]
    ax.set_yticks(ticks, [f"{t}" for t in ticks])
    ax.minorticks_off()
    ax.set_ylim(2.0, 19)
    ax.set_xlabel("Spares investment ($M)")
    ax.set_ylabel("Line-down cost ($M / yr, log scale)")
    ax.set_title("Downtime bought per dollar of spares")
    ax.legend(fontsize=8)
    save(fig, "frontier.png")


def pipelines():
    cat = load_catalog()
    path = RESULTS / "cache" / f"pipelines_{_cache_key(cat, CALIBRATION_SEEDS, CALIBRATION_YEARS)}.npz"
    z = np.load(path)
    st = pipeline_stats({k: z[k] for k in z.files})
    df = pd.DataFrame([{"sku": k, "mean": m, "vmr": v} for k, (m, v) in st.items()]).sort_values("vmr")
    df.to_csv(RESULTS / "pipeline_vmr.csv", index=False)
    fig, ax = plt.subplots(figsize=(7.2, 5.6))
    y = np.arange(len(df))
    col = [ORANGE if v < 0.9 else GRAY for v in df.vmr]
    ax.hlines(y, 1, df.vmr, color=col, lw=2)
    ax.plot(df.vmr, y, "o", color=BLUE, ms=6, mec="white", mew=1.2)
    ax.axvline(1, color=TEXT, lw=1)
    ax.text(1.02, len(df) / 2, "Poisson\n(what Palm /\nMETRIC assume)", fontsize=8, color=TEXT2, va="center")
    ax.set_xlim(0.45, 1.2)
    ax.set_yticks(y, [f"{s}  ({m:.1f} in resupply)" for s, m in zip(df.sku, df["mean"])], fontsize=8)
    ax.set_xlabel("Variance / mean of units in resupply (2,000 simulated fab-years)")
    ax.set_title("Wear-out parts are more regular than Poisson")
    ax.grid(axis="y", visible=False)
    save(fig, "pipeline_vmr.png")


def carparts():
    bt = pd.read_csv(RESULTS / "carparts_backtest.csv")
    d = bt[bt.lead_months == 2]
    names = {"poisson": ("Poisson", ORANGE), "negbin": ("Negative binomial (fitted spread)", BLUE),
             "empirical": ("Empirical quantile", AQUA)}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.9))
    for m, (lab, c) in names.items():
        g = d[d.method == m].sort_values("target")
        a1.plot(g.target, g.fill_rate, "o-", color=c, lw=2, ms=6, mec="white", label=lab)
        a2.plot(g.stock_units / 1e3, g.fill_rate, "o-", color=c, lw=2, ms=6, mec="white", label=lab)
    a1.plot([0.78, 1.0], [0.78, 1.0], color=TEXT2, lw=1, ls=":")
    a1.text(0.93, 0.955, "promise kept", color=TEXT2, fontsize=8, rotation=33)
    a1.set_xlabel("Fill rate the plan promised")
    a1.set_ylabel("Fill rate on 18 held-out months")
    a1.set_title("Promised vs delivered")
    a1.legend(fontsize=8, loc="upper left")
    a2.set_xlabel("Total stock across 2,246 parts (thousand units)")
    a2.set_title("Service per unit of stock")
    fig.suptitle("Real demand: 2,246 car spare parts with enough history (Hyndman et al. 2008), 2-month lead time",
                 x=0.01, ha="left", fontsize=11, fontweight="bold")
    save(fig, "carparts.png")


def stress():
    d = pd.read_csv(RESULTS / "stress.csv")
    worlds = {
        "Base case": "Base case (as planned)",
        "Supplier disruption (new-buy lead x2.5 for 1 year)": "New-buy lead x2.5 for a year",
        "Short, sharp disruption (new-buy lead x4 for 6 months)": "New-buy lead x4 for 6 months",
        "Repair turnaround twice the plan's figure": "Repairs take twice as long",
        "Parts wear out 30% faster than planned": "Parts wear out 30% faster",
        "No slack in any tool group": "No group has a spare tool",
    }
    pols = [(BASELINE, "Fill rate 95%", ORANGE, "o"),
            ("METRIC (every tool-hour costs)", "METRIC (no slack)", GRAY, "s"),
            ("Slack-aware, calibrated", "Slack-aware, calibrated (cheapest in normal supply)", AQUA, "D"),
            (RECOMMENDED, "Slack-aware, Poisson (recommended)", BLUE, "o")]
    m = d.groupby(["world", "policy"]).total_cost.mean() / 1e6
    fig, ax = plt.subplots(figsize=(8.2, 3.6))
    y = np.arange(len(worlds))[::-1]
    for yy, w in zip(y, worlds):
        vals = [m[(w, p)] for p, *_ in pols]
        ax.hlines(yy, min(vals), max(vals), color=GRID, lw=3, zorder=1)
    offsets = [0.15, 0.05, -0.05, -0.15]   # dodge so close markers stay visible
    for i, (p, lab, c, mk) in enumerate(pols):
        ax.plot([m[(w, p)] for w in worlds], y + offsets[i], mk, color=c, ms=8 if p == RECOMMENDED else 7,
                mec="white", mew=1.2, label=lab, zorder=3 + i)
    ax.set_yticks(y, list(worlds.values()))
    ax.set_xscale("log")
    ticks = [2, 3, 5, 8, 12, 18]
    ax.set_xticks(ticks, [f"\\${t}M" for t in ticks])
    ax.minorticks_off()
    ax.set_xlim(2.4, 19)
    ax.set_xlabel("Total cost a year (200 simulated 5-year runs, log scale)")
    ax.set_title("Plans made for normal conditions, judged in a different world")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.22), ncol=2, fontsize=8)
    save(fig, "stress.png")


if __name__ == "__main__":
    benchmark()
    carparts()
    pipelines()
    if (RESULTS / "frontier_sim.csv").exists():
        frontier()
    if (RESULTS / "stress.csv").exists():
        stress()
