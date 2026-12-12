"""Write results/summary.md: every number quoted in the README, straight from results/*.csv."""
import _common  # noqa: F401
import numpy as np
import pandas as pd

from fabspares.experiments import BASELINE, RECOMMENDED, RESULTS, mean_ci

M = lambda x: f"${x / 1e6:.2f}M"  # noqa: E731
K = lambda x: f"${x / 1e3:,.0f}k"  # noqa: E731
out = []


def table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    lines += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def section(title, body):
    out.append(f"## {title}\n\n{body}\n")


# ---- benchmark ---------------------------------------------------------------------------
b = pd.read_csv(RESULTS / "benchmark_summary.csv")
ample = b[b.policy.str.startswith("Ample")].downtime_cost.iloc[0]
b = b[~b.policy.str.startswith("Ample")]
raw = pd.read_csv(RESULTS / "benchmark.csv")
p95 = raw.groupby("policy").total_cost.quantile(0.95)
t = pd.DataFrame({
    "Policy": b.policy,
    "Spares $": b.investment.map(M),
    "Line-down $/yr": b.downtime_cost.map(M),
    "Total $/yr": b.total_cost.map(M),
    "vs fill rate 95% (95% CI)": [f"{d / 1e3:+,.0f}k ± {h / 1e3:,.0f}k" if p != BASELINE else "-"
                                  for p, d, h in zip(b.policy, b.total_cost_vs_base, b.total_cost_vs_base_ci)],
    "Worst 5% of runs $/yr": b.policy.map(p95).map(M),
    "Runs cheaper": [f"{w:.0%}" if p != BASELINE else "-" for p, w in zip(b.policy, b.total_cost_vs_base_wins)],
    "Tool-hours waiting/yr": b.waiting_tool_hours.round(0).astype(int),
    "Fill rate": b.fill_rate.map(lambda x: f"{x:.3f}"),
})
fill = b.set_index("policy").loc[BASELINE]
rec = b.set_index("policy").loc[RECOMMENDED]
same = b.set_index("policy").loc["Slack-aware, calibrated, same $ as fill rate 95%"]
parts_fill, parts_same = fill.downtime_cost - ample, same.downtime_cost - ample
section("Benchmark (200 runs x 5 years, common random numbers)", table(t) + f"""

- Line-down cost with unlimited spares (tools still need hands-on swap time): {M(ample)}/yr.
- Parts-driven line-down cost at the same {M(fill.investment)} of spares: fill rate 95% {M(parts_fill)}, \
slack-aware calibrated {M(parts_same)} ({(parts_same / parts_fill - 1):+.0%}).
- Recommended plan: {M(rec.investment)} of spares, {M(rec.total_cost)}/yr total vs {M(fill.total_cost)} \
({rec.total_cost_vs_base / 1e3:+,.0f}k ± {rec.total_cost_vs_base_ci / 1e3:,.0f}k per year).
- Model check: predicted line-down cost for fill rate 95%: Poisson model {M(fill.predicted_downtime_poisson)}, \
calibrated model {M(fill.predicted_downtime_calibrated)}, simulated {M(fill.downtime_cost)}. \
Parts-driven part only (minus the {M(ample)} floor): Poisson {M(fill.predicted_downtime_poisson - ample)}, \
calibrated {M(fill.predicted_downtime_calibrated - ample)}, simulated {M(fill.downtime_cost - ample)}. \
For the recommended plan: Poisson model {M(rec.predicted_downtime_poisson)}, calibrated {M(rec.predicted_downtime_calibrated)}, \
simulated {M(rec.downtime_cost)}.
""" + "\n".join(f"- {a} minus {c}, same runs: {mu / 1e3:+,.0f}k ± {h / 1e3:,.0f}k a year" for a, c, mu, h in [
    (a, c, *mean_ci((raw[raw.policy == a].set_index("seed").total_cost
                     - raw[raw.policy == c].set_index("seed").total_cost).to_numpy()))
    for a, c in [("Slack-aware, calibrated", "Slack-aware, Poisson"),
                 ("Slack-aware, calibrated, disruption-hedged", "Slack-aware, Poisson")]]) + "\n")

