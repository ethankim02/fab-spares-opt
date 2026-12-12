"""Interactive planner: change downtime cost, lead time and budget, see the stock plan and check it in simulation.

Run:  streamlit run app/streamlit_app.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from fabspares.catalog import load_catalog  # noqa: E402
from fabspares.experiments import calibrated_analytic, evaluate, hedged_analytic  # noqa: E402
from fabspares.metric import Analytic  # noqa: E402
from fabspares.optimize import abc_policy, fill_rate_policy, marginal_analysis  # noqa: E402

st.set_page_config(page_title="fab-spares-opt", layout="wide")
st.title("Spare parts for a fab: how many of each, and why")
st.caption("Synthetic 48-tool fab (assumptions in data/). Planner: marginal analysis on downtime cost per dollar, "
           "with tool-group slack and pipeline distributions measured in simulation.")

with st.sidebar:
    st.header("Assumptions")
    cost_m = st.select_slider("Downtime cost per tool-hour (x base)", [0.25, 0.5, 1.0, 2.0, 4.0], value=1.0)
    lead_m = st.select_slider("Lead and repair times (x base)", [0.5, 1.0, 1.5, 2.0], value=1.0)
    hold = st.select_slider("Holding cost (% of part cost per year)", [10, 15, 20, 25, 30], value=20)
    use_budget = st.checkbox("Cap the spares investment")
    budget = st.slider("Budget ($M)", 1.0, 6.0, 3.0, 0.1) * 1e6 if use_budget else None
    hedge = st.checkbox("Hedge against a supplier disruption (new-buy lead x2, 10% of the time)", value=True)
    runs = st.slider("Simulation runs for the check", 20, 200, 60, 20)


@st.cache_resource(show_spinner="Measuring resupply pipelines in simulation...")
def models(cost_m, lead_m, hold):
    cat = load_catalog().scaled(cost=cost_m, lead=lead_m, holding_rate=hold / 100)
    anc = calibrated_analytic(cat, seeds=range(1000, 1030))
    return cat, Analytic(cat), anc, hedged_analytic(anc, seeds=range(1000, 1030))


cat, an, anc, anh = models(cost_m, lead_m, hold)
planner = anh if hedge else anc
fill = fill_rate_policy(an, 0.95)
plans = {
    "Fill rate 95%": fill,
    "Criticality 99/90": abc_policy(an),
    "Recommended": marginal_analysis(planner, "slack", budget=budget).stock,
}

tab1, tab2, tab3 = st.tabs(["Plan", "Check in simulation", "Real demand data"])

with tab1:
    cols = st.columns(3)
    for col, (name, s) in zip(cols, plans.items()):
        e = anc.evaluate(s)
        col.metric(name, f"${e['investment'] / 1e6:.2f}M invested",
                   f"${e['total_cost'] / 1e6:.2f}M/yr holding + downtime", delta_color="off")
    rows = []
    for p in cat.parts:
        rows.append({"part": p.sku, "name": p.name, "unit $": int(p.unit_cost), "groups": "+".join(p.usage),
                     "failures/yr": round(anc.demand_per_year(p.sku), 1),
                     **{k: v[p.sku] for k, v in plans.items()},
                     "fill rate (rec.)": round(anc.fill_rate(p.sku, plans["Recommended"][p.sku]), 3)})
    df = pd.DataFrame(rows)
    df["change vs fill 95%"] = df["Recommended"] - df["Fill rate 95%"]
    st.dataframe(df, width="stretch", hide_index=True)
    st.caption("Model figures (calibrated analytic). The recommended plan buys deep where a group has no spare "
               "capacity and lets tools in groups with slack wait.")

with tab2:
    if st.button("Run simulation"):
        frames = [evaluate(cat, s, range(runs), label=k) for k, s in plans.items()]
        sim = pd.concat(frames)
        summ = sim.groupby("policy", sort=False).agg(
            investment=("investment", "first"), downtime=("downtime_cost", "mean"), total=("total_cost", "mean"),
            waiting_tool_hours=("waiting_tool_hours", "mean"), fill_rate=("fill_rate", "mean"))
        st.dataframe(summ.style.format({"investment": "${:,.0f}", "downtime": "${:,.0f}", "total": "${:,.0f}",
                                        "waiting_tool_hours": "{:,.0f}", "fill_rate": "{:.3f}"}),
                     width="stretch")
        base = sim[sim.policy == "Fill rate 95%"].set_index("seed")["total_cost"]
        fig, ax = plt.subplots(figsize=(7, 3))
        for k in ("Criticality 99/90", "Recommended"):
            d = sim[sim.policy == k].set_index("seed")["total_cost"] - base
            ax.hist(d / 1e3, bins=30, alpha=0.6, label=k)
        ax.axvline(0, color="k", lw=1)
        ax.set_xlabel("Annual cost vs fill rate 95%, same simulated years ($k)")
        ax.legend()
        st.pyplot(fig)
        gc = sim.groupby("policy", sort=False)[[c for c in sim.columns if c.startswith("cost_")]].mean() / 1e3
        gc.columns = [c[5:] for c in gc.columns]
        st.write("Downtime cost by tool group ($k/yr)")
        st.dataframe(gc.round(0), width="stretch")
    else:
        st.info("Press the button to simulate the three plans on the same failures and lead times.")

with tab3:
    p = ROOT / "results" / "carparts_backtest.csv"
    if p.exists():
        bt = pd.read_csv(p)
        lead = st.radio("Lead time (months)", sorted(bt.lead_months.unique()), index=1, horizontal=True)
        d = bt[bt.lead_months == lead]
        fig, ax = plt.subplots(figsize=(7, 3.5))
        for m, g in d.groupby("method"):
            ax.plot(g["stock_units"] / 1e3, g["fill_rate"], marker="o", label=m)
        ax.set_xlabel("Total base stock across parts (thousand units)")
        ax.set_ylabel("Fill rate on held-out months")
        ax.legend()
        st.pyplot(fig)
        st.dataframe(d, width="stretch", hide_index=True)
        st.caption("Real monthly demand of 2,674 car spare parts (Hyndman et al., 2008). "
                   "Plan on months 1-33, replay months 34-51.")
    else:
        st.info("Run `make carparts` to build the real-data backtest.")
