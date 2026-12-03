"""Transaction model and Feast-style feature definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, Field


class Transaction(BaseModel):
    """One synthetic card transaction."""

    txn_id: str
    card_id: str
    device_id: str
    amount_usd: float = Field(ge=0.0)
    merchant_category: str
    country: str
    ts: datetime


@dataclass
class Feature:
    """One online feature: name, type, and freshness TTL in seconds."""

    name: str
    dtype: str
    ttl_seconds: int


@dataclass
class FeatureView:
    """A Feast-style feature view: features served together per entity."""

    name: str
    entities: list[str]
    features: list[Feature] = field(default_factory=list)
    online: bool = True


# The feature views this service computes and serves.
CARD_VELOCITY_VIEW = FeatureView(
    name="card_velocity",
    entities=["card_id"],
    features=[
        Feature("txn_count_1m", "int", ttl_seconds=3600),
        Feature("txn_count_5m", "int", ttl_seconds=3600),
        Feature("txn_count_1h", "int", ttl_seconds=86400),
        Feature("amount_sum_5m", "float", ttl_seconds=3600),
        Feature("amount_max_1h", "float", ttl_seconds=86400),
    ],
)

CARD_BEHAVIOUR_VIEW = FeatureView(
    name="card_behaviour",
    entities=["card_id"],
    features=[
        Feature("amount_zscore", "float", ttl_seconds=86400),
        Feature("new_device", "int", ttl_seconds=86400),
        Feature("countries_1h", "int", ttl_seconds=3600),
    ],
)

ALL_FEATURE_VIEWS = [CARD_VELOCITY_VIEW, CARD_BEHAVIOUR_VIEW]


def compute_velocity_features(
    history: list[Transaction], txn: Transaction
) -> dict[str, float]:
    """Velocity features for ``txn`` from the card's recent history.

    ``history`` holds earlier transactions for the same card, oldest
    first. Windows are relative to the new transaction's timestamp.
    """
    windows = {"1m": 60, "5m": 300, "1h": 3600}
    features: dict[str, float] = {}
    for label, seconds in windows.items():
        window = [t for t in history if (txn.ts - t.ts).total_seconds() <= seconds]
        features[f"txn_count_{label}"] = float(len(window) + 1)
        if label in {"5m", "1h"}:
            features[f"amount_sum_{label}"] = float(
                sum(t.amount_usd for t in window) + txn.amount_usd
            )
    history_amounts = [t.amount_usd for t in history]
    features["amount_max_1h"] = float(max(history_amounts + [txn.amount_usd]))
    features["countries_1h"] = float(
        len({t.country for t in history
             if (txn.ts - t.ts).total_seconds() <= 3600} | {txn.country})
    )
    return features


def amount_zscore(amount: float, baseline_mean: float, baseline_std: float) -> float:
    """Standardised amount against the card's historical baseline."""
    if baseline_std <= 0:
        return 0.0
    return (amount - baseline_mean) / baseline_std
