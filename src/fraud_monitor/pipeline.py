"""Fraud pipeline: stream -> features -> score -> drift -> alerts."""

from __future__ import annotations

import csv
import statistics
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .alerts import AlertManager
from .drift import drift_report, feature_freshness
from .features import Transaction, amount_zscore, compute_velocity_features
from .scoring import DECLINE_THRESHOLD, REVIEW_THRESHOLD, score_transaction
from .store import FeatureStore
from .stream import InMemoryBroker, generate_transactions

BASE_DIR = Path(__file__).resolve().parents[2]

DRIFT_FEATURES = ["amount_usd", "txn_count_1m", "txn_count_5m", "amount_sum_5m", "amount_zscore"]


def load_config(path: str | Path | None = None) -> dict:
    config_path = Path(path) if path else BASE_DIR / "config" / "monitor.yaml"
    if not config_path.exists():
        return {}
    with open(config_path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _read_transactions_csv(path: str | Path) -> list[Transaction]:
    txns = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            txns.append(Transaction(
                txn_id=row["txn_id"],
                card_id=row["card_id"],
                device_id=row["device_id"],
                amount_usd=float(row["amount_usd"]),
                merchant_category=row["merchant_category"],
                country=row["country"],
                ts=datetime.fromisoformat(row["ts"]),
            ))
    return txns


class FraudPipeline:
    """Stateful streaming pipeline (in-memory, demo scale)."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config = load_config(config_path)
        thresholds = self.config.get("thresholds", {})
        self.review_threshold = float(thresholds.get("review_score", REVIEW_THRESHOLD))
        self.decline_threshold = float(thresholds.get("decline_score", DECLINE_THRESHOLD))
        self.freshness_max_age = float(
            self.config.get("freshness", {}).get("max_age_seconds", 3600)
        )
        self.store = FeatureStore()
        self.alerts = AlertManager()
        self.broker = InMemoryBroker(
            partitions=int(self.config.get("broker", {}).get("partitions", 3))
        )
        self._current_samples: dict[str, list[float]] = {f: [] for f in DRIFT_FEATURES}
        self.reference = self._build_reference_samples()

    def _build_reference_samples(self) -> dict[str, list[float]]:
        """Reference distributions from the fixture CSV (or empty)."""
        ref_path = self.config.get("reference_file", "data/reference_transactions.csv")
        path = BASE_DIR / ref_path if not Path(ref_path).is_absolute() else Path(ref_path)
        samples: dict[str, list[float]] = {f: [] for f in DRIFT_FEATURES}
        if not path.exists():
            return samples
        history: dict[str, list[Transaction]] = {}
        devices: dict[str, set[str]] = {}
        for txn in _read_transactions_csv(path):
            card_history = history.setdefault(txn.card_id, [])
            features = compute_velocity_features(card_history, txn)
            amounts = [t.amount_usd for t in card_history]
            if len(amounts) >= 2:
                features["amount_zscore"] = amount_zscore(
                    txn.amount_usd, statistics.fmean(amounts), statistics.stdev(amounts)
                )
            else:
                features["amount_zscore"] = 0.0
            features["new_device"] = (
                0.0 if txn.device_id in devices.setdefault(txn.card_id, set()) else 1.0
            )
            features["amount_usd"] = txn.amount_usd
            for name in DRIFT_FEATURES:
                samples[name].append(features[name])
            card_history.append(txn)
            devices[txn.card_id].add(txn.device_id)
        return samples

    def process(self, txn: Transaction) -> dict:
        """Score one transaction and update features, drift and alerts."""
        history = self.store.history_for_card(txn.card_id)
        features = compute_velocity_features(history, txn)
        amounts = [t.amount_usd for t in history]
        if len(amounts) >= 2:
            features["amount_zscore"] = amount_zscore(
                txn.amount_usd, statistics.fmean(amounts), statistics.stdev(amounts)
            )
        else:
            features["amount_zscore"] = 0.0
        features["new_device"] = (
            0.0 if txn.device_id in self.store.known_devices(txn.card_id) else 1.0
        )
        features["amount_usd"] = txn.amount_usd

        scored = score_transaction(features)
        self.store.write_features(txn.card_id, features, txn.ts)
        self.store.record_transaction(txn, features, scored.score)
        for name in DRIFT_FEATURES:
            self._current_samples[name].append(features[name])

        if scored.decision == "decline":
            self.alerts.raise_alert(
                "critical", "HIGH_FRAUD_SCORE",
                f"Transaction {txn.txn_id} declined with score {scored.score}.",
                {"txn_id": txn.txn_id, "card_id": txn.card_id, "score": scored.score},
            )
        elif scored.decision == "review":
            self.alerts.raise_alert(
                "warning", "REVIEW_FRAUD_SCORE",
                f"Transaction {txn.txn_id} needs review with score {scored.score}.",
                {"txn_id": txn.txn_id, "card_id": txn.card_id, "score": scored.score},
            )
        return {
            "txn_id": txn.txn_id,
            "card_id": txn.card_id,
            "score": scored.score,
            "decision": scored.decision,
            "contributions": scored.contributions,
            "features": features,
        }

    def run_stream(self, n: int = 100, seed: int = 42, fraud_rate: float = 0.05) -> dict:
        """Push synthetic transactions through the broker, then score them."""
        txns = generate_transactions(n, seed=seed, fraud_rate=fraud_rate)
        for txn in txns:
            self.broker.produce("transactions", txn.card_id, txn)
        decisions = {"approve": 0, "review": 0, "decline": 0}
        for partition in sorted(self.broker.offsets("transactions")):
            for txn in self.broker.consume("transactions", partition, 0):
                result = self.process(txn)
                decisions[result["decision"]] += 1
        return {
            "processed": len(txns),
            "decisions": decisions,
            "alerts": len(self.alerts.alerts),
        }

    def drift(self) -> dict:
        return drift_report(self.reference, self._current_samples)

    def freshness(self, card_id: str) -> dict:
        now = datetime.now(timezone.utc).timestamp()
        online = self.store.read_online(card_id)
        return {
            name: feature_freshness(
                datetime.fromisoformat(info["last_seen"]).timestamp(),
                now, self.freshness_max_age,
            )
            for name, info in online.items()
        }
