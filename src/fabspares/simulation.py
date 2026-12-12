"""Event-driven simulation of one part family under one reorder policy.

Each demand is one tool needing one part. If a unit is on the shelf it is
used at once; otherwise the tool waits (a backorder) until the next unit
arrives, first come first served. Orders arrive after an independently drawn
lead time (they may cross). Statistics are collected after a warm-up period.
"""
from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass
class SimStats:
    holding_unit_days: float = 0.0   # integral of on-hand stock over time
    backorder_days: float = 0.0      # integral of waiting tools over time
    n_orders: int = 0
    units_ordered: int = 0
    n_demands: int = 0
    n_stockouts: int = 0             # demands that found the shelf empty
    years: float = 0.0

    @property
    def fill_rate(self) -> float:
        return 1.0 - self.n_stockouts / self.n_demands if self.n_demands else 1.0


def simulate(demand_t: np.ndarray, policy, leadtimes: np.ndarray,
             horizon_days: float, warmup_days: float = 0.0) -> SimStats:
    st = SimStats(years=(horizon_days - warmup_days) / 365.0)
    on_hand = policy.initial_stock
    position = on_hand
    waiting: deque[float] = deque()
    pipeline: list[tuple[float, int]] = []   # (arrival time, units)
    n_lt = 0
    t_prev = 0.0
    i, n_dem = 0, len(demand_t)

    def advance(t: float) -> None:
        nonlocal t_prev
        lo = max(t_prev, warmup_days)
        if t > lo:
            st.holding_unit_days += on_hand * (t - lo)
            st.backorder_days += len(waiting) * (t - lo)
        t_prev = t

    while True:
        t_dem = demand_t[i] if i < n_dem else np.inf
        t_arr = pipeline[0][0] if pipeline else np.inf
        t = min(t_dem, t_arr)
        if t >= horizon_days:
            break
        advance(t)
        counted = t >= warmup_days
        if t_arr <= t_dem:
            _, units = heapq.heappop(pipeline)
            for _ in range(units):
                if waiting:
                    waiting.popleft()
                else:
                    on_hand += 1
            continue
        i += 1
        if counted:
            st.n_demands += 1
        if on_hand > 0:
            on_hand -= 1
        else:
            waiting.append(t)
            if counted:
                st.n_stockouts += 1
        position -= 1
        q = policy.order_qty(position)
        if q > 0:
            if n_lt >= len(leadtimes):
                raise RuntimeError("ran out of pre-drawn lead times")
            heapq.heappush(pipeline, (t + float(leadtimes[n_lt]), q))
            n_lt += 1
            position += q
            if counted:
                st.n_orders += 1
                st.units_ordered += q
    advance(horizon_days)
    return st
