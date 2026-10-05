"""Contrat et service de l'état factuel d'une situation.

Une situation sépare ce que l'utilisateur affirme de ce que TESS connaît,
vérifie ou ignore. Le service ne décide jamais d'une action externe : il
normalise et persiste uniquement l'état produit par le Core/Orchestrator.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class SituationClaimStatus(StrEnum):
    CLAIMED = "CLAIMED"
    KNOWN = "KNOWN"
    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"
    CONTRADICTED = "CONTRADICTED"
    STALE = "STALE"


class SituationState(BaseModel):
    situation_id: str
    case_id: str
    user_id: str
    session_id: str
    objective: str | None = None
    claims: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    entities: list[dict[str, Any]] = Field(default_factory=list)
    location: dict[str, Any] | str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    risks: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    actions: list[dict[str, Any]] = Field(default_factory=list)
    pending_actions: list[dict[str, Any]] = Field(default_factory=list)
    constraints: list[dict[str, Any]] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: str = "OPEN"
    provenance: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SituationStateService:
    """Persists Situation State through a store or explicit local fallback."""

    def __init__(self, *, path: str | Path | None = None, store: Any | None = None) -> None:
        self.path = Path(path or os.getenv("TESS_SITUATIONS_PATH", "data/runtime/situations.json"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store = store
        self._records: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        if self.store is None:
            self._load()

    async def get(self, situation_id: str, user_id: str) -> SituationState | None:
        async with self._lock:
            if self.store is not None:
                return await self.store.get(situation_id, user_id)
            payload = self._records.get(situation_id)
            if not payload or payload.get("user_id") != user_id:
                return None
            return self._parse(payload)

    async def get_for_case(self, case_id: str, user_id: str) -> SituationState | None:
        async with self._lock:
            if self.store is not None:
                return await self.store.get_for_case(case_id, user_id)
            matches = [
                self._parse(payload)
                for payload in self._records.values()
                if payload.get("case_id") == case_id and payload.get("user_id") == user_id
            ]
            matches = [item for item in matches if item is not None]
            return max(matches, key=lambda item: item.updated_at) if matches else None

    async def list_for_user(self, user_id: str) -> list[SituationState]:
        """Return situation projections owned by one user only."""
        async with self._lock:
            if self.store is not None:
                return await self.store.list_for_user(user_id)
            records = [
                self._parse(payload)
                for payload in self._records.values()
                if payload.get("user_id") == user_id
            ]
            return sorted(
                (item for item in records if item is not None),
                key=lambda item: item.updated_at,
                reverse=True,
            )

    async def upsert(self, state: SituationState) -> SituationState:
        async with self._lock:
            state.updated_at = datetime.now(UTC)
            if self.store is not None:
                await self.store.save(state)
            else:
                self._records[state.situation_id] = state.model_dump(mode="json")
                await self._persist()
            return state

    async def sync_case(self, case: Any) -> SituationState:
        """Project the current case into a typed fact/state representation."""
        previous = await self.get_for_case(case.case_id, case.user_id)
        now = datetime.now(UTC)
        collected = dict(getattr(case, "collected", {}) or {})
        context = dict(getattr(case, "situation_context", {}) or {})
        facts = [
            {"value": str(value), "status": SituationClaimStatus.CLAIMED.value, "source": "user"}
            for value in (collected.get("facts") or [])
            if str(value).strip()
        ]
        description = getattr(case, "description", None) or getattr(case, "draft_text", None)
        claims = list(previous.claims if previous else [])
        if description:
            claims = [
                claim for claim in claims
                if not (claim.get("predicate") == "description" and claim.get("source") == "user")
            ]
            claims.append({
                "claim_id": f"claim_{uuid4().hex[:12]}",
                "predicate": "description",
                "value": description,
                "status": SituationClaimStatus.CLAIMED.value,
                "source": "user",
                "observed_at": now.isoformat(),
            })
        known_fields = set(collected.get("known_fields") or [])
        missing = list(collected.get("missing_information") or [])
        risks: list[dict[str, Any]] = []
        if getattr(case, "danger_immediate", None) is not None:
            risks.append({
                "type": "danger_immediate",
                "value": bool(case.danger_immediate),
                "status": SituationClaimStatus.KNOWN.value,
                "source": "user",
            })
        status = self._status_for_case(getattr(case, "status", "DRAFT"))
        state = SituationState(
            situation_id=previous.situation_id if previous else f"situation_{uuid4().hex[:12]}",
            case_id=case.case_id,
            user_id=case.user_id,
            session_id=case.session_id,
            objective=getattr(case, "requested_action", None) or getattr(case, "title", None),
            claims=claims,
            facts=facts,
            unknowns=missing,
            entities=list(context.get("entities") or []),
            location=getattr(case, "location", None) or context.get("location"),
            events=list(getattr(case, "events", []) or []),
            risks=risks,
            evidence=list(getattr(case, "evidence", []) or []),
            actions=list(getattr(case, "decisions", []) or []),
            pending_actions=(
                [{"type": "user_input", "fields": missing}]
                if missing else []
            ),
            constraints=list(context.get("constraints") or []),
            confidence=(1.0 if known_fields and not missing else None),
            status=status,
            provenance=[
                {
                    "source": "case_record",
                    "case_id": case.case_id,
                    "updated_at": now.isoformat(),
                }
            ],
            created_at=previous.created_at if previous else now,
            updated_at=now,
        )
        return await self.upsert(state)

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(payload, dict):
            self._records = payload

    async def _persist(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._records, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)

    @staticmethod
    def _parse(payload: dict[str, Any]) -> SituationState | None:
        try:
            return SituationState.model_validate(payload)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _status_for_case(status: Any) -> str:
        value = getattr(status, "value", str(status))
        return {
            "DRAFT": "OPEN",
            "NEEDS_INFORMATION": "WAITING_FOR_INFORMATION",
            "AWAITING_CONFIRMATION": "WAITING_FOR_CONFIRMATION",
            "AUTHORIZED": "AUTHORIZED",
            "RUNNING": "IN_PROGRESS",
            "SUCCEEDED": "RESOLVED",
            "FAILED": "FAILED",
            "UNAVAILABLE": "BLOCKED",
            "CANCELLED": "CANCELLED",
        }.get(value, "OPEN")


__all__ = [
    "SituationClaim",
    "SituationClaimStatus",
    "SituationState",
    "SituationStateService",
]


class SituationClaim(BaseModel):
    """Typed public claim contract for callers that need validation."""

    claim_id: str = Field(default_factory=lambda: f"claim_{uuid4().hex[:12]}")
    predicate: str
    value: Any
    status: SituationClaimStatus
    source: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence_refs: list[str] = Field(default_factory=list)
