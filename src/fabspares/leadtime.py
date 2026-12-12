"""Supplier lead-time model (synthetic: no public lead-time data for these parts)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LeadTime:
    dist: str = "lognormal"     # lognormal | gamma | deterministic
    median_days: float = 14.0
    cv: float = 0.5

    @classmethod
    def from_config(cls, c: dict) -> "LeadTime":
        return cls(c["dist"], float(c["median_days"]), float(c["cv"]))

    def sample(self, rng: np.random.Generator, n: int) -> np.ndarray:
        if self.dist == "deterministic" or self.cv == 0:
            return np.full(n, self.median_days)
        if self.dist == "lognormal":
            sigma = np.sqrt(np.log1p(self.cv ** 2))
            return rng.lognormal(np.log(self.median_days), sigma, n)
        if self.dist == "gamma":
            k = 1.0 / self.cv ** 2
            # scale the gamma so that its median equals median_days
            from scipy.stats import gamma
            scale = self.median_days / gamma.median(k)
            return rng.gamma(k, scale, n)
        raise ValueError(self.dist)

    def mean_days(self) -> float:
        if self.dist == "lognormal" and self.cv > 0:
            return self.median_days * np.sqrt(1 + self.cv ** 2)
        if self.dist == "gamma" and self.cv > 0:
            from scipy.stats import gamma
            k = 1.0 / self.cv ** 2
            return k * self.median_days / gamma.median(k)
        return self.median_days
