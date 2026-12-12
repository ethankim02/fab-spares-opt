"""Estimate the planning inputs from maintenance and purchasing history.

Inputs are two tables a CMMS / ERP can export (see docs/data_schema.md):

* work orders: one row per part life, with operating hours run, whether the
  life ended in a failure (censored=0) or was still running at the export
  (censored=1), and the hours already run when the log started (left truncation).
* purchase orders: one row per resupply, type `repair` or `new_buy`, with order
  and receipt times.

The estimates replace the item-master guesses for life (Weibull), repair
turnaround, new-buy lead time (lognormal) and beyond-economical-repair share.
Costs, usage and expedite terms stay as they are in the item master.
"""
from __future__ import annotations

from dataclasses import replace
from math import exp, log, sqrt

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .catalog import Catalog


# ---------------------------------------------------------------------------
# lives
# ---------------------------------------------------------------------------
def weibull_mle(t: np.ndarray, event: np.ndarray, entry: np.ndarray | None = None) -> tuple[float, float]:
    """Weibull (shape, scale) by maximum likelihood with right censoring and left truncation.

    log L = sum_events log f(t) + sum_censored log S(t) - sum log S(entry)
    """
    t = np.asarray(t, float)
    event = np.asarray(event, bool)
    entry = np.zeros_like(t) if entry is None else np.asarray(entry, float)
    keep = t > 0
    t, event, entry = t[keep], event[keep], np.minimum(entry[keep], t[keep])
    n_ev = int(event.sum())
    if n_ev == 0:
        raise ValueError("no failures")

    def nll(x):
        b, eta = exp(x[0]), exp(x[1])
        z = t / eta
        ll = np.sum(event * (log(b) - log(eta) + (b - 1) * np.log(z)))
        ll -= np.sum(z ** b) - np.sum((entry / eta) ** b)
        return -ll

    eta0 = float(np.sum(t - entry) / n_ev)
    best = None
    for b0 in (1.0, 2.0, 3.5):
        r = minimize(nll, x0=[log(b0), log(max(eta0, 1.0))], method="L-BFGS-B",
                     bounds=[(log(0.3), log(10.0)), (log(1.0), log(1e8))])
        if best is None or r.fun < best.fun:
            best = r
    return float(exp(best.x[0])), float(exp(best.x[1]))


def exponential_mle(t, event, entry=None) -> float:
    """Mean time between failures = exposure / failures (rule of one if none)."""
    t = np.asarray(t, float)
    entry = np.zeros_like(t) if entry is None else np.asarray(entry, float)
    exposure = float(np.sum(t - np.minimum(entry, t)))
    return exposure / max(int(np.sum(event)), 1)


def usable_lives(w: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, int]:
    """(run hours, failed?, entry hours, rows dropped) from one part's work orders.

    A unit that was already installed when the log began, with its run hours at
    that point unknown (run_hours_at_log_start left blank), has no usable life:
    its start is not observed, and counting it from 0 would make lives look
    shorter than they are. Such rows are dropped. The lives that start inside the
    log, plus the units still running at the export, identify the distribution
    on their own; dropping only costs data.
    """
    if "run_hours_at_log_start" not in w:
        return w["run_hours"].to_numpy(float), (w["censored"] == 0).to_numpy(), None, 0
    known = w["run_hours_at_log_start"].notna().to_numpy()
    w = w[known]
    return (w["run_hours"].to_numpy(float), (w["censored"] == 0).to_numpy(),
            w["run_hours_at_log_start"].to_numpy(float), int((~known).sum()))


# ---------------------------------------------------------------------------
# lead times
# ---------------------------------------------------------------------------
def lognormal_fit(days: np.ndarray) -> tuple[float, float]:
    """(median, cv) of a lognormal from positive durations."""
    x = np.log(np.asarray(days, float))
    s = float(x.std(ddof=1)) if len(x) > 1 else float("nan")
    return float(exp(x.mean())), (sqrt(exp(s * s) - 1.0) if np.isfinite(s) else float("nan"))


