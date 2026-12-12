import numpy as np
import pytest
from conftest import needs_data

from fabspares.analysis import (TEST, TUNE, Scenario, evaluate, optimize,
                                paired_ci, poisson_service_base_stock)
from fabspares.config import load_config, with_overrides
from fabspares.policies import BaseStock


def test_overrides_reject_unknown_keys():
    with pytest.raises(KeyError):
        with_overrides(load_config(), mapping__no_such_key=1)
    cfg = with_overrides(load_config(), mapping__p_replace=0.1)
    assert cfg["mapping"]["p_replace"] == 0.1 and load_config()["mapping"]["p_replace"] == 0.5


def test_poisson_service_rule():
    assert poisson_service_base_stock(0.0, 14) == 0
    s = [poisson_service_base_stock(r, 14) for r in (0.05, 0.1, 0.2, 0.4)]
    assert s == sorted(s) and s[0] >= 1


def test_paired_ci():
    m, hw = paired_ci(np.array([1.0, 1.0, 1.0]))
    assert (m, hw) == (1.0, 0.0)
    m, hw = paired_ci(np.array([0.0, 2.0, 1.0, 1.0]))
    assert m == 1.0 and hw > 0


@needs_data
def test_streams_are_common_random_numbers(small_cfg):
    scn = Scenario.from_config(small_cfg)
    a, b = scn.streams(0, TUNE), scn.streams(0, TUNE)
    assert all(np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) for x, y in zip(a, b))
    c = scn.streams(0, TEST)
    assert not np.array_equal(a[0][0], c[0][0])


@needs_data
def test_more_stock_less_downtime(small_cfg):
    scn = Scenario.from_config(small_cfg)
    st = scn.streams(1, TUNE)
    ev = [evaluate(scn, 1, BaseStock(S), st) for S in (2, 5, 9)]
    down = [e["downtime"].mean() for e in ev]
    hold = [e["holding"].mean() for e in ev]
    assert down == sorted(down, reverse=True) and hold == sorted(hold)


@needs_data
def test_optimum_is_interior_and_reacts_to_part_cost(small_cfg):
    scn = Scenario.from_config(small_cfg)
    best, curve = optimize(scn, 0, "base_stock", scn.streams(0, TUNE))
    assert 0 < best.S < 20
    cheap = Scenario.from_config(with_overrides(small_cfg, costs__part_cost=[500, 500, 500]))
    best_cheap, _ = optimize(cheap, 0, "base_stock", cheap.streams(0, TUNE))
    assert best_cheap.S >= best.S
