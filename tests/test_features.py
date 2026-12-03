"""Feature tests: velocity windows and z-scores."""

from datetime import datetime, timezone

from fraud_monitor.features import (
    amount_zscore,
    compute_velocity_features,
    Transaction,
)


def _txn(txn_id, card, amount, seconds_offset, country="US", device="device-001"):
    base = datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
    from datetime import timedelta

    return Transaction(
        txn_id=txn_id, card_id=card, device_id=device,
        amount_usd=amount, merchant_category="grocery",
        country=country, ts=base + timedelta(seconds=seconds_offset),
    )


def test_velocity_windows_count_recent_transactions_only():
    history = [
        _txn("t1", "card-001", 50.0, 0),
        _txn("t2", "card-001", 60.0, 30),
        _txn("t3", "card-001", 70.0, 400),  # outside 5m, inside 1h
    ]
    now = _txn("t4", "card-001", 80.0, 420)
    features = compute_velocity_features(history, now)
    assert features["txn_count_1m"] == 2.0  # t3 (20s ago) + itself
    assert features["txn_count_5m"] == 2.0  # t3 + itself
    assert features["txn_count_1h"] == 4.0  # all + itself
    assert features["amount_sum_5m"] == 150.0  # 70 + 80
    assert features["amount_max_1h"] == 80.0
    assert features["countries_1h"] == 1.0


def test_velocity_with_empty_history():
    now = _txn("t1", "card-001", 25.0, 0)
    features = compute_velocity_features([], now)
    assert features["txn_count_1m"] == 1.0
    assert features["amount_sum_5m"] == 25.0
    assert features["amount_max_1h"] == 25.0


def test_amount_zscore_math():
    assert amount_zscore(150.0, 100.0, 25.0) == 2.0
    assert amount_zscore(100.0, 100.0, 25.0) == 0.0
    assert amount_zscore(150.0, 100.0, 0.0) == 0.0  # zero std -> 0
