"""Drift (PSI) and freshness tests."""

from fraud_monitor.drift import (
    drift_report,
    drift_status,
    feature_freshness,
    psi,
)


def test_psi_identical_distributions_is_zero():
    ref = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert psi(ref, list(ref)) == 0.0


def test_psi_shifted_distribution_signals_drift():
    ref = [float(x) for x in range(10, 110, 10)]
    shifted = [float(x) for x in range(100, 200, 10)]
    value = psi(ref, shifted)
    assert value > 0.25
    assert drift_status(value) == "drift"


def test_psi_small_shift_is_warning_or_stable():
    import random

    rng = random.Random(7)
    ref = [rng.gauss(50, 10) for _ in range(500)]
    near = [x + 1.0 for x in ref]
    value = psi(ref, near)
    assert value < 0.25


def test_psi_empty_inputs_is_zero():
    assert psi([], [1.0, 2.0]) == 0.0
    assert psi([1.0, 2.0], []) == 0.0


def test_drift_report_per_feature():
    report = drift_report(
        {"amount_usd": [10.0, 20.0, 30.0, 40.0, 50.0]},
        {"amount_usd": [10.0, 20.0, 30.0, 40.0, 50.0]},
    )
    assert report["amount_usd"]["status"] == "stable"
    assert report["amount_usd"]["reference_n"] == 5
    assert report["amount_usd"]["current_n"] == 5


def test_freshness_states():
    assert feature_freshness(None, 1000.0, 3600)["status"] == "missing"
    assert feature_freshness(900.0, 1000.0, 3600)["status"] == "fresh"
    assert feature_freshness(100.0, 5000.0, 3600)["status"] == "stale"
    assert feature_freshness(100.0, 5000.0, 3600)["age_seconds"] == 4900.0
