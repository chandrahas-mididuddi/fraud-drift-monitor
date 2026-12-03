"""Online feature store (Feast-style) with an offline log."""

from __future__ import annotations

from datetime import datetime

from .features import Transaction


class FeatureStore:
    """In-memory online store + append-only offline log.

    The online store holds the latest feature values per entity with
    write timestamps (used for freshness checks). The offline log keeps
    every scored transaction for drift comparison and backfill.
    """

    def __init__(self) -> None:
        self._online: dict[str, dict[str, tuple[float, datetime]]] = {}
        self._history: dict[str, list[Transaction]] = {}
        self._devices: dict[str, set[str]] = {}
        self.offline_log: list[dict] = []

    def history_for_card(self, card_id: str) -> list[Transaction]:
        return list(self._history.get(card_id, []))

    def known_devices(self, card_id: str) -> set[str]:
        return set(self._devices.get(card_id, set()))

    def write_features(
        self, card_id: str, features: dict[str, float], ts: datetime
    ) -> None:
        store = self._online.setdefault(card_id, {})
        for name, value in features.items():
            store[name] = (value, ts)

    def read_online(self, card_id: str) -> dict[str, dict]:
        return {
            name: {"value": value, "last_seen": seen.isoformat()}
            for name, (value, seen) in self._online.get(card_id, {}).items()
        }

    def record_transaction(self, txn: Transaction, features: dict[str, float], score: float) -> None:
        self._history.setdefault(txn.card_id, []).append(txn)
        self._devices.setdefault(txn.card_id, set()).add(txn.device_id)
        self.offline_log.append(
            {
                "txn_id": txn.txn_id,
                "card_id": txn.card_id,
                "amount_usd": txn.amount_usd,
                "score": score,
                "features": features,
                "ts": txn.ts.isoformat(),
            }
        )
