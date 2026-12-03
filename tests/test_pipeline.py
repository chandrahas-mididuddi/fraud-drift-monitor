"""Pipeline tests: end-to-end scoring, alerts, drift, freshness."""

from datetime import datetime, timedelta, timezone

from fraud_monitor.features import Transaction


def _txn(txn_id, card, amount, ts, country="US", device="device-001"):
    return Transaction(
        txn_id=txn_id, card_id=card, device_id=device,
        amount_usd=amount, merchant_category="grocery",
        country=country, ts=ts,
    )


BASE = datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)


def test_benign_transaction_approves_and_stores_features(pipeline):
    result = pipeline.process(_txn("t1", "card-001", 45.0, BASE))
    # First transaction from a new device adds 0.15 — still an approve.
    assert result["score"] == 0.15
    assert result["decision"] == "approve"
    assert result["contributions"][0]["feature"] == "new_device"
    online = pipeline.store.read_online("card-001")
    assert online["txn_count_1m"]["value"] == 1.0
    assert pipeline.alerts.list() == []


def test_burst_across_cards_declines_and_alerts(pipeline):
    # Seed the card with normal history, then fire a burst.
    for i in range(3):
        pipeline.process(_txn(f"h{i}", "card-001", 40.0, BASE + timedelta(minutes=i * 30)))
    burst_ts = BASE + timedelta(hours=2)
    for i in range(4):
        result = pipeline.process(
            _txn(f"b{i}", "card-001", 900.0, burst_ts + timedelta(seconds=i * 10),
                 country="NG" if i == 3 else "US", device=f"device-new-{i}")
        )
    assert result["decision"] == "decline"
    critical = pipeline.alerts.list(severity="critical")
    assert len(critical) >= 1
    assert critical[0].rule == "HIGH_FRAUD_SCORE"


def test_run_stream_summary_counts(pipeline):
    summary = pipeline.run_stream(n=100, seed=42, fraud_rate=0.05)
    assert summary["processed"] == 100
    total = sum(summary["decisions"].values())
    assert total == 100
    assert summary["decisions"]["decline"] >= 1  # seeded bursts exist
    assert len(pipeline.store.offline_log) == 100


def test_drift_report_fills_after_stream(pipeline):
    pipeline.reference = {
        "amount_usd": [30.0, 45.0, 60.0, 25.0, 80.0, 40.0, 55.0, 35.0],
        "txn_count_1m": [1.0] * 8,
        "txn_count_5m": [1.0, 2.0, 1.0, 1.0, 2.0, 1.0, 1.0, 2.0],
        "amount_sum_5m": [30.0, 45.0, 60.0, 25.0, 80.0, 40.0, 55.0, 35.0],
        "amount_zscore": [0.0] * 8,
    }
    pipeline.run_stream(n=50, seed=7, fraud_rate=0.05)
    report = pipeline.drift()
    assert set(report) == set(pipeline.reference)
    assert all(r["current_n"] == 50 for r in report.values())
    assert all(r["status"] in {"stable", "warning", "drift"} for r in report.values())


def test_freshness_report_for_known_card(pipeline):
    pipeline.process(_txn("t1", "card-001", 45.0, BASE))
    freshness = pipeline.freshness("card-001")
    assert "txn_count_1m" in freshness
    # Written at BASE (2026-01-01), so it is stale relative to now.
    assert freshness["txn_count_1m"]["status"] == "stale"