# where the money moves
s = pd.read_csv(RESULTS / "stock_levels.csv")
s["delta"] = s[RECOMMENDED] - s[BASELINE]
s["delta_$"] = s.delta * s.unit_cost
mv = s[s.delta != 0].sort_values("delta_$", ascending=False)
section("Where the recommended plan differs from fill rate 95%", table(pd.DataFrame({
    "Part": mv.sku, "Groups": mv.groups, "Unit $": mv.unit_cost.map(lambda x: f"${x:,.0f}"),
    "Fill 95%": mv[BASELINE], "Recommended": mv[RECOMMENDED], "Change $": mv["delta_$"].map(lambda x: f"{x:+,.0f}")})))

# ---- pipeline variance -----------------------------------------------------------------
p = RESULTS / "pipeline_vmr.csv"
if p.exists():
    v = pd.read_csv(p).sort_values("vmr").head(6)
    section("Least Poisson-like pipelines", table(pd.DataFrame({
        "Part": v.sku, "Mean in resupply": v["mean"].round(2), "Variance / mean": v.vmr.round(2)})))

# ---- real data ---------------------------------------------------------------------------
d = pd.read_csv(RESULTS / "carparts_describe.csv", index_col=0).iloc[:, 0]
dr = pd.read_csv(RESULTS / "carparts_drift.csv", index_col=0).iloc[:, 0]
bt = pd.read_csv(RESULTS / "carparts_backtest.csv")
x = bt[(bt.lead_months == 2) & bt.target.isin([0.9, 0.95, 0.99])]
n_planned = int(bt[bt.lead_months == 2].parts_planned.iloc[0])
x = x.pivot(index="target", columns="method", values=["fill_rate", "stock_units", "parts_meeting_target"])
rows = []
for tgt in x.index:
    rows.append({"Promised fill rate": f"{tgt:.0%}",
                 **{f"{n} delivered": f"{x.loc[tgt, ('fill_rate', m)]:.3f}" for m, n in
                    [("poisson", "Poisson"), ("negbin", "Neg. binomial"), ("empirical", "Empirical")]},
                 **{f"{n} stock": f"{x.loc[tgt, ('stock_units', m)]:,.0f}" for m, n in
                    [("poisson", "Poisson"), ("negbin", "Neg. binomial")]},
                 **{f"{n}: parts meeting target": f"{x.loc[tgt, ('parts_meeting_target', m)]:.0%}" for m, n in
                    [("poisson", "Poisson"), ("negbin", "Neg. binomial")]}})
section("Real demand: carparts backtest (lead time 2 months)", f"""Series: {d['series']:.0f} \
({d['complete_series']:.0f} complete), {d['months']:.0f} months. Overdispersed (variance > mean): \
{d['share_overdispersed']:.0%}; median variance/mean {d['median_vmr']:.2f}; median share of months with zero \
demand {d['median_zero_months']:.0%}. Mean demand per month: training {dr['train_mean_per_month']:,.0f}, \
test {dr['test_mean_per_month']:,.0f}. Parts planned: {n_planned:,} (complete series with at least 3 units of \
demand in the 33 training months). "Delivered" pools units over all parts, so fast movers weigh most; \
"parts meeting target" counts each part once.

""" + table(pd.DataFrame(rows)))

# ---- frontier ------------------------------------------------------------------------------
p = RESULTS / "frontier_sim.csv"
if p.exists():
    f = pd.read_csv(p)
    keep = f[f.policy != "Fill rate (item approach)"].pivot(index="level", columns="policy", values="downtime_cost")
    keep = keep[[c for c in ["Slack-aware, calibrated", "Slack-aware, Poisson", "METRIC (every tool-hour costs)"]
                 if c in keep]]
    t = keep.reset_index()
    t["level"] = t.level.map(M)
    for c in t.columns[1:]:
        t[c] = t[c].map(M)
    fr = f[f.policy == "Fill rate (item approach)"]
    section("Frontier: simulated line-down cost $/yr at each spares budget (60 runs)",
            table(t.rename(columns={"level": "Budget"})) + "\n\nSame fill-rate target on every part:\n\n" +
            table(pd.DataFrame({"Target": fr.level.map(lambda x: f"{x:.1%}"), "Spares $": fr.investment.map(M),
                                "Line-down $/yr": fr.downtime_cost.map(M)})))

