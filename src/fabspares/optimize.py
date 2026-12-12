"""Stocking policies: two planner rules of thumb and the system (marginal-analysis) approach.

All policies return a dict sku -> spares S for a one-for-one base-stock policy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

from .catalog import HOURS_PER_YEAR
from .metric import Analytic


# ---------------------------------------------------------------------------
# item approach: each part on its own
# ---------------------------------------------------------------------------
def fill_rate_policy(an: Analytic, target: float = 0.95, cap: int = 200) -> dict[str, int]:
    """Smallest S per part whose fill rate reaches `target` (the usual item-by-item rule)."""
    out = {}
    for sku in an.models:
        s = 0
        while an.fill_rate(sku, s) < target and s < cap:
            s += 1
        out[sku] = s
    return out


def abc_policy(an: Analytic, critical: float = 0.99, other: float = 0.90) -> dict[str, int]:
    """Criticality rule: higher fill-rate target for parts that can stop a no-slack group."""
    out = {}
    for sku, m in an.models.items():
        target = critical if an.cat.is_critical(m.part) else other
        out.update(fill_rate_policy_single(an, sku, target))
    return out


def fill_rate_policy_single(an: Analytic, sku: str, target: float, cap: int = 200) -> dict[str, int]:
    s = 0
    while an.fill_rate(sku, s) < target and s < cap:
        s += 1
    return {sku: s}


# ---------------------------------------------------------------------------
# system approach: marginal analysis on downtime cost per dollar
# ---------------------------------------------------------------------------
@dataclass
class GreedyResult:
    stock: dict[str, int]
    frontier: list[dict] = field(default_factory=list)  # one row per unit added


class _Objective:
    """Annual downtime cost of a stock vector, with fast 'add one unit of sku' deltas."""

    def __init__(self, an: Analytic, kind: str):
        if kind not in ("linear", "slack"):
            raise ValueError(kind)
        self.an, self.kind = an, kind

    def total(self, stock: dict[str, int]) -> float:
        rate = self.an.linear_cost_rate(stock) if self.kind == "linear" else self.an.slack_cost_rate(stock)
        return rate * HOURS_PER_YEAR

    def group_costs(self, stock: dict[str, int]) -> dict[str, float]:
        an = self.an
        return {g: an.group_cost_rate(g, an.group_down_pmf(g, stock)) * HOURS_PER_YEAR for g in an.cat.groups}

    def saving(self, stock: dict[str, int], sku: str, gcost: dict[str, float], delta: int = 1) -> float:
        """Annual downtime-cost reduction from changing stock[sku] by `delta`."""
        an = self.an
        s0, s1 = stock[sku], stock[sku] + delta
        if s1 < 0:
            return float("-inf")
        if self.kind == "linear":
            m = an.models[sku]
            d = an.ebo(sku, s0) - an.ebo(sku, s1)
            return HOURS_PER_YEAR * d * sum(an.cat.groups[g].cost_per_hour * w for g, w in m.share.items())
        out = 0.0
        for g in an.models[sku].share:
            new = an.group_cost_rate(g, an.group_down_pmf(g, stock, override=(sku, s1))) * HOURS_PER_YEAR
            out += gcost[g] - new
        return out


def marginal_analysis(
    an: Analytic,
    objective: str = "slack",
    budget: float | None = None,
    start: dict[str, int] | None = None,
    extend_to: float | None = None,
) -> GreedyResult:
    """Add one spare at a time, always the one with the largest downtime saving per dollar.

    Without a budget it stops where the next spare saves less than it costs to hold
    (the cost minimum). With `budget`, it keeps buying until nothing else fits.
    `extend_to` (dollars) keeps adding past the cost minimum to trace the frontier.
    """
    obj = _Objective(an, objective)
    h = an.cat.holding_rate
    stock = dict(start) if start else {sku: 0 for sku in an.models}
    gcost = obj.group_costs(stock) if objective == "slack" else {}
    down = obj.total(stock)
    inv = an.investment(stock)
    res = GreedyResult(stock)
    res.frontier.append({"step": 0, "sku": None, "investment": inv, "downtime_cost": down,
                         "total_cost": down + h * inv})
    step = 0
    while True:
        best, best_ratio, best_save = None, -1.0, 0.0
        for sku, m in an.models.items():
            c = m.part.unit_cost
            if budget is not None and inv + c > budget + 1e-6:
                continue
            sv = obj.saving(stock, sku, gcost)
            r = sv / c
            if r > best_ratio:
                best, best_ratio, best_save = sku, r, sv
        if best is None:
            break
        limit = extend_to if extend_to is not None else (budget if budget is not None else None)
        if limit is None and best_ratio <= h:
            break
        if limit is not None and inv >= limit:
            break
        if best_save <= 1e-9 and budget is None and extend_to is None:
            break
        stock[best] += 1
        step += 1
        inv += an.cat.part(best).unit_cost
        if objective == "slack":
            for g in an.models[best].share:
                gcost[g] = an.group_cost_rate(g, an.group_down_pmf(g, stock)) * HOURS_PER_YEAR
            down = sum(gcost.values())
        else:
            down -= best_save
        res.frontier.append({"step": step, "sku": best, "investment": inv, "downtime_cost": down,
                             "total_cost": down + h * inv})
    res.stock = stock
    return res


def min_cost_index(frontier: list[dict]) -> int:
    return min(range(len(frontier)), key=lambda i: frontier[i]["total_cost"])


def local_search(an: Analytic, stock: dict[str, int], objective: str = "slack", budget: float | None = None,
                 max_rounds: int = 50) -> tuple[dict[str, int], int]:
    """Polish a stock vector with +-1, +-2 and swap moves on total cost (or downtime under a budget).

    The +-2 moves matter in groups with slack: a first extra spare can save almost
    nothing while the second saves a lot, which a +-1 search cannot see.

    Returns the improved stock and the number of improving moves found. Used to
    check how far the greedy answer is from a local optimum.
    """
    obj = _Objective(an, objective)
    h = an.cat.holding_rate

    def value(st):
        inv = an.investment(st)
        if budget is not None and inv > budget + 1e-6:
            return float("inf")
        d = obj.total(st)
        return d if budget is not None else d + h * inv

    cur = dict(stock)
    best_v = value(cur)
    moves = 0
    skus = list(cur)
    for _ in range(max_rounds):
        improved = False
        cands = [(k, +1) for k in skus] + [(k, -1) for k in skus if cur[k] > 0]
        cands += [(k, +2) for k in skus] + [(k, -2) for k in skus if cur[k] > 1]
        cands += [((a, b), 0) for a, b in product(skus, skus) if a != b and cur[a] > 0]
        for c, d in cands:
            trial = dict(cur)
            if d == 0:
                a, b = c
                trial[a] -= 1
                trial[b] += 1
            else:
                trial[c] += d
            v = value(trial)
            if v < best_v - 1e-6:
                cur, best_v, improved = trial, v, True
                moves += 1
                break
        if not improved:
            break
    return cur, moves


def policy_set(an: Analytic) -> dict[str, dict[str, int]]:
    """The stocking policies compared in the benchmark."""
    lin = marginal_analysis(an, "linear")
    slk = marginal_analysis(an, "slack")
    return {
        "Fill rate 95% (each part)": fill_rate_policy(an, 0.95),
        "Criticality 99/90": abc_policy(an),
        "System, no slack (METRIC)": lin.stock,
        "System, slack-aware": slk.stock,
    }
