"""Online scoring: weighted, explainable fraud score from features."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ScoreResult:
    score: float
    decision: str  # approve | review | decline
    contributions: list[dict]


# Each rule: (feature, threshold, weight, reason). The score is the sum
# of the weights of the rules that fire, clamped to [0, 1]. Weights are
# demo values tuned against the synthetic stream in data/, not fitted
# on real fraud data.
RULES = [
    ("txn_count_1m", 3.0, 0.25, "3+ transactions in the last minute"),
    ("txn_count_5m", 6.0, 0.20, "6+ transactions in the last 5 minutes"),
    ("amount_sum_5m", 5000.0, 0.20, "over $5,000 spent in the last 5 minutes"),
    ("amount_zscore", 3.0, 0.25, "amount 3+ std above the card baseline"),
    ("new_device", 0.5, 0.15, "first transaction from this device"),
    ("amount_usd", 2000.0, 0.10, "single transaction over $2,000"),
    ("countries_1h", 1.5, 0.30, "transactions from 2+ countries in the last hour"),
]

REVIEW_THRESHOLD = 0.4
DECLINE_THRESHOLD = 0.7


def score_transaction(features: dict[str, float]) -> ScoreResult:
    """Score one transaction's feature dict; return score + reasons."""
    contributions = []
    total = 0.0
    for name, threshold, weight, reason in RULES:
        value = features.get(name, 0.0)
        if value > threshold:
            total += weight
            contributions.append(
                {"feature": name, "value": value, "threshold": threshold,
                 "weight": weight, "reason": reason}
            )
    contributions.sort(key=lambda c: c["weight"], reverse=True)
    score = min(total, 1.0)
    if score >= DECLINE_THRESHOLD:
        decision = "decline"
    elif score >= REVIEW_THRESHOLD:
        decision = "review"
    else:
        decision = "approve"
    return ScoreResult(score=round(score, 3), decision=decision,
                       contributions=contributions)
