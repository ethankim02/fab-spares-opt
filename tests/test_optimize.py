from itertools import product

from fabspares.catalog import HOURS_PER_YEAR
from fabspares.metric import Analytic
from fabspares.optimize import abc_policy, fill_rate_policy, local_search, marginal_analysis
from helpers import small_catalog


def total(an, st, kind):
    rate = an.linear_cost_rate(st) if kind == "linear" else an.slack_cost_rate(st)
    return rate * HOURS_PER_YEAR + an.cat.holding_rate * an.investment(st)


def brute(an, kind, top=6):
    best = None
    for combo in product(range(top + 1), repeat=3):
        st = dict(zip(["P1", "P2", "P3"], combo))
        v = total(an, st, kind)
        if best is None or v < best[0]:
            best = (v, st)
    return best


def test_marginal_analysis_is_optimal_for_separable_cost():
    an = Analytic(small_catalog())
    v_best, _ = brute(an, "linear")
    st = marginal_analysis(an, "linear").stock
    assert abs(total(an, st, "linear") - v_best) < 1e-6 * v_best


def test_slack_greedy_is_close_to_brute_force():
    an = Analytic(small_catalog())
    v_best, _ = brute(an, "slack")
    st = marginal_analysis(an, "slack").stock
    assert total(an, st, "slack") <= v_best * 1.01


def test_local_search_never_worsens():
    an = Analytic(small_catalog())
    st = marginal_analysis(an, "slack").stock
    st2, _ = local_search(an, st, "slack")
    assert total(an, st2, "slack") <= total(an, st, "slack") + 1e-6


def test_budget_is_respected_and_spent():
    an = Analytic(small_catalog())
    res = marginal_analysis(an, "slack", budget=60_000)
    inv = an.investment(res.stock)
    assert inv <= 60_000
    assert 60_000 - inv < min(p.unit_cost for p in an.cat.parts) or res.frontier[-1]["downtime_cost"] < 1


def test_fill_rate_policy_meets_target_minimally():
    an = Analytic(small_catalog())
    st = fill_rate_policy(an, 0.95)
    for k, s in st.items():
        assert an.fill_rate(k, s) >= 0.95
        assert s == 0 or an.fill_rate(k, s - 1) < 0.95


def test_abc_stocks_critical_parts_deeper():
    an = Analytic(small_catalog())
    st = abc_policy(an, 0.99, 0.80)
    assert st["P1"] >= fill_rate_policy(an, 0.99)["P1"]
