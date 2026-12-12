import pytest

from fabspares.config import ROOT, load_config, with_overrides
from fabspares.data import SHA256

RAW = ROOT / "data" / "raw"
HAVE_DATA = all((RAW / n).exists() for n in SHA256)
needs_data = pytest.mark.skipif(not HAVE_DATA, reason="SECOM not downloaded: run `make data`")


@pytest.fixture
def small_cfg():
    return with_overrides(load_config(), simulation__replications=30)
