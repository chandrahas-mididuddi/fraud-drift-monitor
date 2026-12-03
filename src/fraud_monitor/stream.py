"""Synthetic transaction stream and a Kafka-style in-memory broker."""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone

from .features import Transaction

MERCHANT_CATEGORIES = ["grocery", "electronics", "travel", "dining", "fuel", "online_retail"]
COUNTRIES = ["US", "US", "US", "CA", "GB", "DE"]


def generate_transactions(
    n: int, seed: int = 42, fraud_rate: float = 0.05,
    start: datetime | None = None,
) -> list[Transaction]:
    """Deterministic synthetic transactions.

    A small share (``fraud_rate``) are burst-pattern transactions: the
    same card, high amounts, seconds apart, sometimes from a new
    country — the pattern the scorer is built to catch.
    """
    rng = random.Random(seed)
    base = start or datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
    txns: list[Transaction] = []
    cards = [f"card-{i:03d}" for i in range(20)]
    devices = [f"device-{i:03d}" for i in range(30)]
    clock = base
    for i in range(n):
        is_fraud = rng.random() < fraud_rate
        if is_fraud and txns:
            # Burst on a card seen recently, high amount, new country.
            victim = rng.choice(txns[-10:])
            card_id, device_id = victim.card_id, f"device-new-{i}"
            amount = round(rng.uniform(800, 2500), 2)
            country = rng.choice(["NG", "RU", "BR"])
            clock = victim.ts + timedelta(seconds=rng.randint(5, 45))
        else:
            card_id = rng.choice(cards)
            device_id = rng.choice(devices)
            amount = round(rng.lognormvariate(3.5, 0.8), 2)
            country = rng.choice(COUNTRIES)
            clock = clock + timedelta(seconds=rng.randint(20, 240))
        txns.append(Transaction(
            txn_id=f"txn-{i:06d}",
            card_id=card_id,
            device_id=device_id,
            amount_usd=amount,
            merchant_category=rng.choice(MERCHANT_CATEGORIES),
            country=country,
            ts=clock,
        ))
    return txns


class InMemoryBroker:
    """A Kafka-style broker: topics, key-partitioned, offset-tracked.

    Purely in-memory; it exists so the pipeline code reads like a
    streaming consumer (produce -> consume by offset) rather than a
    plain list loop.
    """

    def __init__(self, partitions: int = 3) -> None:
        self.partitions = partitions
        self._topics: dict[str, dict[int, list]] = {}

    @staticmethod
    def _partition(key: str, partitions: int) -> int:
        digest = hashlib.sha256(key.encode()).hexdigest()
        return int(digest, 16) % partitions

    def produce(self, topic: str, key: str, value: object) -> tuple[int, int]:
        partition = self._partition(key, self.partitions)
        log = self._topics.setdefault(topic, {}).setdefault(partition, [])
        log.append(value)
        return partition, len(log) - 1

    def consume(self, topic: str, partition: int, offset: int) -> list:
        return self._topics.get(topic, {}).get(partition, [])[offset:]

    def offsets(self, topic: str) -> dict[int, int]:
        return {
            p: len(log) for p, log in self._topics.get(topic, {}).items()
        }
