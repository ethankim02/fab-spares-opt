"""Policy evaluation, optimization, comparison and sensitivity analysis.

Every policy for a family is evaluated on the same replications (common
random numbers: same demand stream, same lead-time draw for the k-th order).
Parameters are chosen on one set of replications ("tune") and the chosen
policies are scored on an independent set ("test"), so the reported costs
carry no optimization bias.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy import stats

from .costs import Costs
from .data import load_features, load_labels
from .leadtime import LeadTime
from .policies import BaseStock, MinMax, ReorderQty
from .reliability import DemandModel, EventLog, build_event_log
from .simulation import simulate

TUNE, TEST = 0, 1


@lru_cache(maxsize=4)
def _raw(raw_dir: str):
    return load_labels(raw_dir), load_features(raw_dir)


def event_log(cfg: dict) -> EventLog:
    labels, X = _raw(cfg["data"]["raw_dir"])
    return build_event_log(labels, X, cfg["mapping"])


@dataclass
class Scenario:
    """Everything needed to simulate one family: demand, lead times, costs."""
    cfg: dict
    log: EventLog

    @classmethod
    def from_config(cls, cfg: dict) -> "Scenario":
        return cls(cfg, event_log(cfg))

    @property
    def demand(self) -> DemandModel:
        d = self.cfg["demand"]
        return DemandModel(self.log, self.cfg["mapping"]["p_replace"], d["model"], d["block_days"])

    def costs(self, family: int) -> Costs:
        return Costs.from_config(self.cfg["costs"], family)

    @property
    def leadtime(self) -> LeadTime:
        return LeadTime.from_config(self.cfg["leadtime"])

    def streams(self, family: int, which: int, demand: DemandModel | None = None):
        """Replications: list of (demand times, lead-time draws). Seeds depend
        only on (seed, family, tune/test, replication), so two scenarios that
        differ in one parameter still share randomness where they can."""
        sim = self.cfg["simulation"]
        demand = demand or self.demand
        out = []
        for r in range(sim["replications"]):
            ss = np.random.SeedSequence([sim["seed"], family, which, r])
            rd, rl = (np.random.default_rng(s) for s in ss.spawn(2))
            out.append((demand.sample(rd, family, sim["horizon_days"]),
                        self.leadtime.sample(rl, 4000)))
        return out


def evaluate(scn: Scenario, family: int, policy, streams) -> pd.DataFrame:
    sim, c = scn.cfg["simulation"], scn.costs(family)
    rows = []
    for r, (dem, lts) in enumerate(streams):
        st = simulate(dem, policy, lts, sim["horizon_days"], sim["warmup_days"])
        h, o, d = c.annual(st.holding_unit_days, st.backorder_days, st.n_orders, st.years)
        rows.append(dict(rep=r, holding=h, ordering=o, downtime=d, total=h + o + d,
                         fill_rate=st.fill_rate, n_demands=st.n_demands,
                         n_stockouts=st.n_stockouts, n_orders=st.n_orders / st.years,
                         wait_days=st.backorder_days / st.years))
    return pd.DataFrame(rows)


def grid(kind: str, s_max: int = 40, q_max: int = 12):
    if kind == "base_stock":
        return [BaseStock(S) for S in range(0, s_max + 1)]
    if kind == "min_max":
        # S = s + 1 is base stock, so this grid contains the base-stock grid
        return [MinMax(s, S) for s in range(-1, s_max) for S in range(s + 1, min(s + 2 + q_max, s_max + 1))]
    if kind == "reorder_qty":
        return [ReorderQty(s, Q) for s in range(-1, s_max) for Q in range(2, q_max + 1)
                if s + Q <= s_max + q_max]
    raise ValueError(kind)


def optimize(scn: Scenario, family: int, kind: str, streams) -> tuple[object, pd.DataFrame]:
    """Grid search on the given replications; returns best policy and the curve."""
    rows = []
    for p in grid(kind):
        ev = evaluate(scn, family, p, streams)
        rows.append(dict(policy=p, name=p.name, **ev.drop(columns="rep").mean().to_dict()))
    curve = pd.DataFrame(rows)
    best = curve.loc[curve["total"].idxmin(), "policy"]
    if getattr(best, "S", 0) >= max(getattr(p, "S", 0) for p in curve["policy"]):
        raise RuntimeError(f"optimum {best.name} is on the edge of the {kind} grid: widen it")
    return best, curve


def poisson_service_base_stock(rate_per_day: float, lead_days: float, target: float = 0.95) -> int:
    """Textbook rule: smallest S with P(lead-time demand <= S-1) >= target,
    assuming Poisson demand and a fixed lead time (= fill rate under Palm)."""
    if rate_per_day * lead_days <= 0:
        return 0   # no demand: nothing to stock
    S = 0
    while stats.poisson.cdf(S - 1, rate_per_day * lead_days) < target:
        S += 1
    return S


def paired_ci(diff: np.ndarray) -> tuple[float, float]:
    """Mean and 95% t half-width of paired differences."""
    diff = np.asarray(diff, float)
    if len(diff) < 2 or np.allclose(diff, diff[0]):
        return float(diff.mean()), 0.0
    return float(diff.mean()), float(stats.t.ppf(0.975, len(diff) - 1) * diff.std(ddof=1) / np.sqrt(len(diff)))


def compare_policies(scn: Scenario) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Per family: baselines and cost-optimal policies, tuned on TUNE, scored on TEST.

    Returns (per-rep results on TEST, cost curves of base stock on TUNE, chosen policies).
    """
    lt_mean = scn.leadtime.mean_days()
    out, curves, chosen = [], [], {}
    for f in range(scn.log.n_families):
        tune, test = scn.streams(f, TUNE), scn.streams(f, TEST)
        rate = scn.demand.rate_per_day(f)
        cands = {
            "One spare on the shelf": BaseStock(1),
            "Poisson 95% service rule": BaseStock(poisson_service_base_stock(rate, lt_mean)),
        }
        best_bs, curve = optimize(scn, f, "base_stock", tune)
        curves.append(curve.assign(family=f))
        cands["Cost-optimal base stock"] = best_bs
        # with one-unit demands (s,S) and (s, Q=S-s) are the same policy
        # (tests/test_simulation.py), so one search covers both
        cands["Cost-optimal (s,S)"] = optimize(scn, f, "min_max", tune)[0]
        # what you would pick if you assumed Poisson demand (ignoring clustering)
        if scn.demand.model == "bootstrap":
            pois = DemandModel(scn.log, scn.demand.p, "poisson")
            cands["Base stock tuned on Poisson demand"] = optimize(
                scn, f, "base_stock", scn.streams(f, TUNE, pois))[0]
        for label, p in cands.items():
            chosen[(f, label)] = p
            out.append(evaluate(scn, f, p, test).assign(family=f, policy=label, params=p.name))
    return pd.concat(out, ignore_index=True), pd.concat(curves, ignore_index=True), chosen


