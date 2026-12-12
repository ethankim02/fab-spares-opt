import numpy as np

from fabspares.realdata import base_stock, replay


def test_replay_fills_everything_with_ample_stock():
    r = replay(np.array([1, 0, 3, 2]), s=50, lead=2, history=np.array([0, 0]))
    assert r["filled"] == 6 and r["demand"] == 6


def test_replay_lead_time_logic():
    # S=2, lead 1: month t on hand = 2 - last month's demand
    r = replay(np.array([2, 2, 0]), s=2, lead=1, history=np.array([0]))
    # month1 avail 2 -> fill 2; month2 avail 0 -> fill 0; month3 avail 0 -> nothing to fill
    assert r["filled"] == 2 and r["demand"] == 4


def test_base_stock_monotone_in_target():
    rng = np.random.default_rng(0)
    train = rng.poisson(1.3, 33)
    s = [base_stock(train, t, 2, m, 1.6) for m in ("poisson", "negbin", "empirical") for t in (0.8, 0.95)]
    assert s[0] <= s[1] and s[2] <= s[3] and s[4] <= s[5]
