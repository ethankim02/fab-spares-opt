import numpy as np
import pandas as pd
import pytest

from fabspares.fit import exponential_mle, load_history, lognormal_fit, weibull_mle


def test_weibull_mle_recovers_parameters_with_censoring_and_truncation():
    rng = np.random.default_rng(0)
    shape, scale = 2.5, 10_000.0
    life = scale * rng.weibull(shape, 4000)
    entry = np.where(rng.random(4000) < 0.3, rng.uniform(0, 6000, 4000), 0.0)
    keep = life > entry                       # left truncation: we only see lives that survived to entry
    life, entry = life[keep], entry[keep]
    cens_at = entry + rng.uniform(0, 15_000, len(life))
    t = np.minimum(life, cens_at)
    ev = life <= cens_at
    b, e = weibull_mle(t, ev, entry)
    assert abs(b - shape) < 0.15 and abs(e - scale) / scale < 0.04


def test_ignoring_truncation_biases_the_fit():
    rng = np.random.default_rng(1)
    life = 10_000 * rng.weibull(3.0, 3000)
    entry = rng.uniform(0, 8000, 3000)
    keep = life > entry
    b_ok, e_ok = weibull_mle(life[keep], np.ones(keep.sum(), bool), entry[keep])
    b_bad, e_bad = weibull_mle(life[keep], np.ones(keep.sum(), bool), None)
    assert e_bad > e_ok * 1.05


def test_exponential_mle_rule_of_one():
    assert exponential_mle([100, 200], [False, False]) == 300


def test_lognormal_fit():
    rng = np.random.default_rng(2)
    x = 30 * np.exp(0.3 * rng.standard_normal(20000))
    med, cv = lognormal_fit(x)
    assert abs(med - 30) < 0.5 and abs(cv - np.sqrt(np.exp(0.09) - 1)) < 0.01


def test_loader_validates(tmp_path):
    wo = tmp_path / "wo.csv"
    po = tmp_path / "po.csv"
    pd.DataFrame({"sku": ["A"], "run_hours": [10.0], "censored": [0]}).to_csv(wo, index=False)
    pd.DataFrame({"sku": ["A"], "type": ["repair"], "ordered_at": ["2025-01-01"], "received_at": ["2025-01-11"]}).to_csv(po, index=False)
    w, p = load_history(wo, po)
    assert abs(p["received_at_h"].iloc[0] - p["ordered_at_h"].iloc[0] - 240) < 1e-9
    pd.DataFrame({"sku": ["A"], "type": ["teleport"], "ordered_at": [0], "received_at": [1]}).to_csv(po, index=False)
    with pytest.raises(ValueError):
        load_history(wo, po)
