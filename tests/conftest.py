import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fraud_monitor.pipeline import FraudPipeline  # noqa: E402


@pytest.fixture()
def pipeline(tmp_path):
    # Fresh pipeline with an empty reference (no fixture) for unit tests.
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
    return pipe
