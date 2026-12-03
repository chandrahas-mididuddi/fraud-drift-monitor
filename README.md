# Fraud Drift Monitor

Score card transactions as they stream in, watch the feature
distributions for drift, and raise alerts when scores spike, drift
crosses a threshold, or a feature goes stale.

> **Portfolio demo.** Every transaction in this repo is synthetic,
> generated locally with a fixed seed. There are no real transactions,
> no real fraud labels, and no production metrics — the numbers in the
> sample reports come from the synthetic fixtures in `data/`.

## Why

Fraud models rot. The transaction mix shifts (new merchants, new
countries, new attack patterns), features go stale when an upstream
feed breaks, and a model that was right last month silently degrades.
This service closes that loop in one place: **velocity features**
computed online, an **explainable score** per transaction, **PSI drift**
against a reference distribution, **feature freshness** checks, and
**alerts** when any of them trip.

On the synthetic fixtures in `data/`, a 200-transaction stream at an
8% burst rate produces several declines and a drift warning on
`amount_sum_5m` — see [Sample run](#sample-run).

## Architecture

```
  synthetic stream ──▶ InMemoryBroker ──▶ consume by partition
  (seeded generator)   (Kafka-style)          │
                                              ▼
                                    ┌──────────────────┐
                                    │ Feature store    │  Feast-style
                                    │ (online + log)   │  feature views
                                    └────────┬─────────┘
                                             ▼
                                    ┌──────────────────┐
                                    │ Velocity features│  1m / 5m / 1h
                                    │ + z-score, device│  windows
                                    └────────┬─────────┘
                                             ▼
                        ┌───────────────────────────────┐
                        │ Scoring (weighted rules)      │  approve /
                        │ 0.4 review · 0.7 decline      │  review /
                        │ with per-rule contributions   │  decline
                        └───────────┬───────────────────┘
                                    │
              ┌─────────────────────┼─────────────────────┐
              ▼                     ▼                     ▼
     ┌───────────────┐   ┌─────────────────┐   ┌─────────────────┐
     │ PSI drift vs  │   │ Feature         │   │ Alerts          │
     │ reference     │   │ freshness       │   │ (critical /     │
     │ distribution  │   │ (last-seen age) │   │  warning)       │
     └───────────────┘   └─────────────────┘   └─────────────────┘
```

### Features (Feast-style views)

| View | Features |
|---|---|
| `card_velocity` | `txn_count_1m`, `txn_count_5m`, `txn_count_1h`, `amount_sum_5m`, `amount_max_1h` |
| `card_behaviour` | `amount_zscore` (vs card baseline), `new_device`, `countries_1h` |

### Scoring

Weighted rules, each with a human-readable reason — the score is
explainable by construction. The weights are demo values tuned
against the synthetic stream, not fitted on real fraud data.

| Rule | Weight |
|---|---|
| 3+ transactions in the last minute | 0.25 |
| 6+ transactions in the last 5 minutes | 0.20 |
| Over $5,000 in the last 5 minutes | 0.20 |
| Amount 3+ std above the card baseline | 0.25 |
| First transaction from this device | 0.15 |
| Single transaction over $2,000 | 0.10 |
| Transactions from 2+ countries in the last hour | 0.30 |

### Drift

Population Stability Index (PSI) per feature, reference vs current
samples, 10 quantile bins: **< 0.10 stable, 0.10–0.25 warning, >
0.25 drift**. Out-of-range values are clipped into the edge bins
instead of being dropped.

### Freshness

Every online feature carries a last-seen timestamp. A feature is
**stale** when it has not been written within `max_age_seconds`
(1 hour default), **missing** when never seen.

## Quick start

```bash
git clone <repo-url> && cd fraud-drift-monitor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn fraud_monitor.api:app --host 0.0.0.0 --port 8000
```

Or with Docker:

```bash
docker build -t fraud-monitor .
docker run -p 8000:8000 fraud-monitor
```

## Example requests

```bash
# Score one transaction
curl -X POST localhost:8000/v1/transactions \
  -H 'Content-Type: application/json' \
  -d '{"txn_id": "txn-000001", "card_id": "card-001", "device_id": "device-001",
       "amount_usd": 45.0, "merchant_category": "grocery", "country": "US",
       "ts": "2026-01-01T09:00:00Z"}'
```

```json
{
  "txn_id": "txn-000001",
  "score": 0.15,
  "decision": "approve",
  "contributions": [{"feature": "new_device", "weight": 0.15,
                     "reason": "first transaction from this device"}],
  "features": {"txn_count_1m": 1.0, "amount_zscore": 0.0, "...": "..."}
}
```

```bash
# Run a synthetic stream through the broker (200 txns, 8% burst rate)
curl -X POST localhost:8000/v1/stream/run \
  -H 'Content-Type: application/json' \
  -d '{"n": 200, "seed": 99, "fraud_rate": 0.08}'

# Drift report (PSI per feature vs the reference fixture)
curl localhost:8000/v1/drift

# Alerts raised so far
curl localhost:8000/v1/alerts
curl "localhost:8000/v1/alerts?severity=critical"

# Online features + freshness for one card
curl localhost:8000/v1/features/card-001
```

## Sample run

Reference fixture: 500 synthetic transactions at a 2% burst rate.
Current stream: 200 transactions at an 8% burst rate (seed 99).

| Check | Result on the synthetic fixtures |
|---|---|
| Transactions processed | 200 |
| Declines | a handful of burst transactions (new device + new country + velocity) |
| Drift on `amount_sum_5m` | warning (PSI ≈ 0.13) — the burst rate is 4× the reference |
| Drift on `txn_count_1m` | stable (PSI 0.0) |

Reproduce it with `POST /v1/stream/run {"n": 200, "seed": 99,
"fraud_rate": 0.08}` followed by `GET /v1/drift`. Your numbers will
match exactly — the generator is seeded.

## Configuration

Everything lives in `config/monitor.yaml`:

- **thresholds** — review / decline score cutoffs
- **psi** — stable / warning cutoffs
- **freshness** — max age before a feature is stale
- **broker** — in-memory broker partitions
- **reference_file** — CSV used as the PSI reference distribution

## Tests

```bash
pip install -r requirements-dev.txt
PYTHONPATH=src pytest -q
```

Tests cover velocity windows, scoring decisions and explanations,
PSI math (identical / shifted / empty), freshness states, the
deterministic generator, broker partition/offset semantics, the full
pipeline (burst → decline + alert, drift after a stream), and the
FastAPI endpoints — all offline on synthetic data.

## Limitations

- The scorer is a weighted rules engine, not a trained model — it
  demonstrates online scoring and explainability, not production
  fraud detection. A real system fits the weights (or a model) on
  labelled data and validates with proper backtesting.
- The broker, feature store and alert manager are in-memory;
  restarting the service clears them. A real deployment uses Kafka,
  Feast (or equivalent) and a durable alerting path.
- PSI bins come from the reference quantiles; a reference with very
  few distinct values collapses bins. The reference fixture has 500
  rows, which is enough for the demo.
- The synthetic generator's "fraud" is a burst pattern (same card,
  high amounts, seconds apart, new country) — one pattern among many,
  chosen because velocity features catch it.
