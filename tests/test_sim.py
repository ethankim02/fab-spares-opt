import numpy as np

from fabspares.calibrate import measured_pipelines, two_moment
from fabspares.catalog import Catalog, Group, load_catalog
from fabspares.metric import Analytic, ebo
from fabspares.sim import FabSim, SimConfig, simulate
from helpers import part, small_catalog


def test_same_seed_same_result_and_crn_failures():
    cat = small_catalog()
    a = simulate(cat, {"P1": 1, "P2": 1, "P3": 1}, 5, SimConfig(years=3))
    b = simulate(cat, {"P1": 1, "P2": 1, "P3": 1}, 5, SimConfig(years=3))
    assert a.downtime_cost == b.downtime_cost and a.demands == b.demands


def test_more_stock_never_hurts_much_on_common_random_numbers():
    cat = load_catalog()
    lo = {p.sku: 1 for p in cat.parts}
    hi = {p.sku: 3 for p in cat.parts}
    d = [simulate(cat, hi, s, SimConfig(years=3)).downtime_cost - simulate(cat, lo, s, SimConfig(years=3)).downtime_cost
         for s in range(5)]
    assert np.mean(d) < 0


def test_palm_poisson_holds_for_exponential_lives():
    # many positions, exponential lives: the pipeline should be Poisson with mean rate x resupply
    groups = {"G": Group("G", 40, 40, 100.0)}
    cat = Catalog(groups, [part("X", {"G": 2}, scale=20_000, lead=40, cv=0.5)])
    an = Analytic(cat)
    pipe = measured_pipelines(cat, range(10), years=20)["X"]
    k = np.arange(len(pipe))
    m_sim = float(np.dot(k, pipe))
    v_sim = float(np.dot((k - m_sim) ** 2, pipe))
    m_an = an.pipeline_mean("X")
    assert abs(m_sim - m_an) / m_an < 0.06
    assert abs(v_sim / m_sim - 1.0) < 0.12


def test_wear_out_parts_have_underdispersed_pipeline():
    groups = {"G": Group("G", 4, 4, 100.0)}
    cat = Catalog(groups, [part("W", {"G": 1}, shape=4.0, scale=1500, lead=28, cv=0.25)])
    pipe = measured_pipelines(cat, range(10), years=20)["W"]
    k = np.arange(len(pipe))
    m = np.dot(k, pipe)
    assert np.dot((k - m) ** 2, pipe) / m < 0.8


def test_waiting_equals_backorders_of_pipeline():
    # one-for-one identity: tools waiting = max(0, pipeline - S) at every instant
    cat = small_catalog()
    st = {"P1": 1, "P2": 0, "P3": 2}
    r = simulate(cat, st, 2, SimConfig(years=10))
    for sku, s in st.items():
        pt = r.pipeline_time[sku]
        expected = ebo(pt / pt.sum(), s) * 8760.0
        assert abs(r.sku_waiting_hours[sku] - expected) < 1e-6 * max(expected, 1.0) + 1e-6


def test_expedite_cost_rule_spends_less_than_always():
    cat = small_catalog(slack=(0, 0))
    st = {"P1": 0, "P2": 0, "P3": 0}
    a = simulate(cat, st, 1, SimConfig(years=4, expedite="always"))
    c = simulate(cat, st, 1, SimConfig(years=4, expedite="cost"))
    n = simulate(cat, st, 1, SimConfig(years=4, expedite="none"))
    assert c.expedites <= a.expedites
    assert a.downtime_cost < n.downtime_cost


def test_history_log_is_consistent():
    cat = small_catalog()
    sim = FabSim(cat, {"P1": 1, "P2": 1, "P3": 1}, 3, SimConfig(years=2, warmup_years=0, record=True))
    sim.run()
    wo = sim.work_orders
    n_pos = sum(g.n_tools * sum(p.usage.get(k, 0) for p in cat.parts) for k, g in cat.groups.items())
    censored = [w for w in wo if w["censored"]]
    # every position ends with one open life, except tools down at the end
    assert n_pos - 10 <= len(censored) <= n_pos
    assert all(w["run_hours"] >= w["run_hours_at_log_start"] - 1e-6 for w in wo)
    assert all(po["received_at_h"] >= po["ordered_at_h"] for po in sim.purchase_orders)


def test_two_moment_keeps_mean():
    p = np.array([0.1, 0.5, 0.3, 0.1])
    t = two_moment(p)
    assert abs(np.dot(np.arange(len(t)), t) - np.dot(np.arange(4), p)) < 1e-9