# ---- expedite --------------------------------------------------------------------------------
p = RESULTS / "expedite.csv"
if p.exists():
    e = pd.read_csv(p)
    g = e.groupby(["policy", "expedite_mode"], sort=False).agg(
        inv=("investment", "first"), down=("downtime_cost", "mean"), exp=("expedite_cost", "mean"),
        total=("total_cost", "mean"), n=("expedites", "mean")).reset_index()
    section("Expediting", table(pd.DataFrame({
        "Stock plan": g.policy, "Expedite rule": g.expedite_mode.map(
        {"none": "never", "always": "whenever a tool waits", "cost": "only if this wait already costs more than the premium"}), "Spares $": g.inv.map(M),
        "Line-down $/yr": g.down.map(M), "Expedite $/yr": g.exp.map(K), "Expedites/yr": g.n.round(1),
        "Total $/yr": g.total.map(M)})))

# ---- stress ----------------------------------------------------------------------------------
p = RESULTS / "stress.csv"
if p.exists():
    st = pd.read_csv(p)
    HEDGED = "Slack-aware, calibrated, disruption-hedged"
    CAL = "Slack-aware, calibrated"
    rows = []
    for w, dw in st.groupby("world", sort=False):
        piv = dw.pivot(index="seed", columns="policy", values="total_cost")
        r = {"World": w}
        for pol in ["Fill rate 95%", "Criticality 99/90", "METRIC (every tool-hour costs)", RECOMMENDED, CAL, HEDGED]:
            r[pol] = M(piv[pol].mean())
        for a, c, lab in [(RECOMMENDED, BASELINE, "Recommended vs fill 95%"), (CAL, RECOMMENDED, "Calibrated vs Poisson"),
                          (HEDGED, RECOMMENDED, "Hedged vs Poisson")]:
            mu, h = mean_ci((piv[a] - piv[c]).to_numpy())
            r[lab] = f"{mu / 1e3:+,.0f}k ± {h / 1e3:,.0f}k"
        rows.append(r)
    section("Stress tests: plans made on base assumptions, total $/yr in a different world (200 runs)",
            table(pd.DataFrame(rows)) + "\n\nThe hedged plan was designed after seeing the x2.5 disruption; "
            "the x4 six-month disruption, slow repair and faster wear-out were not used in any plan's design.")

p = RESULTS / "stress_consumables.csv"
if p.exists():
    sc = pd.read_csv(p)
    rows = []
    for w, dw in sc.groupby("world", sort=False):
        piv = dw.pivot(index="seed", columns="policy", values="total_cost")
        r = {"World": w, **{c: M(piv[c].mean()) for c in piv.columns}}
        mu, h = mean_ci((piv["Slack-aware, calibrated"] - piv[RECOMMENDED]).to_numpy())
        r["Calibrated vs Poisson"] = f"{mu / 1e3:+,.0f}k ± {h / 1e3:,.0f}k"
        rows.append(r)
    section(f"Stress tests with the edge ring held at {int(sc.ring_stock.iloc[0])} in every plan "
            "(as if planned from the PM schedule)", table(pd.DataFrame(rows)))

# ---- sensitivity -----------------------------------------------------------------------------
p = RESULTS / "sensitivity.csv"
if p.exists():
    se = pd.read_csv(p)
    section("Sensitivity: recommended plan (slack-aware, Poisson) vs fill rate 95%, re-planned per row "
            "(200 runs per row; same-$ column re-allocated with the calibrated model)",
            table(pd.DataFrame({
        "Factor": se.factor, "x": se.multiplier, "Fill 95% spares": se.fill95_investment.map(M),
        "Recommended spares": se.recommended_investment.map(M),
        "Total saving $/yr": [f"{a / 1e3:,.0f}k ± {b / 1e3:,.0f}k" for a, b in zip(se.total_saving, se.total_saving_ci)],
        "Line-down saving at same $": [f"{a / 1e3:,.0f}k ± {b / 1e3:,.0f}k" for a, b in
                                       zip(se.same_budget_downtime_saving, se.same_budget_downtime_saving_ci)]})))