def optimal_base_stock_cost(scn: Scenario, family: int, base_policy=None):
    """Re-optimize base stock under scn (TUNE), score it and base_policy on TEST."""
    tune, test = scn.streams(family, TUNE), scn.streams(family, TEST)
    best, _ = optimize(scn, family, "base_stock", tune)
    ev_best = evaluate(scn, family, best, test)
    ev_base = evaluate(scn, family, base_policy, test) if base_policy is not None else None
    return best, ev_best, ev_base


def sensitivity(base_cfg: dict, settings: list[tuple[str, str, object]], base_policies: dict,
                with_overrides) -> pd.DataFrame:
    """One assumption at a time. For each setting and family: the re-optimized
    base-stock level, its cost, and the regret of keeping the base-case policy
    (cost of base-case S under the new assumption minus the new optimum,
    paired over the same TEST replications)."""
    rows = []
    for group, key, value in settings:
        cfg = with_overrides(base_cfg, **{key: value})
        scn = Scenario.from_config(cfg)
        for f in range(scn.log.n_families):
            best, ev_best, ev_base = optimal_base_stock_cost(scn, f, base_policies[f])
            reg, reg_hw = paired_ci(ev_base["total"].to_numpy() - ev_best["total"].to_numpy())
            rows.append(dict(group=group, param=key, value=value, family=f,
                             demand_per_year=scn.demand.rate_per_day(f) * 365,
                             S_opt=best.S, cost_opt=ev_best["total"].mean(),
                             fill_opt=ev_best["fill_rate"].mean(),
                             S_base=base_policies[f].S, cost_base_policy=ev_base["total"].mean(),
                             fill_base_policy=ev_base["fill_rate"].mean(),
                             regret=reg, regret_hw=reg_hw))
    return pd.DataFrame(rows)


def robust_analysis(base_cfg: dict, settings: list[tuple[str, str, object]], with_overrides,
                    fixed: dict[str, dict]) -> tuple[dict, pd.DataFrame]:
    """Minimax-regret policies over a set of assumptions (base case + settings).

    For every assumption and family the full (s,S) grid (which contains every
    base-stock level) is evaluated on TUNE. Regret of a policy = its cost
    minus the best (s,S) cost under that assumption. Two robust choices are
    made on TUNE: the base-stock level and the (s,S) pair with the smallest
    worst-case regret. They, and the policies in `fixed` ({label: {family:
    policy}}), are then scored on TEST against the TEST cost of each
    assumption's TUNE-best (s,S), paired by replication.
    """
    cases = [("Base case", None, None)] + list(settings)
    curves, scns = {}, {}
    for case in cases:
        group, key, value = case
        cfg = base_cfg if key is None else with_overrides(base_cfg, **{key: value})
        scns[case] = scn = Scenario.from_config(cfg)
        for f in range(scn.log.n_families):
            _, c = optimize(scn, f, "min_max", scn.streams(f, TUNE))
            curves[(case, f)] = c.assign(regret=c["total"] - c["total"].min())
    n_fam = scns[cases[0]].log.n_families
    robust = {"minimax base stock": {}, "minimax (s,S)": {}}
    for f in range(n_fam):
        allc = pd.concat([curves[(c, f)][["name", "regret"]].assign(case=str(c)) for c in cases])
        worst = allc.groupby("name")["regret"].max()
        pol = {p.name: p for p in curves[(cases[0], f)]["policy"]}
        bs = worst[[n for n in worst.index if pol[n].S == pol[n].s + 1]]
        robust["minimax base stock"][f] = BaseStock(pol[bs.idxmin()].S)
        robust["minimax (s,S)"][f] = pol[worst.idxmin()]
    rows = []
    for case in cases:
        scn = scns[case]
        for f in range(n_fam):
            c = curves[(case, f)]
            best = c.loc[c["total"].idxmin(), "policy"]
            test = scn.streams(f, TEST)
            ref = evaluate(scn, f, best, test)
            for label, pols in {**fixed, **robust}.items():
                ev = evaluate(scn, f, pols[f], test)
                reg, hw = paired_ci(ev["total"].to_numpy() - ref["total"].to_numpy())
                rows.append(dict(group=case[0], value=case[2], family=f, policy=label,
                                 params=pols[f].name, best=best.name, cost=ev["total"].mean(),
                                 cost_best=ref["total"].mean(), fill_rate=ev["fill_rate"].mean(),
                                 regret=reg, regret_hw=hw))
    return robust, pd.DataFrame(rows)
