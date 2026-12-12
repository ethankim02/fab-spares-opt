"""Download and load the UCI SECOM dataset.

McCann, M. & Johnston, A. (2008). SECOM [Dataset]. UCI Machine Learning
Repository. https://doi.org/10.24432/C54305 -- licensed CC BY 4.0.
"""
from __future__ import annotations

import hashlib
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT

URL = "https://archive.ics.uci.edu/static/public/179/secom.zip"
SHA256 = {
    "secom.data": "20f0e7ee434f7dcbae0eea9ffff009a2b57f42d6b0dc9a5bd4f00782c0a3374c",
    "secom_labels.data": "126884cf453705c9e61a903fe906f0665a3b45ce3639e621edc5c93c89627e03",
    "secom.names": "6d91b0b46cdee03064ee3e3112f937c1b3f7fcd9933575794ec07974e6f1ea59",
}
CITATION = ("McCann, M. & Johnston, A. (2008). SECOM [Dataset]. UCI Machine Learning "
            "Repository. https://doi.org/10.24432/C54305 (CC BY 4.0)")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(raw_dir: Path) -> None:
    for name, digest in SHA256.items():
        p = raw_dir / name
        if not p.exists():
            raise FileNotFoundError(f"{p} missing: run `make data`")
        if _sha256(p) != digest:
            raise ValueError(f"{p} checksum mismatch")


def download(raw_dir: str | Path = ROOT / "data" / "raw") -> Path:
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    try:
        verify(raw_dir)
        return raw_dir
    except (FileNotFoundError, ValueError):
        pass
    zpath = raw_dir / "secom.zip"
    urllib.request.urlretrieve(URL, zpath)
    with zipfile.ZipFile(zpath) as z:
        for name in SHA256:
            (raw_dir / name).write_bytes(z.read(name))
    verify(raw_dir)
    return raw_dir


def resolve(raw_dir: str | Path) -> Path:
    p = Path(raw_dir)
    return p if p.is_absolute() else ROOT / p


def load_labels(raw_dir: str | Path) -> pd.DataFrame:
    """One row per production lot: timestamp and fail flag (SECOM 1 = fail, -1 = pass)."""
    df = pd.read_csv(resolve(raw_dir) / "secom_labels.data", sep=" ", header=None,
                     names=["label", "ts"])
    df["ts"] = pd.to_datetime(df["ts"], format="%d/%m/%Y %H:%M:%S")
    df["fail"] = df["label"] == 1
    return df[["ts", "fail"]]


def load_features(raw_dir: str | Path) -> pd.DataFrame:
    X = pd.read_csv(resolve(raw_dir) / "secom.data", sep=" ", header=None)
    X.columns = [f"s{i:03d}" for i in range(X.shape[1])]
    return X.astype(np.float64)
