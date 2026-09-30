"""Modèles d'audit — who, what, when, where, why, agent, tool, result."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4


class AuditResult(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    FAILED = "failed"
    PENDING = "pending"
    ESCALATED = "escalated"


@dataclass(frozen=True, slots=True)
class AuditLogEntry:
    """Entrée d'audit immuable."""

    who: str
    what: str
    when: datetime
    where: str
    why: str
    which_agent: str | None
    which_tool: str | None
    result: AuditResult
    audit_id: str = field(default_factory=lambda: f"aud_{uuid4().hex}")
    request_id: str = ""
    correlation_id: str = ""
    mission_id: str | None = None
    policy_id: str | None = None
    authorization_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        who: str,
        what: str,
        where: str,
        why: str,
        which_agent: str | None = None,
        which_tool: str | None = None,
        result: AuditResult = AuditResult.SUCCESS,
        request_id: str = "",
        correlation_id: str = "",
        mission_id: str | None = None,
        policy_id: str | None = None,
        authorization_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        return cls(
            who=who,
            what=what,
            when=datetime.now(timezone.utc),
            where=where,
            why=why,
            which_agent=which_agent,
            which_tool=which_tool,
            result=result,
            request_id=request_id,
            correlation_id=correlation_id,
            mission_id=mission_id,
            policy_id=policy_id,
            authorization_id=authorization_id,
            metadata=metadata or {},
        )

    def to_record(self) -> dict[str, Any]:
        """Sérialisation pour persistance PostgreSQL."""
        return {
            "audit_id": self.audit_id,
            "who": self.who,
            "what": self.what,
            "when": self.when,
            "where": self.where,
            "why": self.why,
            "which_agent": self.which_agent,
            "which_tool": self.which_tool,
            "result": self.result.value,
            "request_id": self.request_id,
            "correlation_id": self.correlation_id,
            "mission_id": self.mission_id,
            "policy_id": self.policy_id,
            "authorization_id": self.authorization_id,
            "metadata": self.metadata,
        }
