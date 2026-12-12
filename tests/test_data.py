from conftest import RAW, needs_data

from fabspares.data import load_features, load_labels, verify


@needs_data
def test_checksums_match_published_files():
    verify(RAW)


@needs_data
def test_secom_shape_and_labels():
    labels, X = load_labels(RAW), load_features(RAW)
    assert len(labels) == len(X) == 1567
    assert X.shape[1] == 590
    assert labels["fail"].sum() == 104
    assert labels["ts"].is_monotonic_increasing
