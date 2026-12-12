"""The committed results are internally consistent with what the README claims."""
import json

import pandas as pd
import pytest

from fabspares.config import ROOT

RES = ROOT / "results"
pytestmark = pytest.mark.skipif(not all((RES / f).exists() for f in
                                    ("policy_comparison.csv", "sensitivity.csv", "summary.json")),
                                reason="results not generated")


def test_policy_table():
    t = pd.read_csv(RES / "policy_comparison.csv").set_index("policy")
    best = t.loc["Cost-optimal base stock"]
    assert best.fill_rate > 0.99
    assert t.loc["Poisson 95% service rule", "total"] > best.total
    assert t.loc["One spare on the shelf", "total"] > t.loc["Poisson 95% service rule", "total"]
    parts = t[["holding", "ordering", "downtime"]].sum(axis=1)
    assert (parts - t.total).abs().max() < 1e-6 * t.total.max()


def test_sensitivity_covers_every_setting():
    s = pd.read_csv(RES / "sensitivity.csv")
    assert s.groupby(["group", "value"]).size().eq(3).all()
    base = s[s.group == "Base case"]
    assert (base.regret == 0).all()


def test_summary_matches_data():
    j = json.loads((RES / "summary.json").read_text())
    assert j["lots"] == 1567 and j["fail_lots"] == 104 and j["excursions"] == 71
