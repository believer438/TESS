"""Audit Agent — traçabilité et journalisation via Event Bus."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class AuditEntry:
    audit_id: str
    agent_id: str
    action: str
    mission_id: str
    correlation_id: str
    details: dict[str, Any]
    timestamp: str


@dataclass
class AuditAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)
    _log: list[AuditEntry] = field(default_factory=list, init=False)
    _counter: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="audit-agent",
            name="Audit Agent",
            domain="core",
            description="Traçabilité, journalisation et conformité des opérations.",
            permissions=["core:audit"],
            tools=["log_action", "generate_audit_report"],
            scope=["core", "audit"],
            can=[
                "enregistrer chaque action sensible",
                "publier des événements d'audit",
                "générer un rapport par mission",
            ],
            cannot=[
                "supprimer des entrées d'audit",
                "masquer des actions refusées par la policy",
                "accéder aux systèmes externes",
            ],
            keywords=["audit", "historique", "trace", "log"],
            risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("audit_action", "log_action"))
        details = dict(input.context.get("audit_details", {}))
        details.setdefault("intent_snippet", input.intent[:120])

        if action == "generate_report":
            report = self.generate_report(input.mission_id)
            output = {"report": report}
            message = f"Rapport d'audit: {len(report)} entrée(s)."
        else:
            entry = await self.log_and_emit(
                agent_id=str(input.context.get("source_agent", input.context.get("step_id", "unknown"))),
                action=str(input.context.get("logged_action", input.context.get("action", "agent.handle"))),
                mission_id=input.mission_id,
                correlation_id=input.correlation_id,
                details=details,
            )
            output = {"audit_id": entry.audit_id, "logged": True}
            message = "Action journalisée."

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )

    def log_action(
        self,
        agent_id: str,
        action: str,
        mission_id: str,
        correlation_id: str,
        details: dict[str, Any],
    ) -> AuditEntry:
        self._counter += 1
        entry = AuditEntry(
            audit_id=f"aud_{self._counter}",
            agent_id=agent_id,
            action=action,
            mission_id=mission_id,
            correlation_id=correlation_id,
            details=details,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        self._log.append(entry)
        return entry

    async def log_and_emit(
        self,
        agent_id: str,
        action: str,
        mission_id: str,
        correlation_id: str,
        details: dict[str, Any],
    ) -> AuditEntry:
        entry = self.log_action(agent_id, action, mission_id, correlation_id, details)
        await self.emit(
            "audit.action.logged",
            correlation_id,
            {
                "audit_id": entry.audit_id,
                "agent_id": agent_id,
                "action": action,
                "mission_id": mission_id,
                "details": details,
            },
        )
        return entry

    def generate_report(self, mission_id: str) -> list[dict[str, Any]]:
        return [
            {
                "audit_id": e.audit_id,
                "agent_id": e.agent_id,
                "action": e.action,
                "timestamp": e.timestamp,
                "details": e.details,
            }
            for e in self._log
            if e.mission_id == mission_id
        ]
