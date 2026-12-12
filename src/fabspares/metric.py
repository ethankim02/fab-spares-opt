"""Steady-state analytic model of a one-for-one (S-1, S) spares system.

The building block is Palm's theorem: when failures arrive as a Poisson process
and every failed unit spends an independent random time in resupply (repair or
purchase), the number of units in the pipeline is Poisson with mean
`demand rate x mean resupply time`, whatever the shape of the resupply-time
distribution. With S spares on the shelf, the number of tools waiting for that
part is the backorder count B = max(0, X - S) (Sherbrooke's METRIC).

Two cost views are provided:

* ``linear``: every backorder costs its group's full downtime rate (the classic
  METRIC objective, separable by part).
* ``slack``: tool groups have spare capacity; output is only lost when more tools
  are down than the group's slack. The cost is c_g * E[max(0, D_g - slack_g)],
  where D_g = tools in hands-on repair + tools waiting for any part. This couples
  parts that serve the same group.

An optional variance-to-mean ratio (VMR > 1) swaps the Poisson pipeline for a
negative binomial, the VARI-METRIC way to allow for lumpy demand.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

from .catalog import HOURS_PER_YEAR, Catalog, Part, lognormal_mean


def pipeline_pmf(mean: float, vmr: float = 1.0, kmax: int | None = None) -> np.ndarray:
    """pmf of units in resupply, on 0..kmax (tail mass folded into the last cell)."""
    if kmax is None:
        kmax = int(mean + 12 * np.sqrt(max(mean, 1e-9) * max(vmr, 1.0)) + 25)
    k = np.arange(kmax + 1)
    if mean <= 0:
        p = np.zeros(kmax + 1)
        p[0] = 1.0
        return p
    if vmr <= 1.0 + 1e-9:
        p = stats.poisson.pmf(k, mean)
    else:
        # negative binomial with the given mean and variance = vmr * mean
        n = mean / (vmr - 1.0)
        prob = 1.0 / vmr
        p = stats.nbinom.pmf(k, n, prob)
    p[-1] += max(0.0, 1.0 - p.sum())
    return p


def backorder_pmf(pmf: np.ndarray, s: int) -> np.ndarray:
    """pmf of B = max(0, X - s)."""
    if s <= 0:
        return pmf.copy()
    if s >= len(pmf):
        out = np.zeros(1)
        out[0] = 1.0
        return out
    out = pmf[s:].copy()
    out[0] += pmf[:s].sum()
    return out


def ebo(pmf: np.ndarray, s: int) -> float:
    """Expected backorders E[max(0, X - s)]."""
    b = backorder_pmf(pmf, s)
    return float(np.dot(np.arange(len(b)), b))


def fill_rate(pmf: np.ndarray, s: int) -> float:
    """Share of demands met from the shelf: P(X <= s - 1) (arrivals see time averages)."""
    if s <= 0:
        return 0.0
    return float(pmf[: min(s, len(pmf))].sum())


def thin(pmf: np.ndarray, w: float) -> np.ndarray:
    """pmf of a binomial thinning of a count with pmf `pmf` (keep each unit with prob w)."""
    if w >= 1.0 - 1e-12:
        return pmf.copy()
    n = len(pmf)
    out = np.zeros(n)
    for b in range(n):
        if pmf[b] == 0.0:
            continue
        out[: b + 1] += pmf[b] * stats.binom.pmf(np.arange(b + 1), b, w)
    return out


def _conv_capped(a: np.ndarray, b: np.ndarray, cap: int) -> np.ndarray:
    c = np.convolve(a, b)
    if len(c) > cap + 1:
        c[cap] += c[cap + 1 :].sum()
        c = c[: cap + 1]
    return c


@dataclass
class PartModel:
    part: Part
    rate_h: float                 # total failures per hour
    share: dict[str, float]       # group -> share of failures
    pipeline: np.ndarray          # pmf of units in resupply

    def bo_pmf_by_group(self, s: int) -> dict[str, np.ndarray]:
        b = backorder_pmf(self.pipeline, s)
        return {g: thin(b, w) for g, w in self.share.items()}


class Analytic:
    """Evaluate a stock vector S (dict sku -> spares) on the steady-state model."""

    def __init__(self, cat: Catalog, vmr: float = 1.0, uptime: dict[str, float] | None = None,
                 pipelines: dict[str, np.ndarray] | None = None):
        """`pipelines` (sku -> pmf of units in resupply) replaces the Poisson pipeline,
        e.g. with the distribution measured in a calibration simulation."""
        self.cat = cat
        self.vmr = vmr
        self.uptime = uptime
        self.models: dict[str, PartModel] = {}
        repair_mean = {g: 0.0 for g in cat.groups}
        for p in cat.parts:
            by_g = cat.demand_rate_h(p, uptime)
            lam = sum(by_g.values())
            share = {g: r / lam for g, r in by_g.items()}
            if pipelines is not None and p.sku in pipelines:
                pipe = np.asarray(pipelines[p.sku], dtype=float)
                pipe = pipe / pipe.sum()
            else:
                pipe = pipeline_pmf(lam * p.mean_resupply_h, vmr)
            self.models[p.sku] = PartModel(p, lam, share, pipe)
            swap_mean = lognormal_mean(p.swap_hours, cat.swap_cv)
            for g, r in by_g.items():
                repair_mean[g] += r * swap_mean
        # tools in hands-on repair: an M/G/inf count, Poisson by the same argument as Palm
        self.repair_pmf = {
            g: pipeline_pmf(m, 1.0, kmax=cat.groups[g].n_tools) for g, m in repair_mean.items()
        }
        self.repair_mean = repair_mean
        self._bo_cache: dict[tuple[str, int], dict[str, np.ndarray]] = {}

    # ---- per-part quantities -------------------------------------------------
    def bo_by_group(self, sku: str, s: int) -> dict[str, np.ndarray]:
        key = (sku, s)
        if key not in self._bo_cache:
            self._bo_cache[key] = self.models[sku].bo_pmf_by_group(s)
        return self._bo_cache[key]

    def ebo(self, sku: str, s: int) -> float:
        return ebo(self.models[sku].pipeline, s)

    def fill_rate(self, sku: str, s: int) -> float:
        return fill_rate(self.models[sku].pipeline, s)

    def demand_per_year(self, sku: str) -> float:
        return self.models[sku].rate_h * HOURS_PER_YEAR

    def pipeline_mean(self, sku: str) -> float:
        m = self.models[sku]
        return m.rate_h * m.part.mean_resupply_h

    # ---- group quantities ----------------------------------------------------
    def group_down_pmf(self, group: str, stock: dict[str, int], override: tuple[str, int] | None = None) -> np.ndarray:
        cap = self.cat.groups[group].n_tools
        dist = self.repair_pmf[group]
        for p in self.cat.parts:
            if group not in p.usage:
                continue
            s = stock[p.sku]
            if override is not None and override[0] == p.sku:
                s = override[1]
            dist = _conv_capped(dist, self.bo_by_group(p.sku, s)[group], cap)
        return dist

    def group_cost_rate(self, group: str, dist: np.ndarray) -> float:
        g = self.cat.groups[group]
        k = np.arange(len(dist))
        return g.cost_per_hour * float(np.dot(np.maximum(0, k - g.slack), dist))

    def linear_cost_rate(self, stock: dict[str, int]) -> float:
        rate = sum(self.cat.groups[g].cost_per_hour * m for g, m in self.repair_mean.items())
        for sku, s in stock.items():
            for g, w in self.models[sku].share.items():
                rate += self.cat.groups[g].cost_per_hour * w * self.ebo(sku, s)
        return rate

    def slack_cost_rate(self, stock: dict[str, int]) -> float:
        return sum(self.group_cost_rate(g, self.group_down_pmf(g, stock)) for g in self.cat.groups)

    # ---- whole-system summary --------------------------------------------------
    def investment(self, stock: dict[str, int]) -> float:
        return sum(self.cat.part(k).unit_cost * s for k, s in stock.items())

    def evaluate(self, stock: dict[str, int]) -> dict:
        inv = self.investment(stock)
        hold = self.cat.holding_rate * inv
        down_slack = self.slack_cost_rate(stock) * HOURS_PER_YEAR
        down_lin = self.linear_cost_rate(stock) * HOURS_PER_YEAR
        waiting = sum(self.ebo(k, s) for k, s in stock.items())
        demand = sum(self.demand_per_year(k) for k in stock)
        filled = sum(self.demand_per_year(k) * self.fill_rate(k, s) for k, s in stock.items())
        return {
            "investment": inv,
            "holding_cost": hold,
            "downtime_cost": down_slack,
            "downtime_cost_linear": down_lin,
            "total_cost": hold + down_slack,
            "tools_waiting": waiting,
            "waiting_tool_hours_per_year": waiting * HOURS_PER_YEAR,
            "fill_rate": filled / demand if demand else 1.0,
        }


class ScenarioAnalytic(Analytic):
    """Expected cost over fab-wide scenarios, e.g. "normal supply" and "supplier disruption".

    Each scenario is an Analytic model of the same catalog structure (same parts and
    groups) with different pipelines. A scenario hits every part at once, so the
    expected line-down cost is the weighted sum of each scenario's cost; because a
    group's cost is linear in its down-tool distribution, mixing the per-scenario
    group distributions gives exactly that weighted sum of steady states. A real
    shock is short and transient (the fab enters and leaves it with stock and
    orders in flight), so the steady-state mixture is an approximation of it. Investment, demand and the
    item quantities reported for a plan come from the first (base) scenario.
    """

    def __init__(self, scenarios: list[tuple[float, Analytic]]):
        w = np.array([x for x, _ in scenarios], dtype=float)
        if np.any(w < 0) or not np.isclose(w.sum(), 1.0):
            raise ValueError("scenario weights must be non-negative and sum to 1")
        base = scenarios[0][1]
        self.cat, self.vmr, self.uptime = base.cat, base.vmr, base.uptime
        self.models, self.repair_pmf, self.repair_mean = base.models, base.repair_pmf, base.repair_mean
        self._bo_cache = base._bo_cache
        self.scenarios = [(float(x), a) for x, a in scenarios]

    def group_down_pmf(self, group, stock, override=None):
        out = None
        for w, a in self.scenarios:
            d = w * a.group_down_pmf(group, stock, override)
            if out is None:
                out = d
            else:
                n = max(len(out), len(d))
                out = np.pad(out, (0, n - len(out))) + np.pad(d, (0, n - len(d)))
        return out

    def linear_cost_rate(self, stock):
        return sum(w * a.linear_cost_rate(stock) for w, a in self.scenarios)

    def ebo(self, sku, s):
        return sum(w * a.ebo(sku, s) for w, a in self.scenarios)

    def fill_rate(self, sku, s):
        return sum(w * a.fill_rate(sku, s) for w, a in self.scenarios)
