import numpy as np
import pytest
from scipy import stats

from fabspares.costs import Costs
from fabspares.leadtime import LeadTime
from fabspares.policies import BaseStock, MinMax, ReorderQty
from fabspares.simulation import simulate


def test_no_demand_holds_full_stock():
    st = simulate(np.array([]), BaseStock(3), np.array([10.0]), 365, 0)
    assert st.holding_unit_days == pytest.approx(3 * 365)
    assert st.n_orders == 0 and st.backorder_days == 0 and st.fill_rate == 1


def test_zero_stock_every_demand_waits_one_leadtime():
    dem = np.array([10.0, 50.0, 100.0])
    st = simulate(dem, BaseStock(0), np.full(10, 7.0), 365, 0)
    assert st.n_stockouts == 3 and st.backorder_days == pytest.approx(21.0)


@pytest.mark.parametrize("policy", [BaseStock(2), MinMax(1, 5), ReorderQty(0, 3)])
def test_units_are_conserved(policy):
    rng = np.random.default_rng(0)
    dem = np.sort(rng.uniform(0, 300, 40))
    lts = rng.lognormal(np.log(10), 0.6, 200)
    st = simulate(dem, policy, lts, 10_000, 0)   # long tail: every order arrives
    # everything ordered either replaced a consumed unit or is back on the shelf
    assert st.units_ordered == st.n_demands - policy.initial_stock + _final_stock(dem, policy, lts)


def _final_stock(dem, policy, lts):
    st = simulate(dem, policy, lts, 10_000, 9_999)
    return round(st.holding_unit_days)   # on-hand over the last day == final stock


def test_fifo_backorders_with_crossing_orders():
    # two stockouts; the 2nd order arrives first and serves the 1st waiting tool
    st = simulate(np.array([1.0, 2.0]), BaseStock(0), np.array([20.0, 5.0]), 100, 0)
    # waits: tool 1 from day 1 to day 7 (6 d), tool 2 from day 2 to day 21 (19 d)
    assert st.backorder_days == pytest.approx(25.0)


def test_matches_palm_theorem_for_poisson_demand():
    """(S-1,S) with Poisson demand and fixed lead time L: on-hand and
    backorders are functions of Poisson(lambda*L) lead-time demand."""
    lam, L, S, H = 0.2, 15.0, 4, 20_000
    rng = np.random.default_rng(7)
    dem = np.sort(rng.uniform(0, H, rng.poisson(lam * H)))
    st = simulate(dem, BaseStock(S), np.full(len(dem) + 1, L), H, 200)
    T = H - 200
    k = np.arange(0, 60)
    pk = stats.poisson.pmf(k, lam * L)
    on_hand = np.sum(np.maximum(S - k, 0) * pk)
    backorders = np.sum(np.maximum(k - S, 0) * pk)
    fill = stats.poisson.cdf(S - 1, lam * L)
    assert st.holding_unit_days / T == pytest.approx(on_hand, rel=0.03)
    assert st.backorder_days / T == pytest.approx(backorders, rel=0.08)
    assert st.fill_rate == pytest.approx(fill, abs=0.015)


def test_warmup_excludes_early_events():
    st = simulate(np.array([5.0, 50.0]), BaseStock(1), np.full(5, 1.0), 100, 20)
    assert st.n_demands == 1 and st.years == pytest.approx(80 / 365)


def test_cost_components():
    c = Costs(part_cost=36500, holding_rate_per_year=0.2, order_cost=100, line_down_per_hour=1000)
    h, o, d = c.annual(holding_unit_days=365, backorder_days=0.5, n_orders=4, years=1)
    assert h == pytest.approx(7300) and o == 400 and d == pytest.approx(12000)


def test_leadtime_median_and_cv():
    rng = np.random.default_rng(1)
    for dist in ("lognormal", "gamma"):
        lt = LeadTime(dist, 14, 0.5)
        x = lt.sample(rng, 200_000)
        assert np.median(x) == pytest.approx(14, rel=0.02)
        assert x.std() / x.mean() == pytest.approx(0.5, rel=0.03)
        assert x.mean() == pytest.approx(lt.mean_days(), rel=0.02)
    assert np.all(LeadTime("deterministic", 9, 0).sample(rng, 3) == 9)


def test_min_max_equals_reorder_qty_for_unit_demand():
    """With one-unit demands the position always hits s exactly, so (s,S) and
    (s, Q=S-s) place the same orders."""
    rng = np.random.default_rng(3)
    dem = np.sort(rng.uniform(0, 700, 90))
    lts = rng.lognormal(np.log(14), 0.5, 500)
    a = simulate(dem, MinMax(3, 7), lts, 730, 100)
    b = simulate(dem, ReorderQty(3, 4), lts, 730, 100)
    assert a == b