# ---- history -----------------------------------------------------------------------------------
p = RESULTS / "history.csv"
if p.exists():
    hi = pd.read_csv(p)
    bench = pd.read_csv(RESULTS / "benchmark.csv")
    eval_seeds = sorted(hi.seed.unique())
    true_cost = {  # the same method planned with the true values, on the same evaluation runs
        "calibrated": hi[hi.history_seed == -1].set_index("seed").total_cost,
        "hedged": hi[hi.history_seed == -2].set_index("seed").total_cost,
        "poisson": bench[bench.policy == "Slack-aware, Poisson"].set_index("seed").total_cost.loc[eval_seeds],
    }
    best_true = min(true_cost.values(), key=lambda x: x.mean())
    like = {"Weibull fit, calibrated": "calibrated", "Weibull fit, calibrated, disruption-hedged": "hedged",
            "Weibull fit, Poisson": "poisson", "MTBF only (exponential), Poisson": "poisson"}
    rows = []
    for pol, dp in hi[hi.history_seed >= 0].groupby("policy", sort=False):
        per_hist = dp.groupby("history_seed").agg(inv=("investment", "first"), total=("total_cost", "mean"))
        g_like, g_best = [], []
        for h, dh in dp.groupby("history_seed"):
            x = dh.set_index("seed").total_cost
            g_like.append((x - true_cost[like[pol]].loc[x.index]).mean())
            g_best.append((x - best_true.loc[x.index]).mean())
        rows.append({"Plan": pol, "Spares $ (range)": f"{M(per_hist.inv.min())}–{M(per_hist.inv.max())}",
                     "Total $/yr (mean)": M(per_hist.total.mean()),
                     "vs same method with true values (mean, worst)":
                         f"{np.mean(g_like) / 1e3:+,.0f}k, {np.max(g_like) / 1e3:+,.0f}k",
                     "vs best true-value plan (mean)": f"{np.mean(g_best) / 1e3:+,.0f}k"})
    tv = ", ".join(f"{k} {M(v.mean())}" for k, v in true_cost.items())
    section("Planning from 3 years of maintenance records (10 histories, 100 runs each)",
            table(pd.DataFrame(rows)) + f"\n\nTrue-value plans on the same runs: {tv}.")

# ---- availability -------------------------------------------------------------------------------
p = RESULTS / "availability.csv"
if p.exists():
    av = pd.read_csv(p)
    pv = av.pivot(index="group", columns="policy", values="share_of_time_short")
    fl = av.drop_duplicates("group").set_index("group")
    order = ["LITHO", "IMPLANT", "ETCH", "CVD", "PVD", "CMP", "WET", "METRO"]
    pols = ["Fill rate 95%", "METRIC (every tool-hour costs)", RECOMMENDED, "Slack-aware, calibrated"]
    t = pd.DataFrame({"Group": order, "Tools (slack)": [f"{fl.n_tools[g]} ({fl.slack[g]})" for g in order],
                      **{pol: [f"{pv.loc[g, pol] * 8760:,.0f}" for g in order] for pol in pols},
                      "Unlimited spares": [f"{fl.floor_share_short[g] * 8760:,.0f}" for g in order]})
    section("Readiness: hours a year each group runs below the capacity it needs (calibrated model)", table(t)
            + "\n\nA group is below capacity when more tools are down than its slack. 'Unlimited spares' is the "
              "floor set by hands-on swap time. Model estimates, not simulated hours.")

(RESULTS / "summary.md").write_text("# Results summary (generated by scripts/report_tables.py)\n\n" + "\n".join(out))
print((RESULTS / "summary.md").read_text())
