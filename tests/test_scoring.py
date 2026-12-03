"""Scoring tests: decisions and explanations."""

from fraud_monitor.scoring import score_transaction


def test_benign_transaction_approves():
    result = score_transaction({
        "txn_count_1m": 1.0, "txn_count_5m": 2.0, "amount_sum_5m": 120.0,
        "amount_zscore": 0.5, "new_device": 0.0, "amount_usd": 45.0,
        "countries_1h": 1.0,
    })
    assert result.score == 0.0
    assert result.decision == "approve"
    assert result.contributions == []


def test_burst_pattern_declines_with_reasons():
    result = score_transaction({
        "txn_count_1m": 4.0, "txn_count_5m": 8.0, "amount_sum_5m": 6200.0,
        "amount_zscore": 4.2, "new_device": 1.0, "amount_usd": 2400.0,
        "countries_1h": 2.0,
    })
    assert result.decision == "decline"
    assert result.score >= 0.7
    reasons = {c["feature"] for c in result.contributions}
    assert {"txn_count_1m", "amount_zscore", "countries_1h"} <= reasons
    # Contributions are sorted by weight, heaviest first.
    weights = [c["weight"] for c in result.contributions]
    assert weights == sorted(weights, reverse=True)


def test_mid_risk_transaction_goes_to_review():
    result = score_transaction({
        "txn_count_1m": 1.0, "txn_count_5m": 2.0, "amount_sum_5m": 120.0,
        "amount_zscore": 3.5, "new_device": 1.0, "amount_usd": 300.0,
        "countries_1h": 1.0,
    })
    assert result.score == 0.4
    assert result.decision == "review"


def test_score_is_clamped_to_one():
    result = score_transaction({
        "txn_count_1m": 10.0, "txn_count_5m": 20.0, "amount_sum_5m": 99999.0,
        "amount_zscore": 9.0, "new_device": 1.0, "amount_usd": 9999.0,
        "countries_1h": 3.0,
    })
    assert result.score == 1.0
