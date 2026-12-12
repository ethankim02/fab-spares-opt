"""From SECOM yield-fail lots to part-replacement events.

SECOM records one row per lot with a pass/fail line-test result; it does not
record equipment failures or part swaps. The mapping below is therefore a set
of explicit assumptions (A1-A4 in configs/base.yaml), each one a parameter so
that analysis.py can measure how much the recommended policy depends on it.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def excursions(labels: pd.DataFrame, merge_window_h: float) -> pd.DataFrame:
    """A1: group fail lots into excursions.

    A fail lot that comes less than ``merge_window_h`` hours after the previous
    fail lot belongs to the same excursion. Returns one row per excursion with
    its start time, number of fail lots and the row index of its first lot.
    """
    fails = labels[labels["fail"]].sort_values("ts")
    gap_h = fails["ts"].diff().dt.total_seconds() / 3600.0
    new = gap_h.isna() | (gap_h >= merge_window_h)
    exc_id = new.cumsum().to_numpy() - 1
    out = (pd.DataFrame({"exc": exc_id, "ts": fails["ts"].to_numpy(),
                         "row": fails.index.to_numpy()})
           .groupby("exc")
           .agg(ts=("ts", "first"), n_fail_lots=("ts", "size"), first_row=("row", "first"))
           .reset_index(drop=True))
    return out


def usable_features(X: pd.DataFrame, max_missing: float = 0.5) -> list[str]:
    """Drop sensors that are mostly missing or constant."""
    keep = (X.isna().mean() <= max_missing) & (X.std(skipna=True) > 0)
    return list(X.columns[keep])


def robust_z(X: pd.DataFrame, labels: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """|x - median(pass)| / (1.4826 * MAD(pass)), per sensor; NaN where MAD is 0."""
    passing = X.loc[~labels["fail"].to_numpy(), cols]
    med = passing.median()
    mad = (passing - med).abs().median() * 1.4826
    mad = mad.where(mad > 0)
    return ((X[cols] - med) / mad).abs()


def sensor_blocks(cols: list[str], n_families: int) -> list[list[str]]:
    """Split the usable sensors into contiguous column blocks, one per family."""
    return [list(b) for b in np.array_split(np.array(cols), n_families)]


def attribute(X: pd.DataFrame, labels: pd.DataFrame, exc: pd.DataFrame,
              n_families: int, method: str, seed: int = 0) -> np.ndarray:
    """A3: part family (0..n_families-1) charged for each excursion."""
    if method == "uniform":
        return np.random.default_rng(seed).integers(0, n_families, size=len(exc))
    if method != "max_z":
        raise ValueError(method)
    cols = usable_features(X)
    z = robust_z(X, labels, cols)
    blocks = sensor_blocks(cols, n_families)
    rows = exc["first_row"].to_numpy()
    # score of a block for a lot: 95th percentile of its sensors' |z|
    scores = np.column_stack([
        np.nanpercentile(z.loc[rows, b].to_numpy(), 95, axis=1) for b in blocks
    ])
    return np.nanargmax(np.nan_to_num(scores, nan=-1.0), axis=1)


@dataclass
class EventLog:
    """Excursions placed on a day grid: what the demand models resample."""
    day: np.ndarray        # integer day index from the first SECOM day
    t_in_day: np.ndarray   # fraction of the day at which the excursion starts
    family: np.ndarray
    n_days: int            # length of the observation window in days
    n_families: int

    def daily_counts(self, family: int | None = None) -> np.ndarray:
        m = np.ones_like(self.day, bool) if family is None else self.family == family
        return np.bincount(self.day[m], minlength=self.n_days)


def build_event_log(labels: pd.DataFrame, X: pd.DataFrame, mapping: dict) -> EventLog:
    exc = excursions(labels, mapping["merge_window_h"])
    fam = attribute(X, labels, exc, mapping["n_families"], mapping["attribution"],
                    seed=mapping.get("seed", 0))
    t0 = labels["ts"].min().normalize()
    t_end = labels["ts"].max().normalize()
    days_f = (exc["ts"] - t0).dt.total_seconds().to_numpy() / 86400.0
    day = np.floor(days_f).astype(int)
    return EventLog(day=day, t_in_day=days_f - day, family=np.asarray(fam, int),
                    n_days=int((t_end - t0).days) + 1, n_families=mapping["n_families"])


def dispersion_index(counts: np.ndarray) -> float:
    """Variance / mean of counts; 1 for a Poisson process, >1 when events cluster."""
    m = counts.mean()
    return float(counts.var(ddof=1) / m) if m > 0 else float("nan")


class DemandModel:
    """Generates replacement-demand times (in days) for one family.

    ``bootstrap``: resample whole ``block_days``-day blocks of the SECOM
    calendar, circularly (keeps the clustering of excursions), then keep each excursion
    with probability p_replace (A2).
    ``poisson``: homogeneous Poisson process with the same mean rate.
    """

    def __init__(self, log: EventLog, p_replace: float, model: str = "bootstrap",
                 block_days: int = 7):
        if not 0 <= p_replace <= 1:
            raise ValueError("p_replace must be in [0, 1]")
        self.log, self.p, self.model, self.block = log, p_replace, model, block_days

    def rate_per_day(self, family: int) -> float:
        return self.p * np.sum(self.log.family == family) / self.log.n_days

    def sample(self, rng: np.random.Generator, family: int, horizon_days: float) -> np.ndarray:
        if self.model == "poisson":
            n = rng.poisson(self.rate_per_day(family) * horizon_days)
            return np.sort(rng.uniform(0, horizon_days, n))
        if self.model != "bootstrap":
            raise ValueError(self.model)
        log = self.log
        m = log.family == family
        ev_day, ev_t = log.day[m], log.t_in_day[m]
        # circular block bootstrap: a block may wrap from the last SECOM day to
        # the first, so every day is drawn equally often (no edge bias)
        n_blocks = int(np.ceil(horizon_days / self.block))
        starts = rng.integers(0, log.n_days, size=n_blocks)
        times = []
        for k, s in enumerate(starts):
            offset = (ev_day - s) % log.n_days
            sel = offset < self.block
            times.append(k * self.block + offset[sel] + ev_t[sel])
        t = np.concatenate(times) if times else np.empty(0)
        t = t[rng.random(t.size) < self.p]
        return np.sort(t[t < horizon_days])
