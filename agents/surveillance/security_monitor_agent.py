"""SecurityMonitorAgent — accès suspects, tentatives non autorisées."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.surveillance.models import AlertSeverity, SecurityEvent
from core.events.bus import AsyncEventBus

_FAILED_AUTH_THRESHOLD = 5
_FAILED_AUTH_WINDOW = 300


@dataclass
class SecurityMonitorAgent(BaseAgent):
    """Détecte accès suspects et tentatives non autorisées (§80)."""

    event_bus: AsyncEventBus | None = None
    _events: deque[SecurityEvent] = field(default_factory=lambda: deque(maxlen=500))
    _failed_auth: dict[str, deque[datetime]] = field(default_factory=dict)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="security-monitor-agent",
            name="SecurityMonitorAgent",
            domain="surveillance",
            description=(
                "Surveille authentification, autorisation, accès suspects et anomalies de sécurité."
            ),
            permissions=["surveillance:read", "monitoring:security", "core:security"],
            tools=["list_security_events", "check_suspicious", "audit_trail"],
            scope=["surveillance", "security"],
            can=[
                "détecter tentatives d'authentification échouées répétées",
                "signaler accès non autorisés à des ressources",
                "agréger les événements de sécurité pour le dashboard",
            ],
            cannot=[
                "bloquer des comptes sans PolicyEngine",
                "exposer des secrets ou tokens en clair",
            ],
            priority_handling=["P0", "P1"],
            risk_level="HIGH",
            keywords=["security", "sécurité", "accès", "unauthorized", "suspect", "fraude"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def record_event(
        self,
        event_type: str,
        resource: str,
        *,
        actor_id: str | None = None,
        severity: AlertSeverity = "WARNING",
        details: str = "",
        blocked: bool = False,
        at: datetime | None = None,
    ) -> SecurityEvent:
        event = SecurityEvent(
            event_id=f"sec_{uuid4().hex[:10]}",
            event_type=event_type,
            actor_id=actor_id,
            resource=resource,
            severity=severity,
            timestamp=at or datetime.now(timezone.utc),
            details=details,
            blocked=blocked,
        )
        self._events.append(event)
        return event

    def record_auth_failure(self, actor_id: str, *, at: datetime | None = None) -> SecurityEvent | None:
        now = at or datetime.now(timezone.utc)
        attempts = self._failed_auth.setdefault(actor_id, deque(maxlen=20))
        attempts.append(now)
        recent = [t for t in attempts if (now - t).total_seconds() <= _FAILED_AUTH_WINDOW]
        if len(recent) >= _FAILED_AUTH_THRESHOLD:
            return self.record_event(
                "auth_brute_force_suspected",
                resource="auth/login",
                actor_id=actor_id,
                severity="CRITICAL",
                details=f"{len(recent)} échecs auth en {_FAILED_AUTH_WINDOW}s",
                blocked=True,
                at=now,
            )
        return self.record_event(
            "auth_failure",
            resource="auth/login",
            actor_id=actor_id,
            severity="WARNING",
            details="Tentative d'authentification échouée",
            at=now,
        )

    def record_unauthorized(
        self,
        actor_id: str | None,
        resource: str,
        *,
        details: str = "",
    ) -> SecurityEvent:
        return self.record_event(
            "unauthorized_access",
            resource=resource,
            actor_id=actor_id,
            severity="CRITICAL",
            details=details or f"Accès non autorisé à {resource}",
            blocked=True,
        )

    def list_critical(self) -> list[SecurityEvent]:
        return [e for e in self._events if e.severity == "CRITICAL"]

    def list_suspicious(self) -> list[SecurityEvent]:
        suspicious_types = {
            "auth_brute_force_suspected",
            "unauthorized_access",
            "suspicious_activity",
            "token_abuse",
        }
        return [e for e in self._events if e.event_type in suspicious_types]

    def get_snapshot(self) -> dict[str, Any]:
        return {
            "total_events": len(self._events),
            "critical": len(self.list_critical()),
            "suspicious": len(self.list_suspicious()),
            "recent": [e.to_dict() for e in list(self._events)[-20:]],
        }

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = input.context.get("action", "snapshot")
        if action == "suspicious":
            events = self.list_suspicious()
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"{len(events)} événement(s) suspect(s)",
                output={"events": [e.to_dict() for e in events]},
            )
        if action == "critical":
            events = self.list_critical()
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"{len(events)} événement(s) CRITICAL",
                output={"events": [e.to_dict() for e in events]},
            )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message="Snapshot sécurité",
            output=self.get_snapshot(),
        )

    async def health(self) -> dict[str, str]:
        critical = len(self.list_critical())
        if critical > 0:
            return {"status": "degraded", "details": f"{critical} événement(s) CRITICAL actifs"}
        return {"status": "healthy", "details": "SecurityMonitorAgent opérationnel"}
