"""Discrete-event simulation of a fab's tools, installed parts and spares pipeline.

What the simulation has that the analytic model does not:

* Weibull lives that age only while the tool runs (wear-out parts fail more
  regularly than Poisson, and a tool that is down creates no demand).
* Each tool goes down on its first part failure and stays down through the
  wait for a spare and the hands-on swap; group output is lost only when more
  tools are down than the group's slack.
* Repairable units go to a repair loop; a share are beyond economical repair
  and trigger a new buy. Lead and repair times are lognormal.
* Optional supplier disruption window (lead times multiplied) and an expedite
  decision when a tool goes down for want of a part.

Common random numbers: every random quantity comes from its own stream keyed
by (kind, id), and the k-th draw of a stream is the same in every run with the
same seed, so policies are compared on the same failures and lead times.
"""
from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field
from math import log

import numpy as np
from scipy.special import gammaincinv, ndtri

from .catalog import HOURS_PER_YEAR, Catalog, lognormal_sigma

# event kinds
FAIL, SWAP_DONE, ARRIVAL = 0, 1, 2
PIPE_CAP = 200


class Stream:
    """An endless stream of U(0,1) draws for one (seed, kind, id) key."""

    __slots__ = ("rng", "buf", "i")

    def __init__(self, seed: int, kind: int, ident: int):
        self.rng = np.random.default_rng([seed, kind, ident])
        self.buf = self.rng.random(64)
        self.i = 0

    def u(self) -> float:
        if self.i >= len(self.buf):
            self.buf = self.rng.random(256)
            self.i = 0
        v = self.buf[self.i]
        self.i += 1
        return float(v)

    def normal(self) -> float:
        # inverse-CDF so one uniform = one normal (keeps streams aligned)
        return float(ndtri(min(max(self.u(), 1e-12), 1 - 1e-12)))


@dataclass
class SimConfig:
    years: float = 5.0
    warmup_years: float = 2.0
    expedite: str = "none"           # none | always | cost
    expedite_fixed_cost: float = 1500.0
    disruption: tuple[float, float, float] | None = None  # (start_year, end_year, lead multiplier) after warm-up
    record: bool = False             # keep a CMMS-style work-order and purchase-order log


@dataclass
class Tool:
    tid: int
    group: str
    skus: list[str]                 # sku at each installed position
    rem: np.ndarray                 # remaining operating hours per position
    up_since: float = 0.0
    up: bool = True
    epoch: int = 0                  # invalidates stale FAIL events
    failed_pos: int = -1
    waiting_since: float = -1.0
    life: np.ndarray | None = None      # life drawn for the part now installed (operating h)
    entry_age: np.ndarray | None = None # age when the log started (0 if installed later)
    installed_at: np.ndarray | None = None


@dataclass
class SimResult:
    years: float
    downtime_cost: float = 0.0           # per year, slack-aware (what the fab actually loses)
    downtime_cost_linear: float = 0.0    # per year, every down tool-hour charged
    waiting_tool_hours: float = 0.0      # per year
    repair_tool_hours: float = 0.0       # per year
    expedite_cost: float = 0.0           # per year
    expedites: float = 0.0               # per year
    demands: int = 0
    filled: int = 0
    max_wait_h: float = 0.0
    waits_h: list = field(default_factory=list)
    group_down_hours: dict = field(default_factory=dict)
    group_cost: dict = field(default_factory=dict)
    sku_waiting_hours: dict = field(default_factory=dict)
    sku_demands: dict = field(default_factory=dict)
    pipeline_time: dict = field(default_factory=dict)   # sku -> hours spent with k units in resupply

    @property
    def fill_rate(self) -> float:
        return self.filled / self.demands if self.demands else 1.0


