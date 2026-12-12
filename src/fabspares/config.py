from __future__ import annotations

import copy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path = ROOT / "configs" / "base.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def with_overrides(cfg: dict, **dotted) -> dict:
    """Copy of cfg with keys like ``mapping__p_replace=0.25`` replaced."""
    out = copy.deepcopy(cfg)
    for key, value in dotted.items():
        node = out
        *parents, leaf = key.split("__")
        for p in parents:
            node = node[p]
        if leaf not in node:
            raise KeyError(key)
        node[leaf] = value
    return out
