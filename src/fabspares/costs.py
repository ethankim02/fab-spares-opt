"""Cost model: holding, ordering and line-down cost, all explicit inputs."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Costs:
    part_cost: float
    holding_rate_per_year: float
    order_cost: float
    line_down_per_hour: float
    mttr_hours: float = 6.0

    @classmethod
    def from_config(cls, c: dict, family: int) -> "Costs":
        return cls(float(c["part_cost"][family]), float(c["holding_rate_per_year"]),
                   float(c["order_cost"]), float(c["line_down_per_hour"]),
                   float(c.get("mttr_hours", 6.0)))

    @property
    def holding_per_unit_day(self) -> float:
        return self.part_cost * self.holding_rate_per_year / 365.0

    @property
    def downtime_per_day(self) -> float:
        return self.line_down_per_hour * 24.0

    def annual(self, holding_unit_days, backorder_days, n_orders, years):
        """Annualized cost components. The purchase price of consumed parts is
        left out: in the long run every policy buys the same number of parts.
        The swap time (MTTR) is also left out: it is the same for every policy;
        only the time a tool waits for a missing part is charged."""
        holding = self.holding_per_unit_day * holding_unit_days / years
        ordering = self.order_cost * n_orders / years
        downtime = self.downtime_per_day * backorder_days / years
        return holding, ordering, downtime