class FabSim:
    def __init__(self, cat: Catalog, stock: dict[str, int], seed: int, cfg: SimConfig | None = None):
        self.cat, self.seed = cat, seed
        self.cfg = cfg or SimConfig()
        self.S = dict(stock)
        self.parts = {p.sku: p for p in cat.parts}
        self.sku_idx = {p.sku: i for i, p in enumerate(cat.parts)}
        # build tools and positions
        self.tools: list[Tool] = []
        pos_id = 0
        self.pos_stream: list[list[Stream]] = []
        for g, grp in cat.groups.items():
            for _ in range(grp.n_tools):
                skus = []
                for p in cat.parts:
                    skus += [p.sku] * p.usage.get(g, 0)
                tid = len(self.tools)
                streams = []
                rem = np.empty(len(skus))
                life = np.empty(len(skus))
                for j, sku in enumerate(skus):
                    st = Stream(seed, 1, pos_id)
                    pos_id += 1
                    streams.append(st)
                    life[j], rem[j] = self._stationary_residual(sku, st)
                self.pos_stream.append(streams)
                self.tools.append(Tool(tid, g, skus, rem, life=life, entry_age=life - rem,
                                       installed_at=np.zeros(len(skus))))
        self.swap_stream = [Stream(seed, 2, t.tid) for t in self.tools]
        n = len(cat.parts)
        self.lead_stream = [Stream(seed, 3, i) for i in range(n)]
        self.ber_stream = [Stream(seed, 4, i) for i in range(n)]
        self.exp_stream = [Stream(seed, 5, i) for i in range(n)]
        # state
        self.t = 0.0
        self.events: list = []
        self.seq = 0
        self.on_hand = dict(stock)
        self.backorders: dict[str, deque] = {s: deque() for s in self.parts}
        self.orders: dict[str, dict[int, list]] = {s: {} for s in self.parts}  # oid -> [arrival, promised]
        self.next_oid = 0
        self.down = {g: 0 for g in cat.groups}
        self.waiting = 0
        self.in_swap = 0
        self.last_t = 0.0
        self.t0 = self.cfg.warmup_years * HOURS_PER_YEAR
        self.t_end = self.t0 + self.cfg.years * HOURS_PER_YEAR
        self.res = SimResult(self.cfg.years)
        self.res.group_down_hours = {g: 0.0 for g in cat.groups}
        self.res.group_cost = {g: 0.0 for g in cat.groups}
        self.res.sku_waiting_hours = {s: 0.0 for s in self.parts}
        self.res.sku_demands = {s: 0 for s in self.parts}
        self.waiting_by_sku = {s: 0 for s in self.parts}
        self.work_orders: list[dict] = []
        self.purchase_orders: list[dict] = []
        self.res.pipeline_time = {s: np.zeros(PIPE_CAP + 1) for s in self.parts}

    # ---- random quantities ----------------------------------------------------
    def _life(self, sku: str, st: Stream) -> float:
        p = self.parts[sku]
        u = st.u()
        return p.scale_h * (-log(1.0 - u)) ** (1.0 / p.shape)

    def _stationary_residual(self, sku: str, st: Stream) -> tuple[float, float]:
        """Remaining life of a part observed at a random time in a long-running fleet.

        The life in progress at a random time is length-biased: for a Weibull life
        L, (L*/eta)^beta ~ Gamma(1 + 1/beta). The residual is a uniform share of it.
        This starts the fleet in steady state instead of brand new. Returns (life, residual).
        """
        p = self.parts[sku]
        g = float(gammaincinv(1.0 + 1.0 / p.shape, min(max(st.u(), 1e-12), 1 - 1e-12)))
        life = p.scale_h * g ** (1.0 / p.shape)
        return life, life * st.u()

    def _lognormal(self, median: float, cv: float, st: Stream) -> float:
        return median * float(np.exp(lognormal_sigma(cv) * st.normal()))

    # ---- event plumbing ---------------------------------------------------------
    def _push(self, t: float, kind: int, payload):
        self.seq += 1
        heapq.heappush(self.events, (t, self.seq, kind, payload))

    def _schedule_failure(self, tool: Tool):
        tool.epoch += 1
        j = int(np.argmin(tool.rem))
        self._push(self.t + float(tool.rem[j]), FAIL, (tool.tid, tool.epoch, j))

    def _accumulate(self, t_new: float):
        a, b = max(self.last_t, self.t0), min(t_new, self.t_end)
        if b > a:
            dt = b - a
            r = self.res
            for g, d in self.down.items():
                grp = self.cat.groups[g]
                c = grp.cost_per_hour * max(0, d - grp.slack) * dt
                r.group_cost[g] += c
                r.downtime_cost += c
                r.downtime_cost_linear += grp.cost_per_hour * d * dt
                r.group_down_hours[g] += d * dt
            r.waiting_tool_hours += self.waiting * dt
            r.repair_tool_hours += self.in_swap * dt
            for s, w in self.waiting_by_sku.items():
                if w:
                    r.sku_waiting_hours[s] += w * dt
            for s, o in self.orders.items():
                r.pipeline_time[s][min(len(o), PIPE_CAP)] += dt
        self.last_t = t_new

    def _measuring(self) -> bool:
        return self.t0 <= self.t < self.t_end

    # ---- resupply ------------------------------------------------------------------
    def _lead_mult(self) -> float:
        d = self.cfg.disruption
        if d is None:
            return 1.0
        y = (self.t - self.t0) / HOURS_PER_YEAR
        return d[2] if d[0] <= y < d[1] else 1.0

    def _place_resupply(self, sku: str):
        p = self.parts[sku]
        i = self.sku_idx[sku]
        ber = self.ber_stream[i].u() < p.ber_prob
        repair = p.repairable and not ber
        if repair:
            median = p.repair_tat_days * 24.0
        else:
            median = p.lead_days * 24.0 * self._lead_mult()
        dur = self._lognormal(median, p.lead_cv, self.lead_stream[i])
        oid = self.next_oid
        self.next_oid += 1
        self.orders[sku][oid] = [self.t + dur, self.t + median]
        if self.cfg.record:
            self.purchase_orders.append({"order_id": oid, "sku": sku, "type": "repair" if repair else "new_buy",
                                         "ordered_at_h": self.t, "received_at_h": self.t + dur})
        self._push(self.t + dur, ARRIVAL, (sku, oid))

    # ---- tool state changes ------------------------------------------------------------
    def _start_swap(self, tool: Tool):
        self.in_swap += 1
        p = self.parts[tool.skus[tool.failed_pos]]
        dur = self._lognormal(p.swap_hours, self.cat.swap_cv, self.swap_stream[tool.tid])
        self._push(self.t + dur, SWAP_DONE, tool.tid)

    def _on_fail(self, tid: int, epoch: int, j: int):
        tool = self.tools[tid]
        if not tool.up or epoch != tool.epoch:
            return
        self._accumulate(self.t)
        elapsed = self.t - tool.up_since
        tool.rem -= elapsed
        tool.up = False
        tool.failed_pos = j
        self.down[tool.group] += 1
        sku = tool.skus[j]
        if self.cfg.record:
            self.work_orders.append({
                "tool_id": f"{tool.group}-{tid:02d}", "group": tool.group, "position": j, "sku": sku,
                "failed_at_h": self.t, "installed_at_h": float(tool.installed_at[j]),
                "run_hours": float(tool.life[j]), "run_hours_at_log_start": float(tool.entry_age[j]),
                "censored": 0})
        meas = self._measuring()
        if meas:
            self.res.demands += 1
            self.res.sku_demands[sku] += 1
        self._place_resupply(sku)
        if self.on_hand[sku] > 0:
            self.on_hand[sku] -= 1
            if meas:
                self.res.filled += 1
            self._start_swap(tool)
        else:
            tool.waiting_since = self.t
            self.backorders[sku].append(tid)
            self.waiting += 1
            self.waiting_by_sku[sku] += 1
            self._maybe_expedite(sku, tool)

    def _on_swap_done(self, tid: int):
        tool = self.tools[tid]
        self._accumulate(self.t)
        self.in_swap -= 1
        j = tool.failed_pos
        tool.rem[j] = self._life(tool.skus[j], self.pos_stream[tid][j])
        tool.life[j] = tool.rem[j]
        tool.entry_age[j] = 0.0
        tool.installed_at[j] = self.t
        tool.up = True
        tool.up_since = self.t
        tool.failed_pos = -1
        self.down[tool.group] -= 1
        self._schedule_failure(tool)

    def _on_arrival(self, sku: str, oid: int):
        rec = self.orders[sku].get(oid)
        if rec is None or abs(rec[0] - self.t) > 1e-6:
            return  # stale (order was expedited)
        self._accumulate(self.t)
        del self.orders[sku][oid]
        q = self.backorders[sku]
        if q:
            tid = q.popleft()
            tool = self.tools[tid]
            self.waiting -= 1
            self.waiting_by_sku[sku] -= 1
            w = self.t - tool.waiting_since
            if tool.waiting_since >= self.t0 and self.t < self.t_end:
                self.res.waits_h.append(w)
                self.res.max_wait_h = max(self.res.max_wait_h, w)
            self._start_swap(tool)
        else:
            self.on_hand[sku] += 1

    # ---- expedite decision ---------------------------------------------------------------
    def _maybe_expedite(self, sku: str, tool: Tool):
        mode = self.cfg.expedite
        if mode == "none":
            return
        p = self.parts[sku]
        i = self.sku_idx[sku]
        if self.exp_stream[i].u() >= p.expedite_prob:
            return  # OEM depot has none either
        orders = self.orders[sku]
        if not orders:
            return
        premium = p.expedite_premium_frac * p.unit_cost + self.cfg.expedite_fixed_cost
        exp_h = p.expedite_days * 24.0
        if mode == "cost":
            # planner's view: promised dates, not the (unknown) actual arrivals
            promised = sorted(v[1] for v in orders.values())
            k = len(self.backorders[sku])
            est = promised[min(k, len(promised)) - 1]
            wait_est = max(0.0, est - self.t)
            grp = self.cat.groups[tool.group]
            rate = grp.cost_per_hour if self.down[tool.group] > grp.slack else 0.0
            if (wait_est - exp_h) * rate <= premium:
                return
        # pull in the order promised last
        oid = max(orders, key=lambda o: orders[o][1])
        new_t = self.t + exp_h
        if new_t >= orders[oid][0]:
            return
        orders[oid][0] = new_t
        orders[oid][1] = new_t
        self._push(new_t, ARRIVAL, (sku, oid))
        if self._measuring():
            self.res.expedite_cost += premium
            self.res.expedites += 1

    # ---- main loop -----------------------------------------------------------------------
    def run(self) -> SimResult:
        for tool in self.tools:
            tool.up_since = 0.0
            self._schedule_failure(tool)
        while self.events:
            t, _, kind, payload = heapq.heappop(self.events)
            if t > self.t_end:
                break
            self.t = t
            if kind == FAIL:
                self._on_fail(*payload)
            elif kind == SWAP_DONE:
                self._on_swap_done(payload)
            else:
                self._on_arrival(*payload)
        self._accumulate(self.t_end)
        if self.cfg.record:
            self._close_log()
        r = self.res
        y = self.cfg.years
        for k in ("downtime_cost", "downtime_cost_linear", "waiting_tool_hours", "repair_tool_hours",
                  "expedite_cost", "expedites"):
            setattr(r, k, getattr(r, k) / y)
        r.group_down_hours = {g: v / y for g, v in r.group_down_hours.items()}
        r.group_cost = {g: v / y for g, v in r.group_cost.items()}
        r.sku_waiting_hours = {g: v / y for g, v in r.sku_waiting_hours.items()}
        return r


    def _close_log(self):
        """Add right-censored rows for parts still running when the log ends; drop open POs."""
        for tool in self.tools:
            run_now = self.t_end - tool.up_since if tool.up else 0.0
            for j, sku in enumerate(tool.skus):
                if not tool.up and j == tool.failed_pos:
                    continue
                used = float(tool.life[j] - (tool.rem[j] - run_now))
                self.work_orders.append({
                    "tool_id": f"{tool.group}-{tool.tid:02d}", "group": tool.group, "position": j, "sku": sku,
                    "failed_at_h": float("nan"), "installed_at_h": float(tool.installed_at[j]),
                    "run_hours": used, "run_hours_at_log_start": float(tool.entry_age[j]), "censored": 1})
        self.purchase_orders = [po for po in self.purchase_orders if po["received_at_h"] <= self.t_end]


def simulate(cat: Catalog, stock: dict[str, int], seed: int, cfg: SimConfig | None = None) -> SimResult:
    return FabSim(cat, stock, seed, cfg).run()
