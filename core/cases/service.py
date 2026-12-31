"""Gestionnaire durable des dossiers conversationnels TESS.

Le dossier est la source de vérité du dialogue avant la création d'une
mission. Le fallback JSON est transactionnel et isolé par utilisateur; une
implémentation PostgreSQL pourra respecter le même contrat plus tard.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field
from core.events.bus import AsyncEventBus, EventType, create_event_envelope

logger = logging.getLogger(__name__)


class CaseStatus(StrEnum):
    DRAFT = "DRAFT"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"
    CANCELLED = "CANCELLED"
    ASSIGNED = "ASSIGNED"
    ESCALATED = "ESCALATED"
    RESOLVED = "RESOLVED"
    REOPENED = "REOPENED"


class CaseRecord(BaseModel):
    case_id: str
    user_id: str
    session_id: str
    type: str = "incident"
    domain: str = "general"
    category: str | None = None
    priority: str = "P2"
    title: str | None = None
    document_type: str = "incident_report"
    description: str | None = None
    location: str | None = None
    country: str | None = None
    danger_immediate: bool | None = None
    requested_action: str | None = None
    situation_context: dict[str, Any] = Field(default_factory=dict)
    required_capabilities: list[str] = Field(default_factory=list)
    actors_found: list[dict[str, Any]] = Field(default_factory=list)
    actors_missing: list[dict[str, Any]] = Field(default_factory=list)
    communications: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    decisions: list[dict[str, Any]] = Field(default_factory=list)
    deadlines: list[dict[str, Any]] = Field(default_factory=list)
    follow_up_ids: list[str] = Field(default_factory=list)
    escalations: list[dict[str, Any]] = Field(default_factory=list)
    status: CaseStatus = CaseStatus.DRAFT
    next_question: str | None = None
    mission_id: str | None = None
    draft_text: str | None = None
    draft_document: str | None = None
    submission_status: str = "NOT_SENT"
    assigned_to: str | None = None
    assigned_service: str | None = None
    resolution_summary: str | None = None
    resolution_conditions: list[str] = Field(default_factory=list)
    resolution_verified: bool = False
    dedupe_key: str | None = None
    source_message_ids: list[str] = Field(default_factory=list)
    attempted_actions: list[dict[str, Any]] = Field(default_factory=list)
    notifications: list[dict[str, Any]] = Field(default_factory=list)
    intended_recipients: list[str] = Field(default_factory=list)
    collected: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CaseService:
    """Stockage durable des dossiers, avec contrôle de propriétaire.

    PostgreSQL is the authoritative backend when a store is supplied.  The
    JSON file remains an explicit degraded-mode fallback for local startup
    without a database, never a second source of truth in production.
    """

    def __init__(
        self,
        *,
        path: str | Path | None = None,
        store: Any | None = None,
        situation_service: Any | None = None,
        event_bus: AsyncEventBus | None = None,
    ) -> None:
        self.path = Path(path or os.getenv("TESS_CASES_PATH", "data/runtime/cases.json"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store = store
        self.situation_service = situation_service
        self.event_bus = event_bus
        self._records: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        if self.store is None:
            self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(payload, dict):
            self._records = payload

    async def get_pending(self, user_id: str, session_id: str) -> CaseRecord | None:
        async with self._lock:
            if self.store is not None:
                return await self.store.get_pending(user_id, session_id)
            candidates = [
                self._parse(value)
                for value in self._records.values()
                if value.get("user_id") == user_id
                and value.get("session_id") == session_id
                and value.get("status") in {
                    CaseStatus.DRAFT.value,
                    CaseStatus.NEEDS_INFORMATION.value,
                    CaseStatus.AWAITING_CONFIRMATION.value,
                    CaseStatus.REOPENED.value,
                }
            ]
            candidates = [item for item in candidates if item is not None]
            return max(candidates, key=lambda item: item.updated_at) if candidates else None

    async def consume_pending_action(
        self,
        *,
        case_id: str,
        user_id: str,
        session_id: str,
        operation_hash: str,
    ) -> bool:
        """Atomically claim an unexpired, exact pending operation once."""
        if not all((case_id, user_id, session_id, operation_hash)):
            return False
        async with self._lock:
            if self.store is not None:
                consume = getattr(self.store, "consume_pending_action", None)
                if not callable(consume):
                    return False
                return bool(await consume(
                    case_id=case_id,
                    user_id=user_id,
                    session_id=session_id,
                    operation_hash=operation_hash,
                ))

            raw = self._records.get(case_id)
            case = self._parse(raw) if raw else None
            if (
                case is None
                or case.user_id != user_id
                or case.session_id != session_id
                or case.status != CaseStatus.AWAITING_CONFIRMATION
            ):
                return False
            pending = case.collected.get("pending_action")
            if not isinstance(pending, dict):
                return False
            if (
                pending.get("operation_hash") != operation_hash
                or pending.get("user_id") != user_id
                or pending.get("session_id") != session_id
                or pending.get("consumed_at") is not None
            ):
                return False
            try:
                expires_at = datetime.fromisoformat(str(pending.get("expires_at")))
                if expires_at.tzinfo is None or expires_at <= datetime.now(UTC):
                    return False
            except (TypeError, ValueError, OverflowError):
                return False
            collected = {
                **case.collected,
                "pending_action": {
                    **pending,
                    "consumed_at": datetime.now(UTC).isoformat(),
                },
            }
            updated = case.model_copy(update={"collected": collected})
            self._records[case_id] = updated.model_dump(mode="json")
            await self._persist()
            return True

    async def upsert(self, case: CaseRecord) -> CaseRecord:
        async with self._lock:
            now = datetime.now(UTC)
            case.updated_at = now
            if self.store is not None:
                persisted = await self.store.save(case)
                if isinstance(persisted, CaseRecord):
                    case = persisted
            else:
                self._records[case.case_id] = case.model_dump(mode="json")
                await self._persist()
            if self.situation_service is not None:
                # Situation State is a projection of the case, never a second
                # source of truth. Keep it synchronized after the case commit.
                await self.situation_service.sync_case(case)
            return case

    async def create_or_update(
        self,
        *,
        user_id: str,
        session_id: str,
        values: dict[str, Any],
        existing: CaseRecord | None = None,
        event: dict[str, Any] | None = None,
    ) -> CaseRecord:
        now = datetime.now(UTC)
        if existing is None and values.get("dedupe_key"):
            existing = await self.find_by_dedupe(
                user_id=user_id,
                dedupe_key=str(values["dedupe_key"]),
            )
        previous_status = existing.status if existing else None
        base = existing.model_dump(mode="python") if existing else {
            "case_id": f"case_{uuid4().hex[:12]}",
            "user_id": user_id,
            "session_id": session_id,
            "created_at": now,
            "events": [],
            "collected": {},
        }
        base.update(values)
        if existing is not None:
            # L'identité d'un dossier est immuable : une réponse suivante
            # enrichit le même dossier et ne crée jamais un doublon.
            base["case_id"] = existing.case_id
        base["user_id"] = user_id
        base["session_id"] = session_id
        base["updated_at"] = now
        event_record = None
        if event:
            event_record = {
                "event_id": str(event.get("event_id") or f"evt_{uuid4().hex}"),
                "at": now.isoformat(),
                **event,
            }
            base.setdefault("events", []).append(event_record)
        case = await self.upsert(CaseRecord.model_validate(base))
        if event_record is not None:
            if event_record.get("type") == "COMMUNICATION_STATUS_UPDATED":
                event_type = EventType.COMMUNICATION_STATUS_CHANGED
            else:
                event_type = (
                    EventType.CASE_CREATED
                    if previous_status is None
                    else (
                        EventType.CASE_STATUS_CHANGED
                        if previous_status != case.status
                        else EventType.CASE_UPDATED
                    )
                )
            await self._publish_case_event(
                case, event_type, event_record, previous_status=previous_status
            )
        return case

    async def find_by_dedupe(
        self,
        *,
        user_id: str,
        dedupe_key: str,
        session_id: str | None = None,
    ) -> CaseRecord | None:
        """Find an unresolved incident with an explicit caller-provided key."""
        if not dedupe_key.strip():
            return None
        open_statuses = {
            CaseStatus.DRAFT.value,
            CaseStatus.NEEDS_INFORMATION.value,
            CaseStatus.AWAITING_CONFIRMATION.value,
            CaseStatus.ASSIGNED.value,
            CaseStatus.ESCALATED.value,
            CaseStatus.REOPENED.value,
            CaseStatus.RUNNING.value,
            CaseStatus.UNAVAILABLE.value,
            CaseStatus.FAILED.value,
        }
        async with self._lock:
            if self.store is not None:
                method = getattr(self.store, "find_by_dedupe", None)
                if callable(method):
                    return await method(user_id, dedupe_key, session_id, open_statuses)
                return None
            matches = [
                self._parse(value)
                for value in self._records.values()
                if value.get("user_id") == user_id
                and value.get("dedupe_key") == dedupe_key
                and value.get("status") in open_statuses
                and (session_id is None or value.get("session_id") == session_id)
            ]
            valid = [item for item in matches if item is not None]
            return max(valid, key=lambda item: item.updated_at) if valid else None

    async def get(self, case_id: str, user_id: str) -> CaseRecord | None:
        async with self._lock:
            if self.store is not None:
                return await self.store.get(case_id, user_id)
            value = self._records.get(case_id)
            if not value or value.get("user_id") != user_id:
                return None
            return self._parse(value)

    async def get_for_operator(self, case_id: str) -> CaseRecord | None:
        """Internal lookup for an operator or an authenticated signed callback."""
        async with self._lock:
            if self.store is not None:
                method = getattr(self.store, "get_for_operator", None)
                if callable(method):
                    return await method(case_id)
                return None
            value = self._records.get(case_id)
            return self._parse(value) if value else None

    async def record_communication_update(
        self,
        *,
        case_id: str,
        provider_reference: str,
        status: str,
        external_event_id: str,
    ) -> CaseRecord | None:
        """Apply a signed provider callback to the matching case communication."""
        allowed = {
            "SENT", "DELIVERED", "ACKNOWLEDGED", "RINGING", "ANSWERED",
            "COMPLETED", "FAILED", "REJECTED",
        }
        normalized_status = status.strip().upper()
        if normalized_status not in allowed or not external_event_id.strip():
            raise ValueError("Statut ou identifiant d'événement télécom invalide")
        case = await self.get_for_operator(case_id)
        if case is None:
            return None
        communications = [dict(item) for item in case.communications]
        target = next(
            (
                item for item in communications
                if item.get("provider_reference") == provider_reference
            ),
            None,
        )
        if target is None:
            return None
        seen_events = target.get("external_event_ids", [])
        if not isinstance(seen_events, list):
            seen_events = []
        if external_event_id in seen_events:
            return case
        operation = target.get("tool_id")
        channel_statuses = (
            {"RINGING", "ANSWERED", "COMPLETED", "FAILED", "REJECTED"}
            if operation == "make_call"
            else {"SENT", "DELIVERED", "ACKNOWLEDGED", "FAILED", "REJECTED"}
        )
        if normalized_status not in channel_statuses:
            raise ValueError("Statut incompatible avec le type de communication")
        old_status = str(target.get("status") or "")
        rank = {
            "ACCEPTED_BY_PROVIDER": 0,
            "SENT": 1,
            "RINGING": 1,
            "DELIVERED": 2,
            "ANSWERED": 2,
            "ACKNOWLEDGED": 3,
            "COMPLETED": 3,
            "FAILED": 4,
            "REJECTED": 4,
        }
        if rank.get(normalized_status, -1) >= rank.get(old_status, -1):
            target["status"] = normalized_status
        target["external_event_ids"] = [*seen_events[-19:], external_event_id]
        target["status_updated_at"] = datetime.now(UTC).isoformat()
        return await self.create_or_update(
            user_id=case.user_id,
            session_id=case.session_id,
            values={"communications": communications},
            existing=case,
            event={
                "type": "COMMUNICATION_STATUS_UPDATED",
                "status": normalized_status,
                "provider_reference": provider_reference[:256],
                "external_event_id": external_event_id[:256],
            },
        )

    async def list_for_user(self, user_id: str) -> list[CaseRecord]:
        """Retourne les dossiers de l'utilisateur, sans exposer ceux d'autrui."""
        async with self._lock:
            if self.store is not None:
                return await self.store.list_for_user(user_id)
            records = [
                item
                for value in self._records.values()
                if value.get("user_id") == user_id
                for item in [self._parse(value)]
                if item is not None
            ]
            return sorted(records, key=lambda item: item.updated_at, reverse=True)

    async def list_for_operator(self, *, statuses: set[CaseStatus] | None = None) -> list[CaseRecord]:
        """Return the operational queue; caller must enforce operator policy."""
        wanted = statuses or {
            CaseStatus.DRAFT,
            CaseStatus.NEEDS_INFORMATION,
            CaseStatus.AWAITING_CONFIRMATION,
            CaseStatus.ASSIGNED,
            CaseStatus.ESCALATED,
            CaseStatus.REOPENED,
            CaseStatus.RUNNING,
            CaseStatus.UNAVAILABLE,
            CaseStatus.FAILED,
        }
        async with self._lock:
            if self.store is not None:
                method = getattr(self.store, "list_for_operator", None)
                if callable(method):
                    return await method({status.value for status in wanted})
                return []
            records = [
                item
                for value in self._records.values()
                if value.get("status") in {status.value for status in wanted}
                for item in [self._parse(value)]
                if item is not None
            ]
            return sorted(records, key=lambda item: (item.priority, item.updated_at), reverse=False)

    async def append_event(
        self,
        *,
        case_id: str,
        user_id: str,
        event_type: str,
        details: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        """Append one auditable event without duplicating retried requests."""
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if idempotency_key and any(
            event.get("idempotency_key") == idempotency_key for event in case.events
        ):
            return case
        event = {
            "event_id": f"evt_{uuid4().hex[:12]}",
            "type": event_type,
            "actor_id": actor_id or user_id,
            "details": details or {},
        }
        if idempotency_key:
            event["idempotency_key"] = idempotency_key
        case.events.append({"at": datetime.now(UTC).isoformat(), **event})
        updated = await self.upsert(case)
        await self._publish_case_event(updated, EventType.CASE_UPDATED, event)
        return updated

    async def assign(
        self,
        *,
        case_id: str,
        user_id: str,
        assignee: str,
        service: str | None = None,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if self._has_idempotency_key(case, idempotency_key):
            return case
        case.assigned_to = assignee
        case.assigned_service = service
        case.status = CaseStatus.ASSIGNED
        return await self._save_lifecycle_event(
            case,
            "ASSIGNED",
            {"assignee": assignee, "service": service},
            idempotency_key,
            actor_id or user_id,
        )

    async def escalate(
        self,
        *,
        case_id: str,
        user_id: str,
        reason: str,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if self._has_idempotency_key(case, idempotency_key):
            return case
        case.status = CaseStatus.ESCALATED
        case.escalations.append({"reason": reason, "at": datetime.now(UTC).isoformat()})
        return await self._save_lifecycle_event(
            case, "ESCALATED", {"reason": reason}, idempotency_key, actor_id or user_id
        )

    async def acknowledge(
        self,
        *,
        case_id: str,
        user_id: str,
        channel: str,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if self._has_idempotency_key(case, idempotency_key):
            return case
        case.communications.append({
            "channel": channel,
            "status": "RECEIVED",
            "at": datetime.now(UTC).isoformat(),
        })
        return await self._save_lifecycle_event(
            case, "ACKNOWLEDGED", {"channel": channel}, idempotency_key, actor_id or user_id
        )

    async def resolve(
        self,
        *,
        case_id: str,
        user_id: str,
        summary: str,
        verified: bool = False,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if self._has_idempotency_key(case, idempotency_key):
            return case
        if case.resolution_conditions and not verified:
            raise ValueError("Les conditions de résolution doivent être vérifiées")
        case.status = CaseStatus.RESOLVED
        case.resolution_summary = summary
        case.resolution_verified = verified or not case.resolution_conditions
        return await self._save_lifecycle_event(
            case, "RESOLVED", {"summary": summary}, idempotency_key, actor_id or user_id
        )

    async def reopen(
        self,
        *,
        case_id: str,
        user_id: str,
        reason: str,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
    ) -> CaseRecord | None:
        case = await self.get(case_id, user_id)
        if case is None:
            return None
        if self._has_idempotency_key(case, idempotency_key):
            return case
        case.status = CaseStatus.REOPENED
        case.resolution_summary = None
        return await self._save_lifecycle_event(
            case, "REOPENED", {"reason": reason}, idempotency_key, actor_id or user_id
        )

    @staticmethod
    def _has_idempotency_key(case: CaseRecord, idempotency_key: str | None) -> bool:
        return bool(
            idempotency_key
            and any(event.get("idempotency_key") == idempotency_key for event in case.events)
        )

    async def _save_lifecycle_event(
        self,
        case: CaseRecord,
        event_type: str,
        details: dict[str, Any],
        idempotency_key: str | None,
        actor_id: str,
    ) -> CaseRecord:
        if self._has_idempotency_key(case, idempotency_key):
            return case
        event = {
            "event_id": f"evt_{uuid4().hex[:12]}",
            "type": event_type,
            "actor_id": actor_id,
            "details": details,
        }
        if idempotency_key:
            event["idempotency_key"] = idempotency_key
        previous_status = case.status
        case.events.append({"at": datetime.now(UTC).isoformat(), **event})
        updated = await self.upsert(case)
        await self._publish_case_event(
            updated,
            EventType.CASE_STATUS_CHANGED,
            event,
            previous_status=previous_status,
        )
        return updated

    async def _publish_case_event(
        self,
        case: CaseRecord,
        event_type: EventType,
        source_event: dict[str, Any],
        *,
        previous_status: CaseStatus | None = None,
    ) -> None:
        """Publish safe lifecycle metadata after the case write succeeds."""
        if self.event_bus is None:
            return
        payload = {
            "user_id": case.user_id,
            "session_id": case.session_id,
            "case_id": case.case_id,
            "status": case.status.value,
            "previous_status": previous_status.value if previous_status else None,
            "case_event_type": str(source_event.get("type") or "UPDATED"),
        }
        if source_event.get("type") == "COMMUNICATION_STATUS_UPDATED":
            payload["communication_status"] = source_event.get("status")
        envelope = create_event_envelope(
            event_type,
            "tess-case-service",
            str(source_event.get("request_id") or source_event.get("correlation_id") or case.case_id),
            payload,
        )
        source_event_id = source_event.get("event_id")
        if isinstance(source_event_id, str) and source_event_id:
            envelope = envelope.model_copy(update={"event_id": source_event_id})
        try:
            await self.event_bus.publish(envelope)
        except Exception:
            # The case write is authoritative. An outbox outage must not turn
            # a committed dossier into an apparent failed write.
            logger.exception(
                "Case lifecycle event publication failed case_id=%s event_type=%s",
                case.case_id,
                event_type,
            )

    async def _persist(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self._records, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(temporary, self.path)

    @staticmethod
    def _parse(value: dict[str, Any]) -> CaseRecord | None:
        try:
            return CaseRecord.model_validate(value)
        except (TypeError, ValueError):
            return None


def render_case_document(case: CaseRecord) -> str:
    """Produit un brouillon factuel sauvegardable, jamais une plainte envoyée."""
    title = case.title or "Dossier de signalement"
    description = case.description or case.draft_text or "À compléter avec les faits observés."
    return (
        f"CAHIER DES CHARGES — {title}\n\n"
        "1. Objet\n"
        f"Préparer un dossier factuel concernant : {description}\n\n"
        "2. Faits à documenter\n"
        "- Date et heure de chaque incident\n"
        "- Lieu et personnes concernées\n"
        "- Description précise des faits observés\n"
        "- Témoins et pièces disponibles\n\n"
        "3. Demande\n"
        "Faire examiner les faits par l'autorité compétente et demander une réponse écrite.\n\n"
        "4. État\n"
        "Brouillon enregistré par TESS. Non envoyé à une autorité."
    )


__all__ = ["CaseRecord", "CaseService", "CaseStatus", "render_case_document"]
