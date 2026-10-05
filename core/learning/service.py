"""Feedback et apprentissage gouverné — jamais de promotion implicite."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.memory.vector_store import VectorDocument

logger = logging.getLogger(__name__)
from core.security.input_safety import redact_secrets


class FeedbackStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class FeedbackEntry(BaseModel):
    feedback_id: str = Field(default_factory=lambda: f"fb_{uuid4().hex[:12]}")
    user_id: str
    session_id: str | None = None
    mission_id: str | None = None
    domain: str = "general"
    agent_id: str | None = None
    prompt: str = Field(min_length=1, max_length=8000)
    answer: str = Field(min_length=1, max_length=12000)
    correction: str | None = Field(default=None, max_length=12000)
    rating: int | None = Field(default=None, ge=1, le=5)
    status: FeedbackStatus = FeedbackStatus.PENDING
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    reviewed_at: datetime | None = None
    reviewed_by: str | None = None
    review_reason: str | None = None


class PromotedKnowledge(BaseModel):
    knowledge_id: str = Field(default_factory=lambda: f"know_{uuid4().hex[:12]}")
    feedback_id: str
    content: str = Field(min_length=1, max_length=12000)
    domain: str
    version: int = 1
    promoted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class LearningStore(Protocol):
    async def save_feedback(self, entry: FeedbackEntry) -> None: ...

    async def get_feedback(self, feedback_id: str) -> FeedbackEntry | None: ...

    async def list_feedback_for_user(self, user_id: str) -> list[FeedbackEntry]: ...

    async def save_knowledge(self, knowledge: PromotedKnowledge) -> None: ...

    async def list_knowledge(self, domain: str | None = None) -> list[PromotedKnowledge]: ...


class LearningService:
    """Registre append-only de feedback avec promotion explicite par revue."""

    def __init__(
        self,
        event_bus: AsyncEventBus | None = None,
        store: LearningStore | None = None,
        knowledge_index: Any | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.store = store
        self.knowledge_index = knowledge_index
        self._feedback: dict[str, FeedbackEntry] = {}
        self._knowledge: dict[str, PromotedKnowledge] = {}
        self._lock = asyncio.Lock()

    async def submit(self, entry: FeedbackEntry) -> FeedbackEntry:
        # Les secrets sont retirés avant conservation et avant événement.
        entry = entry.model_copy(
            update={
                "prompt": redact_secrets(entry.prompt),
                "answer": redact_secrets(entry.answer),
                "correction": redact_secrets(entry.correction) if entry.correction else None,
            }
        )
        async with self._lock:
            self._feedback[entry.feedback_id] = entry
        if self.store is not None:
            await self.store.save_feedback(entry)
        if self.event_bus is not None:
            await self.event_bus.publish(
                create_event_envelope(
                    EventType.LEARNING_FEEDBACK_SUBMITTED,
                    "tess-learning-service",
                    entry.mission_id or entry.feedback_id,
                    entry.model_dump(mode="json"),
                )
            )
        return entry

    async def get(self, feedback_id: str) -> FeedbackEntry | None:
        if self.store is not None:
            return await self.store.get_feedback(feedback_id)
        async with self._lock:
            return self._feedback.get(feedback_id)

    async def list_for_user(self, user_id: str) -> list[FeedbackEntry]:
        if self.store is not None:
            return await self.store.list_feedback_for_user(user_id)
        async with self._lock:
            return [f for f in self._feedback.values() if f.user_id == user_id]

    async def review(
        self,
        feedback_id: str,
        *,
        reviewer_id: str,
        approve: bool,
        reason: str | None = None,
    ) -> tuple[FeedbackEntry, PromotedKnowledge | None] | None:
        if self.store is not None:
            entry = await self.store.get_feedback(feedback_id)
            if entry is None or entry.status != FeedbackStatus.PENDING:
                return (entry, None) if entry is not None else None
            entry.status = FeedbackStatus.APPROVED if approve else FeedbackStatus.REJECTED
            entry.reviewed_at = datetime.now(UTC)
            entry.reviewed_by = reviewer_id
            entry.review_reason = reason
            promoted = self._promote(entry) if approve and entry.correction else None
            await self.store.save_feedback(entry)
            if promoted is not None:
                await self.store.save_knowledge(promoted)
                await self._index_promoted_knowledge(entry, promoted)
            await self._publish_review(entry, promoted)
            return entry, promoted
        async with self._lock:
            entry = self._feedback.get(feedback_id)
            if entry is None:
                return None
            if entry.status != FeedbackStatus.PENDING:
                return entry, None
            entry.status = FeedbackStatus.APPROVED if approve else FeedbackStatus.REJECTED
            entry.reviewed_at = datetime.now(UTC)
            entry.reviewed_by = reviewer_id
            entry.review_reason = reason

            promoted: PromotedKnowledge | None = None
            if approve and entry.correction:
                digest = hashlib.sha256(
                    f"{entry.domain}\n{entry.correction}".encode("utf-8")
                ).hexdigest()[:16]
                promoted = PromotedKnowledge(
                    knowledge_id=f"know_{digest}",
                    feedback_id=entry.feedback_id,
                    content=entry.correction,
                    domain=entry.domain,
                    metadata={"source": "human_review", "reviewer_id": reviewer_id},
                )
                self._knowledge[promoted.knowledge_id] = promoted

        if promoted is not None:
            await self._index_promoted_knowledge(entry, promoted)

        if self.event_bus is not None:
            event_type = (
                EventType.LEARNING_KNOWLEDGE_PROMOTED
                if promoted is not None
                else EventType.LEARNING_FEEDBACK_REVIEWED
            )
            await self.event_bus.publish(
                create_event_envelope(
                    event_type,
                    "tess-learning-service",
                    entry.mission_id or entry.feedback_id,
                    {
                        "feedback": entry.model_dump(mode="json"),
                        "knowledge": promoted.model_dump(mode="json") if promoted else None,
                    },
                )
            )
        return entry, promoted

    async def _index_promoted_knowledge(
        self,
        entry: FeedbackEntry,
        knowledge: PromotedKnowledge,
    ) -> None:
        """Make reviewed knowledge retrievable without bypassing review."""
        if self.knowledge_index is None:
            return
        try:
            await self.knowledge_index.upsert(
                VectorDocument(
                    id=f"knowledge:{knowledge.knowledge_id}",
                    namespace=f"tenant:{entry.user_id}",
                    content=knowledge.content,
                    metadata={
                        "source": "human_review",
                        "knowledge_id": knowledge.knowledge_id,
                        "feedback_id": entry.feedback_id,
                        "domain": knowledge.domain,
                        "reviewer_id": knowledge.metadata.get("reviewer_id"),
                    },
                )
            )
        except Exception as exc:
            # Approval remains durable, but an unindexed item must not be
            # presented as available RAG context.
            logger.warning("Indexation pgvector du savoir approuvé échouée: %s", exc)

    async def list_knowledge(self, domain: str | None = None) -> list[PromotedKnowledge]:
        if self.store is not None:
            return await self.store.list_knowledge(domain)
        async with self._lock:
            values = list(self._knowledge.values())
        if domain is not None:
            values = [k for k in values if k.domain == domain]
        return values

    def _promote(self, entry: FeedbackEntry) -> PromotedKnowledge:
        digest = hashlib.sha256(
            f"{entry.domain}\n{entry.correction}".encode("utf-8")
        ).hexdigest()[:16]
        return PromotedKnowledge(
            knowledge_id=f"know_{digest}",
            feedback_id=entry.feedback_id,
            content=entry.correction or "",
            domain=entry.domain,
            metadata={"source": "human_review", "reviewer_id": entry.reviewed_by},
        )

    async def _publish_review(
        self, entry: FeedbackEntry, promoted: PromotedKnowledge | None
    ) -> None:
        if self.event_bus is None:
            return
        event_type = (
            EventType.LEARNING_KNOWLEDGE_PROMOTED
            if promoted is not None
            else EventType.LEARNING_FEEDBACK_REVIEWED
        )
        await self.event_bus.publish(
            create_event_envelope(
                event_type,
                "tess-learning-service",
                entry.mission_id or entry.feedback_id,
                {
                    "feedback": entry.model_dump(mode="json"),
                    "knowledge": promoted.model_dump(mode="json") if promoted else None,
                },
            )
        )


__all__ = ["FeedbackEntry", "FeedbackStatus", "LearningService", "PromotedKnowledge"]
