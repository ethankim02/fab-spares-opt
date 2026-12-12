import numpy as np
import pandas as pd
import pytest
from conftest import RAW, needs_data

from fabspares.data import load_features, load_labels
from fabspares.reliability import (DemandModel, EventLog, attribute, build_event_log,
                                   dispersion_index, excursions)


def _labels(hours_of_fails, n_pass=5):
    t0 = pd.Timestamp("2008-01-01")
    ts = [t0 + pd.Timedelta(hours=h) for h in hours_of_fails]
    ts += [t0 + pd.Timedelta(hours=1000 + i) for i in range(n_pass)]
    df = pd.DataFrame({"ts": ts, "fail": [True] * len(hours_of_fails) + [False] * n_pass})
    return df.sort_values("ts").reset_index(drop=True)


def test_merge_window_groups_close_fails():
    lab = _labels([0, 1, 2.5, 10, 30, 31])
    assert len(excursions(lab, 0)) == 6
    e = excursions(lab, 2)
    assert e["n_fail_lots"].tolist() == [3, 1, 2]
    assert len(excursions(lab, 1e6)) == 1
    assert e["n_fail_lots"].sum() == 6


def test_wider_window_never_adds_excursions():
    rng = np.random.default_rng(0)
    lab = _labels(np.sort(rng.uniform(0, 900, 60)))
    counts = [len(excursions(lab, w)) for w in (0, 1, 4, 12, 24, 100)]
    assert counts == sorted(counts, reverse=True)


def test_uniform_attribution_is_seeded():
    lab = _labels([0, 5, 20, 40])
    e = excursions(lab, 1)
    a = attribute(None, lab, e, 3, "uniform", seed=4)
    assert np.array_equal(a, attribute(None, lab, e, 3, "uniform", seed=4))
    assert set(a) <= {0, 1, 2}


def _log():
    # 20 days, events on days 0, 0, 3, 10 for family 0 and day 5 for family 1
    return EventLog(day=np.array([0, 0, 3, 10, 5]), t_in_day=np.full(5, 0.5),
                    family=np.array([0, 0, 0, 0, 1]), n_days=20, n_families=2)


def test_p_replace_zero_means_no_demand():
    d = DemandModel(_log(), 0.0)
    assert d.sample(np.random.default_rng(1), 0, 365).size == 0


def test_bootstrap_rate_matches_history():
    d = DemandModel(_log(), 1.0, "bootstrap", block_days=5)
    rng = np.random.default_rng(2)
    n = np.mean([d.sample(rng, 0, 400).size for _ in range(400)])
    assert n / 400 == pytest.approx(d.rate_per_day(0), rel=0.05)   # 4 events / 20 days


def test_poisson_thinning_rate():
    d = DemandModel(_log(), 0.5, "poisson")
    rng = np.random.default_rng(3)
    n = np.mean([d.sample(rng, 0, 1000).size for _ in range(300)])
    assert n / 1000 == pytest.approx(0.5 * 4 / 20, rel=0.05)


def test_samples_sorted_and_inside_horizon():
    t = DemandModel(_log(), 1.0).sample(np.random.default_rng(5), 0, 50)
    assert np.all(np.diff(t) >= 0) and (t.min() >= 0) and (t.max() < 50)


def test_dispersion_index():
    assert dispersion_index(np.array([1, 1, 1, 1])) == 0
    assert dispersion_index(np.array([0, 0, 0, 8])) > 1


@needs_data
def test_secom_event_log_base_case():
    labels, X = load_labels(RAW), load_features(RAW)
    log = build_event_log(labels, X, dict(merge_window_h=4, n_families=3, attribution="max_z"))
    assert log.n_days == 91
    assert len(log.day) == 71
    assert np.bincount(log.family).tolist() == [19, 18, 34]
    assert log.day.min() >= 0 and log.day.max() < log.n_days
