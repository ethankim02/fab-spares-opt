"""Load the tool-group and parts catalog and derive the planning quantities.

Everything is in hours unless a name says otherwise. Weibull lives are in
*operating* hours: a part only ages while its tool is up.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import exp, gamma, log, sqrt
from pathlib import Path

import pandas as pd

HOURS_PER_YEAR = 8760.0
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def lognormal_sigma(cv: float) -> float:
    """Log-space sigma of a lognormal with the given coefficient of variation."""
    return sqrt(log(1.0 + cv * cv))


def lognormal_mean(median: float, cv: float) -> float:
    s = lognormal_sigma(cv)
    return median * exp(0.5 * s * s)


@dataclass(frozen=True)
class Group:
    name: str
    n_tools: int
    slack: int
    cost_per_hour: float  # cost of one tool-hour lost *beyond* the slack


@dataclass(frozen=True)
class Part:
    sku: str
    name: str
    unit_cost: float
    shape: float          # Weibull beta
    scale_h: float        # Weibull eta, operating hours
    repairable: bool
    repair_tat_days: float
    ber_prob: float       # beyond economical repair -> buy new
    lead_days: float      # median new-buy lead time
    lead_cv: float
    swap_hours: float     # median hands-on time to swap the part once it is on hand
    expedite_prob: float
    expedite_days: float
    expedite_premium_frac: float
    usage: dict = field(default_factory=dict)  # group -> qty per tool

    @property
    def mean_life_h(self) -> float:
        return self.scale_h * gamma(1.0 + 1.0 / self.shape)

    @property
    def mean_lead_h(self) -> float:
        return lognormal_mean(self.lead_days, self.lead_cv) * 24.0

    @property
    def mean_repair_h(self) -> float:
        # repair turnaround uses the same spread as the new-buy lead time
        return lognormal_mean(self.repair_tat_days, self.lead_cv) * 24.0

    @property
    def mean_resupply_h(self) -> float:
        """Mean time a unit spends in the resupply pipeline after a demand."""
        if not self.repairable:
            return self.mean_lead_h
        return (1 - self.ber_prob) * self.mean_repair_h + self.ber_prob * self.mean_lead_h


@dataclass
class Catalog:
    groups: dict[str, Group]
    parts: list[Part]
    holding_rate: float = 0.20   # per year, share of unit cost
    swap_cv: float = 0.5

    @property
    def skus(self) -> list[str]:
        return [p.sku for p in self.parts]

    def part(self, sku: str) -> Part:
        for p in self.parts:
            if p.sku == sku:
                return p
        raise KeyError(sku)

    def installed(self, part: Part, group: str) -> int:
        return self.groups[group].n_tools * part.usage.get(group, 0)

    def demand_rate_h(self, part: Part, uptime: dict[str, float] | None = None) -> dict[str, float]:
        """Failures per hour of this part, split by tool group.

        Uses the renewal rate 1/mean-life per installed position, scaled by the
        fraction of time the tools are up (parts do not age while a tool is down).
        """
        out = {}
        for g in part.usage:
            u = 1.0 if uptime is None else uptime.get(g, 1.0)
            out[g] = self.installed(part, g) * u / part.mean_life_h
        return out

    def is_critical(self, part: Part) -> bool:
        """A part is 'critical' in the planner's ABC sense if any group it serves has no slack."""
        return any(self.groups[g].slack == 0 for g in part.usage)

    def scaled(self, *, lead=1.0, cost=1.0, life=1.0, holding_rate=None, new_buy_lead=1.0) -> "Catalog":
        """A copy with lead times, downtime costs or lives multiplied (for sensitivity runs).

        `lead` scales repair turnaround and new-buy lead time; `new_buy_lead` scales
        new buys only (a supplier disruption, as in SimConfig.disruption).
        """
        groups = {k: replace(g, cost_per_hour=g.cost_per_hour * cost) for k, g in self.groups.items()}
        parts = [
            replace(p, lead_days=p.lead_days * lead * new_buy_lead, repair_tat_days=p.repair_tat_days * lead,
                    scale_h=p.scale_h * life)
            for p in self.parts
        ]
        return Catalog(groups, parts, self.holding_rate if holding_rate is None else holding_rate, self.swap_cv)


def load_catalog(data_dir: Path | str = DATA_DIR) -> Catalog:
    data_dir = Path(data_dir)
    gdf = pd.read_csv(data_dir / "tool_groups.csv")
    pdf = pd.read_csv(data_dir / "parts.csv")
    udf = pd.read_csv(data_dir / "usage.csv")
    groups = {
        r.group: Group(r.group, int(r.n_tools), int(r.slack_tools), float(r.downtime_cost_per_hour))
        for r in gdf.itertuples()
    }
    usage: dict[str, dict[str, int]] = {}
    for r in udf.itertuples():
        if r.group not in groups:
            raise ValueError(f"usage row for unknown group {r.group}")
        usage.setdefault(r.sku, {})[r.group] = int(r.qty_per_tool)
    parts = []
    for r in pdf.itertuples():
        if r.sku not in usage:
            raise ValueError(f"part {r.sku} is not used by any tool group")
        parts.append(Part(
            sku=r.sku, name=r.name, unit_cost=float(r.unit_cost),
            shape=float(r.weibull_shape), scale_h=float(r.weibull_scale_h),
            repairable=bool(r.repairable), repair_tat_days=float(r.repair_tat_days),
            ber_prob=float(r.ber_prob), lead_days=float(r.lead_days_median), lead_cv=float(r.lead_cv),
            swap_hours=float(r.swap_hours), expedite_prob=float(r.expedite_prob),
            expedite_days=float(r.expedite_days), expedite_premium_frac=float(r.expedite_premium_frac),
            usage=usage[r.sku],
        ))
    unknown = set(usage) - {p.sku for p in parts}
    if unknown:
        raise ValueError(f"usage rows for unknown parts: {sorted(unknown)}")
    return Catalog(groups, parts)
