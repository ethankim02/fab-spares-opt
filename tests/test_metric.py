import numpy as np
from scipy import stats

from fabspares.metric import Analytic, backorder_pmf, ebo, fill_rate, pipeline_pmf, thin
from helpers import small_catalog


def brute_ebo(mean, s, kmax=200):
    k = np.arange(kmax)
    return float(np.sum(np.maximum(k - s, 0) * stats.poisson.pmf(k, mean)))


def test_ebo_matches_definition():
    for mean in (0.05, 0.7, 3.2, 12.0):
        p = pipeline_pmf(mean)
        for s in range(0, 20):
            assert abs(ebo(p, s) - brute_ebo(mean, s)) < 1e-9


def test_ebo_is_convex_and_decreasing():
    p = pipeline_pmf(2.4)
    e = np.array([ebo(p, s) for s in range(15)])
    d = np.diff(e)
    assert np.all(d <= 1e-12)
    assert np.all(np.diff(d) >= -1e-12)


def test_fill_rate_is_p_pipeline_below_s():
    p = pipeline_pmf(1.5)
    assert fill_rate(p, 0) == 0.0
    assert abs(fill_rate(p, 3) - stats.poisson.cdf(2, 1.5)) < 1e-12


def test_backorder_pmf_sums_to_one_and_has_ebo_mean():
    p = pipeline_pmf(4.0, vmr=2.0)
    for s in (0, 2, 7):
        b = backorder_pmf(p, s)
        assert abs(b.sum() - 1) < 1e-12
        assert abs(np.dot(np.arange(len(b)), b) - ebo(p, s)) < 1e-12


def test_negative_binomial_has_requested_variance():
    p = pipeline_pmf(3.0, vmr=2.5, kmax=400)
    k = np.arange(len(p))
    m = np.dot(k, p)
    v = np.dot((k - m) ** 2, p)
    assert abs(m - 3.0) < 1e-6 and abs(v / m - 2.5) < 1e-3


def test_thinning_scales_the_mean():
    p = pipeline_pmf(2.0)
    t = thin(p, 0.3)
    assert abs(t.sum() - 1) < 1e-12
    assert abs(np.dot(np.arange(len(t)), t) - 0.6) < 1e-9


def test_slack_cost_below_linear_cost():
    cat = small_catalog(slack=(0, 1))
    an = Analytic(cat)
    st = {"P1": 1, "P2": 1, "P3": 1}
    assert an.slack_cost_rate(st) < an.linear_cost_rate(st)


def test_no_slack_and_ample_stock_gives_repair_only_cost():
    cat = small_catalog(slack=(0, 0))
    an = Analytic(cat)
    st = {"P1": 30, "P2": 30, "P3": 30}
    repair = sum(cat.groups[g].cost_per_hour * m for g, m in an.repair_mean.items())
    # with no slack the slack cost equals E[D] cost except for the cap at n tools
    assert abs(an.slack_cost_rate(st) - repair) / repair < 1e-3


def test_scenario_mixture_is_expected_cost():
    from fabspares.metric import ScenarioAnalytic

    cat = small_catalog()
    a = Analytic(cat)
    b = Analytic(cat.scaled(new_buy_lead=3.0))
    mix = ScenarioAnalytic([(0.7, a), (0.3, b)])
    st = {p.sku: 1 for p in cat.parts}
    want = 0.7 * a.slack_cost_rate(st) + 0.3 * b.slack_cost_rate(st)
    assert abs(mix.slack_cost_rate(st) - want) < 1e-9 * max(1.0, want)
    assert mix.investment(st) == a.investment(st)
