"""Alert rules and the alert manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Alert:
    severity: str  # info | warning | critical
    rule: str
    message: str
    ts: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    context: dict = field(default_factory=dict)


class AlertManager:
    """Collects alerts; rules are evaluated by the pipeline."""

    def __init__(self) -> None:
        self.alerts: list[Alert] = []

    def raise_alert(self, severity: str, rule: str, message: str, context: dict | None = None) -> Alert:
        alert = Alert(severity=severity, rule=rule, message=message,
                      context=context or {})
        self.alerts.append(alert)
        return alert

    def list(self, severity: str | None = None) -> list[Alert]:
        if severity is None:
            return list(self.alerts)
        return [a for a in self.alerts if a.severity == severity]

    def clear(self) -> None:
        self.alerts.clear()
