"""Measure each part's resupply-pipeline distribution in simulation.

Under one-for-one replenishment the number of units in resupply depends on the
shelf stock only through tool downtime: a tool waiting for a part does not age
its other parts, so demand slows a little when stock is short. One run with ample
stock therefore gives the pipeline distribution for every stock level to a good
approximation (the model check in the benchmark, predicted vs simulated line-down
cost, is within 1-2% for the plans that matter). Feeding it to the analytic model
replaces Palm's Poisson assumption, which overstates the tail for wear-out parts.

The two-moment smoothing has hard support when the fit is binomial: it gives zero
probability to more than n units in resupply (n = 11 for the edge ring). That is
reasonable in steady state and wrong under a supply shock, which is one reason
for the separate disruption scenario (metric.ScenarioAnalytic).
"""
from __future__ import annotations

import numpy as np

from .catalog import Catalog
from .sim import SimConfig, simulate

AMPLE = 200


def measured_pipelines(cat: Catalog, seeds, years: float = 10.0) -> dict[str, np.ndarray]:
    stock = {p.sku: AMPLE for p in cat.parts}
    tot: dict[str, np.ndarray] = {}
    for seed in seeds:
        r = simulate(cat, stock, seed, SimConfig(years=years, warmup_years=1.0))
        for sku, arr in r.pipeline_time.items():
            tot[sku] = tot.get(sku, 0) + arr
    out = {}
    for sku, arr in tot.items():
        nz = np.nonzero(arr)[0]
        last = int(nz[-1]) if len(nz) else 0
        pmf = arr[: last + 2] / arr.sum()
        out[sku] = pmf
    return out


def two_moment(pmf: np.ndarray) -> np.ndarray:
    """Smooth a measured pipeline distribution by matching its mean and variance.

    Variance below the mean (regular wear-out demand) -> binomial; above -> negative
    binomial; equal -> Poisson. The tail of a raw histogram from a finite run is
    noisy exactly where stocking decisions are made; a two-parameter fit is not.
    """
    from .metric import pipeline_pmf
    from scipy import stats

    k = np.arange(len(pmf))
    mean = float(np.dot(k, pmf))
    var = float(np.dot((k - mean) ** 2, pmf))
    if mean <= 0:
        return pmf
    vmr = var / mean
    if vmr >= 1.0:
        return pipeline_pmf(mean, vmr)
    n = max(int(round(mean / (1.0 - vmr))), int(np.ceil(mean)) + 1)
    p = mean / n
    return stats.binom.pmf(np.arange(n + 1), n, p)


def pipeline_stats(pipes: dict[str, np.ndarray]) -> dict[str, tuple[float, float]]:
    out = {}
    for sku, pmf in pipes.items():
        k = np.arange(len(pmf))
        m = float(np.dot(k, pmf))
        v = float(np.dot((k - m) ** 2, pmf))
        out[sku] = (m, v / m if m > 0 else float("nan"))
    return out
