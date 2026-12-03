"""Drift detection (PSI) and feature freshness checks."""

from __future__ import annotations

import math

# PSI interpretation thresholds (standard practice).
PSI_STABLE_MAX = 0.1
PSI_WARNING_MAX = 0.25
_EPSILON = 1e-4


def _quantile_bins(reference: list[float], n_bins: int = 10) -> list[float]:
    """Bin edges from reference quantiles (equal-frequency bins)."""
    ordered = sorted(reference)
    if not ordered:
        return []
    edges = [ordered[0]]
    for i in range(1, n_bins):
        edges.append(ordered[min(int(i * len(ordered) / n_bins), len(ordered) - 1)])
    edges.append(ordered[-1] + 1e-9)
    # Drop duplicates (constant features collapse bins).
    return sorted(set(edges))


def _bin_proportions(values: list[float], edges: list[float]) -> list[float]:
    counts = [0] * (len(edges) - 1)
    for value in values:
        if value < edges[0]:
            counts[0] += 1  # clip below-range values into the first bin
        elif value >= edges[-1]:
            counts[-1] += 1  # clip above-range values into the last bin
        else:
            for i in range(len(edges) - 1):
                if edges[i] <= value < edges[i + 1]:
                    counts[i] += 1
                    break
    total = max(len(values), 1)
    return [c / total for c in counts]


def psi(expected: list[float], actual: list[float], n_bins: int = 10) -> float:
    """Population Stability Index between two samples.

    0.0 means identical distributions. Values above 0.25 signal
    meaningful drift. Returns 0.0 for empty inputs.
    """
    if not expected or not actual:
        return 0.0
    edges = _quantile_bins(expected, n_bins)
    if len(edges) < 2:
        return 0.0
    expected_pct = _bin_proportions(expected, edges)
    actual_pct = _bin_proportions(actual, edges)
    total = 0.0
    for e, a in zip(expected_pct, actual_pct):
        e = max(e, _EPSILON)
        a = max(a, _EPSILON)
        total += (a - e) * math.log(a / e)
    return round(total, 4)


def drift_status(psi_value: float) -> str:
    if psi_value < PSI_STABLE_MAX:
        return "stable"
    if psi_value < PSI_WARNING_MAX:
        return "warning"
    return "drift"


def drift_report(
    reference: dict[str, list[float]], current: dict[str, list[float]]
) -> dict[str, dict]:
    """Per-feature PSI between reference and current samples."""
    report: dict[str, dict] = {}
    for feature, ref_values in reference.items():
        cur_values = current.get(feature, [])
        value = psi(ref_values, cur_values)
        report[feature] = {
            "psi": value,
            "status": drift_status(value),
            "reference_n": len(ref_values),
            "current_n": len(cur_values),
        }
    return report


def feature_freshness(
    last_seen_ts: float | None, now_ts: float, max_age_seconds: float
) -> dict:
    """Freshness of one feature: fresh, stale, or never seen."""
    if last_seen_ts is None:
        return {"status": "missing", "age_seconds": None}
    age = now_ts - last_seen_ts
    return {
        "status": "fresh" if age <= max_age_seconds else "stale",
        "age_seconds": round(age, 1),
    }
