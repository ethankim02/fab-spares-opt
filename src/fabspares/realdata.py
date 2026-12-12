"""Real spare-part demand: a hold-out backtest on the `carparts` data.

`carparts` is monthly demand for 2,674 spare parts of a US car maker, January
1998 to March 2002 (51 months), published with Hyndman, Koehler, Ord & Snyder,
*Forecasting with Exponential Smoothing* (Springer, 2008), in the R package
`expsmooth` (GPL-3). It is fetched from the author's own repository and cached
under data/external/ (not committed).

The backtest asks a narrow, checkable question: if a planner sets base-stock
levels from the first months of history with a given demand model, what fill
rate do the parts actually get on the months that follow?

Inventory follows a periodic-review, one-for-one (base-stock) rule: every unit
sold is reordered at month end and arrives `lead` months later.
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

CARPARTS_URL = "https://raw.githubusercontent.com/robjhyndman/expsmooth/master/data/carparts.rda"
EXTERNAL = Path(__file__).resolve().parents[2] / "data" / "external"


def load_carparts(cache_dir: Path = EXTERNAL) -> pd.DataFrame:
    """Months x parts demand table (NaN where a series has missing months)."""
    import pyreadr  # optional dependency, only for this loader

    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / "carparts.rda"
    if not path.exists():
        with urllib.request.urlopen(CARPARTS_URL, timeout=60) as r:
            path.write_bytes(r.read())
    df = next(iter(pyreadr.read_r(str(path)).values()))
    df.index = pd.period_range("1998-01", periods=len(df), freq="M")
    df.columns = [str(c) for c in df.columns]
    return df


# ---------------------------------------------------------------------------
# demand models for the protection period (lead + 1 review month)
# ---------------------------------------------------------------------------
def _expected_short(pmf: np.ndarray, s: int) -> float:
    k = np.arange(len(pmf))
    return float(np.dot(np.maximum(k - s, 0), pmf))


def fill_rate_from_pmfs(pmf_lp1: np.ndarray, pmf_l: np.ndarray, s: int, mean_month: float) -> float:
    """Periodic-review fill rate: 1 - (E[(X_{L+1}-S)+] - E[(X_L-S)+]) / E[D]."""
    if mean_month <= 0:
        return 1.0
    return 1.0 - (_expected_short(pmf_lp1, s) - _expected_short(pmf_l, s)) / mean_month


def _poisson(mean, kmax):
    return stats.poisson.pmf(np.arange(kmax + 1), mean)


def _nbinom(mean, vmr, kmax):
    if vmr <= 1.0 + 1e-9 or mean <= 0:
        return _poisson(mean, kmax)
    n = mean / (vmr - 1.0)
    return stats.nbinom.pmf(np.arange(kmax + 1), n, 1.0 / vmr)


def _empirical(train: np.ndarray, window: int, kmax: int):
    if window == 0:
        p = np.zeros(kmax + 1)
        p[0] = 1.0
        return p
    sums = np.convolve(train, np.ones(window), mode="valid").astype(int)
    p = np.bincount(np.minimum(sums, kmax), minlength=kmax + 1).astype(float)
    return p / p.sum()


def base_stock(train: np.ndarray, target: float, lead: int, method: str, pooled_vmr: float = 1.0,
               shrink: float = 12.0) -> int:
    """Smallest S whose modelled fill rate reaches `target`."""
    m = float(train.mean())
    if m <= 0:
        return 0
    kmax = int(max(train.max() * (lead + 2), (lead + 1) * m + 15 * np.sqrt((lead + 1) * m * max(pooled_vmr, 1)) + 30))
    if method == "poisson":
        a, b = _poisson((lead + 1) * m, kmax), _poisson(lead * m, kmax)
    elif method == "negbin":
        v = float(train.var(ddof=1)) / m if len(train) > 1 else 1.0
        n = len(train)
        v = (n * v + shrink * pooled_vmr) / (n + shrink)  # shrink each part's VMR toward the pooled value
        a, b = _nbinom((lead + 1) * m, v, kmax), _nbinom(lead * m, v, kmax)
    elif method == "empirical":
        a, b = _empirical(train, lead + 1, kmax), _empirical(train, lead, kmax)
    else:
        raise ValueError(method)
    for s in range(kmax + 1):
        if fill_rate_from_pmfs(a, b, s, m) >= target:
            return s
    return kmax


def replay(demand: np.ndarray, s: int, lead: int, history: np.ndarray) -> dict:
    """Run a base-stock policy on actual monthly demand.

    `history` supplies the months just before the test so the pipeline starts
    in the state the policy would really be in.
    """
    full = np.concatenate([history[-lead:] if lead else history[:0], demand]).astype(float)
    filled = short = onhand = 0.0
    for t in range(lead, len(full)):
        # on hand before this month's demand: S minus everything still in the pipeline or backordered
        pipe = full[t - lead:t].sum()
        avail = s - pipe
        d = full[t]
        f = min(d, max(avail, 0.0))
        filled += f
        short += d - f
        onhand += max(avail - d, 0.0)
    n = len(full) - lead
    return {"demand": filled + short, "filled": filled, "avg_on_hand": onhand / n}


def backtest(df: pd.DataFrame, train_months: int = 33, lead: int = 2, targets=(0.90, 0.95, 0.99),
             methods=("poisson", "negbin", "empirical"), min_train_demand: int = 3) -> pd.DataFrame:
    """Plan on the first `train_months`, replay the rest. One row per (part, method, target)."""
    a = df.dropna(axis=1).to_numpy(float)
    cols = df.dropna(axis=1).columns
    train, test = a[:train_months], a[train_months:]
    keep = train.sum(0) >= min_train_demand
    train, test, cols = train[:, keep], test[:, keep], cols[keep]
    m = train.mean(0)
    v = train.var(0, ddof=1)
    pooled_vmr = float(np.median(v[m > 0] / m[m > 0]))
    rows = []
    for j, part in enumerate(cols):
        for method in methods:
            for tgt in targets:
                s = base_stock(train[:, j], tgt, lead, method, pooled_vmr)
                r = replay(test[:, j], s, lead, train[:, j])
                rows.append({"part": part, "method": method, "target": tgt, "S": s,
                             "train_mean": m[j], "train_vmr": v[j] / m[j] if m[j] else np.nan, **r})
    out = pd.DataFrame(rows)
    out.attrs["pooled_vmr"] = pooled_vmr
    out.attrs["n_parts"] = int(keep.sum())
    return out


def summarize(bt: pd.DataFrame) -> pd.DataFrame:
    bt = bt.copy()
    part_fill = np.where(bt["demand"] > 0, bt["filled"] / bt["demand"].where(bt["demand"] > 0, 1.0), 1.0)
    bt["met"] = part_fill >= bt["target"] - 1e-9
    g = bt.groupby(["method", "target"])
    out = pd.DataFrame({
        "parts": g["part"].nunique(),
        "fill_rate": g["filled"].sum() / g["demand"].sum(),
        "parts_meeting_target": g["met"].mean(),
        "stock_units": g["S"].sum(),
        "avg_on_hand_units": g["avg_on_hand"].sum(),
    }).reset_index()
    return out
