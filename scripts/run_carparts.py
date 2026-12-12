"""Real data: hold-out backtest of demand models on 2,674 real spare-part demand series (carparts)."""
import time

import _common  # noqa: F401
import numpy as np
import pandas as pd

from fabspares.realdata import backtest, load_carparts, summarize

t0 = time.time()
df = load_carparts()
a = df.dropna(axis=1).to_numpy(float)
m, v = a.mean(0), a.var(0, ddof=1)
pos = m > 0
desc = {"series": df.shape[1], "complete_series": a.shape[1], "months": a.shape[0],
        "share_overdispersed": float(np.mean(v[pos] / m[pos] > 1)), "median_vmr": float(np.median(v[pos] / m[pos])),
        "median_zero_months": float(np.median((a == 0).mean(0)))}
pd.Series(desc).to_csv(_common.RESULTS / "carparts_describe.csv")
out = []
for lead in (1, 2):
    bt = backtest(df, lead=lead, targets=(0.80, 0.85, 0.90, 0.95, 0.98, 0.99))
    s = summarize(bt)
    s["lead_months"] = lead
    s["parts_planned"] = bt.attrs["n_parts"]
    s["pooled_vmr"] = bt.attrs["pooled_vmr"]
    out.append(s)
    # how far demand drifted between the planning and the test months
    if lead == 2:
        tr, te = a[:33], a[33:]
        drift = {"train_mean_per_month": float(tr.sum(1).mean()), "test_mean_per_month": float(te.sum(1).mean())}
        pd.Series(drift).to_csv(_common.RESULTS / "carparts_drift.csv")
res = pd.concat(out)
res.to_csv(_common.RESULTS / "carparts_backtest.csv", index=False)
print(pd.Series(desc))
print(res.to_string())
print(f"done in {time.time() - t0:.0f}s")