def fit_catalog(item_master: Catalog, work_orders: pd.DataFrame, purchase_orders: pd.DataFrame,
                life_model: str = "weibull", min_failures: int = 3, min_orders: int = 5) -> tuple[Catalog, pd.DataFrame]:
    """Return a catalog with lives and lead times re-estimated from history, plus a report table.

    Parts with fewer than `min_failures` failures get an exponential life
    (shape 1, the safest assumption for a thin record). Lead-time spread is
    pooled across parts of the same order type when a part has fewer than
    `min_orders` orders; a part with no orders of a type keeps the item-master
    median.
    """
    wo = work_orders
    po = purchase_orders.copy()
    po["days"] = (po["received_at_h"] - po["ordered_at_h"]) / 24.0
    pooled_cv = {}
    for typ, d in po.groupby("type"):
        # pooled spread of log lead time around each part's own mean
        dev = d.groupby("sku")["days"].transform(lambda v: np.log(v) - np.log(v).mean())
        n_groups = d["sku"].nunique()
        dof = max(len(d) - n_groups, 1)
        s = sqrt(float((dev ** 2).sum()) / dof)
        pooled_cv[typ] = sqrt(exp(s * s) - 1.0)

    parts, rows = [], []
    for p in item_master.parts:
        w = wo[wo["sku"] == p.sku]
        t, ev, entry, n_unknown_age = usable_lives(w)
        n_fail = int(ev.sum())
        if life_model == "weibull" and n_fail >= min_failures:
            shape, scale = weibull_mle(t, ev, entry)
            how = "weibull"
        else:
            shape, scale = 1.0, exponential_mle(t, ev, entry)
            how = "exponential" if n_fail else "exponential (no failures: rule of one)"
        d = po[po["sku"] == p.sku]
        upd = dict(shape=shape, scale_h=scale)
        for typ, med_key in (("new_buy", "lead_days"), ("repair", "repair_tat_days")):
            dd = d.loc[d["type"] == typ, "days"].to_numpy()
            if typ == "repair" and not p.repairable:
                continue
            if len(dd):
                med, cv = lognormal_fit(dd)
                upd[med_key] = med
                if typ == "new_buy" or not p.repairable:
                    upd["lead_cv"] = cv if len(dd) >= min_orders and np.isfinite(cv) else pooled_cv.get(typ, p.lead_cv)
            elif typ == "new_buy":
                upd["lead_cv"] = pooled_cv.get("repair" if p.repairable else typ, p.lead_cv)
        if p.repairable:
            n_new = int((d["type"] == "new_buy").sum())
            n_all = len(d)
            upd["ber_prob"] = (n_new + 0.5) / (n_all + 1.0)
            if "lead_cv" not in upd or not (d["type"] == "new_buy").sum() >= min_orders:
                rep = d.loc[d["type"] == "repair", "days"].to_numpy()
                upd["lead_cv"] = lognormal_fit(rep)[1] if len(rep) >= min_orders else pooled_cv.get("repair", p.lead_cv)
        q = replace(p, **upd)
        parts.append(q)
        rows.append({"sku": p.sku, "failures": n_fail, "orders": len(d), "life_model": how,
                     "lives_dropped_unknown_age": n_unknown_age,
                     "shape": q.shape, "true_shape": p.shape, "scale_h": q.scale_h, "true_scale_h": p.scale_h,
                     "mean_life_h": q.mean_life_h, "true_mean_life_h": p.mean_life_h,
                     "lead_days": q.lead_days, "true_lead_days": p.lead_days,
                     "repair_tat_days": q.repair_tat_days, "true_repair_tat_days": p.repair_tat_days,
                     "ber_prob": q.ber_prob, "true_ber_prob": p.ber_prob})
    return Catalog(item_master.groups, parts, item_master.holding_rate, item_master.swap_cv), pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# CSV loaders
# ---------------------------------------------------------------------------
WO_REQUIRED = ["sku", "run_hours", "censored"]
PO_REQUIRED = ["sku", "type", "ordered_at", "received_at"]


def _hours(col: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(col):
        return col.astype(float)
    ts = pd.to_datetime(col, utc=True)
    return (ts - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds() / 3600.0


def load_history(work_orders_csv, purchase_orders_csv) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read CMMS/ERP exports. Times may be numbers (hours) or ISO timestamps."""
    wo = pd.read_csv(work_orders_csv)
    po = pd.read_csv(purchase_orders_csv)
    for c in WO_REQUIRED:
        if c not in wo:
            raise ValueError(f"work orders need column '{c}'")
    for c in PO_REQUIRED:
        if c not in po:
            raise ValueError(f"purchase orders need column '{c}'")
    if "run_hours_at_log_start" not in wo:
        wo["run_hours_at_log_start"] = 0.0
    bad = set(po["type"]) - {"repair", "new_buy"}
    if bad:
        raise ValueError(f"unknown purchase-order types: {sorted(bad)}")
    po["ordered_at_h"] = _hours(po["ordered_at"])
    po["received_at_h"] = _hours(po["received_at"])
    if (po["received_at_h"] < po["ordered_at_h"]).any():
        raise ValueError("a purchase order is received before it was ordered")
    return wo, po
