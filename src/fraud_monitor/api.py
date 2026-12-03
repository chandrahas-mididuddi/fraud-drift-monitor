"""FastAPI service for the fraud monitor."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .features import Transaction
from .pipeline import FraudPipeline


class StreamRunRequest(BaseModel):
    n: int = 100
    seed: int = 42
    fraud_rate: float = 0.05


def create_app(pipeline: FraudPipeline | None = None) -> FastAPI:
    pipe = pipeline or FraudPipeline()
    app = FastAPI(title="fraud-drift-monitor", version="0.1.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "processed": len(pipe.store.offline_log)}

    @app.post("/v1/transactions")
    def score_one(txn: Transaction) -> dict:
        return pipe.process(txn)

    @app.post("/v1/stream/run")
    def run_stream(payload: StreamRunRequest) -> dict:
        return pipe.run_stream(n=payload.n, seed=payload.seed, fraud_rate=payload.fraud_rate)

    @app.get("/v1/drift")
    def get_drift() -> dict:
        return {"features": pipe.drift()}

    @app.get("/v1/alerts")
    def get_alerts(severity: str | None = None) -> dict:
        return {"alerts": [a.__dict__ for a in pipe.alerts.list(severity)]}

    @app.get("/v1/features/{card_id}")
    def get_features(card_id: str) -> dict:
        online = pipe.store.read_online(card_id)
        if not online:
            raise HTTPException(status_code=404, detail="No features for this card.")
        return {
            "card_id": card_id,
            "features": online,
            "freshness": pipe.freshness(card_id),
        }

    return app


app = create_app()
