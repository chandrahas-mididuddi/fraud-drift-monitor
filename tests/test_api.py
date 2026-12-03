"""API tests: score, stream, drift, alerts, features."""

import pytest
from fastapi.testclient import TestClient

from fraud_monitor.api import create_app
from fraud_monitor.pipeline import FraudPipeline


@pytest.fixture()
def client(tmp_path):
    pipe = FraudPipeline.__new__(FraudPipeline)
    from fraud_monitor.alerts import AlertManager
    from fraud_monitor.store import FeatureStore
    from fraud_monitor.stream import InMemoryBroker

    pipe.config = {}
    pipe.review_threshold = 0.4
    pipe.decline_threshold = 0.7
    pipe.freshness_max_age = 3600.0
    pipe.store = FeatureStore()
    pipe.alerts = AlertManager()
    pipe.broker = InMemoryBroker(partitions=3)
    pipe._current_samples = {f: [] for f in
                             ["amount_usd", "txn_count_1m", "txn_count_5m",
                              "amount_sum_5m", "amount_zscore"]}
    pipe.reference = {f: [] for f in pipe._current_samples}
    return TestClient(create_app(pipe))


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_score_single_transaction(client):
    response = client.post("/v1/transactions", json={
        "txn_id": "t1", "card_id": "card-001", "device_id": "device-001",
        "amount_usd": 45.0, "merchant_category": "grocery",
        "country": "US", "ts": "2026-01-01T09:00:00Z",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "approve"
    assert body["features"]["txn_count_1m"] == 1.0


def test_run_stream_then_drift_and_alerts(client):
    run = client.post("/v1/stream/run", json={"n": 100, "seed": 42, "fraud_rate": 0.05})
    assert run.status_code == 200
    assert run.json()["processed"] == 100

    drift = client.get("/v1/drift").json()["features"]
    assert set(drift) == {
        "amount_usd", "txn_count_1m", "txn_count_5m", "amount_sum_5m", "amount_zscore",
    }
    assert all(v["current_n"] == 100 for v in drift.values())

    alerts = client.get("/v1/alerts").json()["alerts"]
    assert len(alerts) >= 1
    assert any(a["severity"] == "critical" for a in alerts)

    critical = client.get("/v1/alerts", params={"severity": "critical"}).json()["alerts"]
    assert all(a["severity"] == "critical" for a in critical)


def test_features_endpoint(client):
    client.post("/v1/transactions", json={
        "txn_id": "t1", "card_id": "card-001", "device_id": "device-001",
        "amount_usd": 45.0, "merchant_category": "grocery",
        "country": "US", "ts": "2026-01-01T09:00:00Z",
    })
    response = client.get("/v1/features/card-001")
    assert response.status_code == 200
    assert "txn_count_1m" in response.json()["features"]
    assert response.json()["freshness"]["txn_count_1m"]["status"] == "stale"


def test_features_unknown_card_404s(client):
    assert client.get("/v1/features/card-999").status_code == 404


def test_reference_csv_loads():
    from pathlib import Path

    ref = Path(__file__).resolve().parents[1] / "data" / "reference_transactions.csv"
    cur = Path(__file__).resolve().parents[1] / "data" / "current_transactions.csv"
    assert sum(1 for _ in open(ref)) == 501  # header + 500 rows
    assert sum(1 for _ in open(cur)) == 201  # header + 200 rows
