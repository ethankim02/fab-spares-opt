"""Continuous-review reorder policies, all expressed as (reorder point s, rule).

* BaseStock(S): one-for-one replenishment, i.e. (S-1, S). The usual policy
  for slow-moving, expensive spares.
* MinMax(s, S): when inventory position <= s, order up to S.
* ReorderQty(s, Q): when inventory position <= s, order Q (or a multiple of Q
  large enough to bring the position back above s).

Inventory position = on hand + on order - backordered.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class MinMax:
    s: int
    S: int

    def __post_init__(self):
        if not (-1 <= self.s < self.S):
            raise ValueError(f"need -1 <= s < S, got s={self.s}, S={self.S}")

    @property
    def initial_stock(self) -> int:
        return self.S

    def order_qty(self, position: int) -> int:
        return self.S - position if position <= self.s else 0

    @property
    def name(self) -> str:
        return f"(s,S)=({self.s},{self.S})"


@dataclass(frozen=True)
class BaseStock(MinMax):
    def __init__(self, S: int):
        object.__setattr__(self, "s", S - 1)
        object.__setattr__(self, "S", S)
        if S < 0:
            raise ValueError("S must be >= 0")

    def order_qty(self, position: int) -> int:
        return self.S - position if position < self.S else 0

    @property
    def name(self) -> str:
        return f"base stock S={self.S}"


@dataclass(frozen=True)
class ReorderQty:
    s: int
    Q: int

    def __post_init__(self):
        if self.Q < 1 or self.s < -1:
            raise ValueError("need Q >= 1 and s >= -1")

    @property
    def initial_stock(self) -> int:
        return self.s + self.Q

    def order_qty(self, position: int) -> int:
        if position > self.s:
            return 0
        return self.Q * math.ceil((self.s + 1 - position) / self.Q)

    @property
    def name(self) -> str:
        return f"(s,Q)=({self.s},{self.Q})"
