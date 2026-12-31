"""Planification et suivi de contacts sans prétendre à une livraison externe."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Awaitable, Callable, Protocol
import logging
from uuid import uuid4

from pydantic import BaseModel, Field

from core.cases.service import CaseService
from core.ecosystem.service import EcosystemRegistry
from core.events.bus import AsyncEventBus, EventType, create_event_envelope

logger = logging.getLogger(__name__)


class CoordinationStatus(StrEnum):
    PLANNED = "PLANNED"
    WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    DISPATCHING = "DISPATCHING"
    DISPATCHED = "DISPATCHED"
    WAITING_RESPONSE = "WAITING_RESPONSE"
    PARTIAL = "PARTIAL"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
    RESOLVED = "RESOLVED"
    UNAVAILABLE = "UNAVAILABLE"
    CANCELLED = "CANCELLED"


class CoordinationParticipant(BaseModel):
    actor_id: str
    display_name: str
    capability: str
    channels: list[str] = Field(default_factory=list)
    channel_addresses: dict[str, str] = Field(default_factory=dict)
    status: str = "PLANNED"
    contact_reference: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CoordinationResponse(BaseModel):
    response_id: str = Field(default_factory=lambda: f"cres_{uuid4().hex[:14]}")
    actor_id: str
    outcome: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=10000)
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CoordinationRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: f"coord_{uuid4().hex[:14]}")
    user_id: str
    case_id: str | None = None
    capability: str = Field(min_length=1, max_length=256)
    territory: str | None = None
    message: str = Field(min_length=1, max_length=10000)
    participants: list[CoordinationParticipant] = Field(default_factory=list)
    responses: list[CoordinationResponse] = Field(default_factory=list)
    status: CoordinationStatus = CoordinationStatus.PLANNED
    unavailable_reason: str | None = None
    confirmation_token_hash: str | None = None
    confirmation_action_hash: str | None = None
    confirmation_expires_at: datetime | None = None
    confirmation_consumed_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    audit: list[dict[str, Any]] = Field(default_factory=list)
    follow_up_ids: list[str] = Field(default_factory=list)

    def public_payload(self) -> dict[str, Any]:
        return self.model_dump(
            mode="json",
            exclude={
                "confirmation_token_hash",
                "confirmation_action_hash",
                "confirmation_expires_at",
                "confirmation_consumed_at",
            },
        )


class CoordinationStore(Protocol):
    async def create_if_absent(self, request: CoordinationRequest) -> CoordinationRequest: ...
    async def save(self, request: CoordinationRequest) -> None: ...
    async def claim_dispatch(self, request: CoordinationRequest) -> bool: ...
    async def get(self, request_id: str, user_id: str) -> CoordinationRequest | None: ...
    async def list_for_user(self, user_id: str) -> list[CoordinationRequest]: ...
    async def get_any(self, request_id: str) -> CoordinationRequest | None: ...


class CoordinationService:
    def __init__(self, registry: EcosystemRegistry, *, store: CoordinationStore | None = None, case_service: CaseService | None = None, transport: Any | None = None, event_bus: AsyncEventBus | None = None, response_handler: Callable[[CoordinationRequest, CoordinationResponse], Awaitable[None]] | None = None, followup_creator: Callable[[CoordinationRequest, datetime], Awaitable[Any]] | None = None) -> None:
        self.registry = registry
        self.store = store
        self.case_service = case_service
        self.transport = transport
        self.event_bus = event_bus
        self.response_handler = response_handler
        self.followup_creator = followup_creator
        self._items: dict[str, CoordinationRequest] = {}
        self._plan_locks: dict[str, asyncio.Lock] = {}
        self._dispatch_locks: dict[str, asyncio.Lock] = {}

    def bind_response_handler(
        self,
        handler: Callable[[CoordinationRequest, CoordinationResponse], Awaitable[None]],
    ) -> None:
        """Wake the orchestrator after durable external response ingestion."""
        self.response_handler = handler

    def bind_followup_creator(
        self,
        creator: Callable[[CoordinationRequest, datetime], Awaitable[Any]],
    ) -> None:
        """Bind durable follow-up creation after a real delivery."""
        self.followup_creator = creator

    async def create_plan(
        self,
        *,
        user_id: str,
        capability: str,
        territory: str | None,
        message: str,
        case_id: str | None = None,
    ) -> CoordinationRequest:
        if case_id is None:
            return await self._create_plan(
                user_id=user_id,
                capability=capability,
                territory=territory,
                message=message,
                case_id=None,
            )
        lock_key = f"{user_id}:{case_id}:{capability.casefold()}:{territory or ''}"
        lock = self._plan_locks.setdefault(lock_key, asyncio.Lock())
        async with lock:
            return await self._create_plan(
                user_id=user_id,
                capability=capability,
                territory=territory,
                message=message,
                case_id=case_id,
            )

    async def _create_plan(
        self,
        *,
        user_id: str,
        capability: str,
        territory: str | None,
        message: str,
        case_id: str | None,
    ) -> CoordinationRequest:
        existing_plans = await self.list_for_user(user_id)
        for existing in existing_plans:
            if (
                case_id is not None
                and existing.case_id is not None
                and existing.case_id == case_id
                and existing.capability.casefold() == capability.casefold()
                and existing.territory == territory
            ):
                return existing

        actors = await self.registry.find_capable_actors(
            tenant_id=user_id, capability=capability, territory=territory
        )
        participants = [
            CoordinationParticipant(
                actor_id=actor.actor_id,
                display_name=actor.display_name,
                capability=capability,
                channels=[channel.channel for channel in actor.channels if channel.currently_verified],
                channel_addresses={channel.channel: channel.address for channel in actor.channels if channel.currently_verified},
            )
            for actor in actors
        ]
        request_id = None
        if case_id is not None:
            operation_key = json.dumps(
                [user_id, case_id, capability.casefold(), territory],
                separators=(",", ":"),
                ensure_ascii=False,
            )
            request_id = "coord_" + hashlib.sha256(operation_key.encode("utf-8")).hexdigest()[:40]
        request = CoordinationRequest(
            **({"request_id": request_id} if request_id else {}),
            user_id=user_id,
            case_id=case_id,
            capability=capability,
            territory=territory,
            message=message,
            participants=participants,
            status=CoordinationStatus.PLANNED if participants else CoordinationStatus.UNAVAILABLE,
            unavailable_reason=None if participants else "Aucun acteur vérifié avec canal disponible dans le registre",
            audit=[{"event": "PLAN_CREATED", "participants": len(participants)}],
        )
        if self.store is not None:
            create_if_absent = getattr(self.store, "create_if_absent", None)
            if callable(create_if_absent):
                return await create_if_absent(request)
        await self._save(request)
        return request

    @staticmethod
    def _dispatch_action_hash(request: CoordinationRequest) -> str:
        action = {
            "user_id": request.user_id,
            "request_id": request.request_id,
            "case_id": request.case_id,
            "capability": request.capability,
            "territory": request.territory,
            "message": request.message,
            "participants": [
                {
                    "actor_id": item.actor_id,
                    "channels": sorted(item.channels),
                    "channel_addresses": item.channel_addresses,
                }
                for item in request.participants
            ],
        }
        canonical = json.dumps(action, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def request_dispatch_confirmation(
        self,
        request_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        """Issue a short-lived token bound to the exact recipients and message."""
        request = await self.get(request_id, user_id)
        if request is None:
            return None
        if not request.participants:
            raise ValueError("Aucun destinataire vérifié pour ce plan")
        if request.status in {
            CoordinationStatus.DISPATCHING,
            CoordinationStatus.DISPATCHED,
            CoordinationStatus.WAITING_RESPONSE,
            CoordinationStatus.PARTIAL,
            CoordinationStatus.OUTCOME_UNKNOWN,
            CoordinationStatus.RESOLVED,
            CoordinationStatus.CANCELLED,
        } or any(
            item.get("event") in {"DISPATCH_STARTED", "DISPATCH_RESULT", "DISPATCH_FAILED"}
            for item in request.audit
        ):
            raise ValueError("Ce plan a déjà fait l'objet d'une tentative de dispatch")

        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + timedelta(minutes=10)
        request.status = CoordinationStatus.WAITING_CONFIRMATION
        request.confirmation_token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        request.confirmation_action_hash = self._dispatch_action_hash(request)
        request.confirmation_expires_at = expires_at
        request.confirmation_consumed_at = None
        request.updated_at = datetime.now(UTC)
        request.audit.append({
            "event": "DISPATCH_CONFIRMATION_ISSUED",
            "expires_at": expires_at.isoformat(),
        })
        await self._save(request)
        await self._publish_coordination_event(
            request, EventType.COORDINATION_CONFIRMATION_REQUIRED
        )
        return {
            "request_id": request.request_id,
            "confirmation_token": token,
            "expires_at": expires_at,
            "operation": {
                "capability": request.capability,
                "territory": request.territory,
                "message": request.message,
                "participants": [
                    {
                        "actor_id": item.actor_id,
                        "display_name": item.display_name,
                        "channels": item.channels,
                        "channel_addresses": item.channel_addresses,
                    }
                    for item in request.participants
                ],
            },
        }

    async def dispatch(
        self,
        request_id: str,
        user_id: str,
        *,
        confirmation_token: str,
    ) -> CoordinationRequest | None:
        lock = self._dispatch_locks.setdefault(request_id, asyncio.Lock())
        async with lock:
            request = await self.get(request_id, user_id)
            if request is None:
                return None
            if request.status in {
                CoordinationStatus.DISPATCHING,
                CoordinationStatus.DISPATCHED,
                CoordinationStatus.WAITING_RESPONSE,
                CoordinationStatus.PARTIAL,
                CoordinationStatus.OUTCOME_UNKNOWN,
                CoordinationStatus.RESOLVED,
                CoordinationStatus.CANCELLED,
            }:
                return request
            if request.status == CoordinationStatus.UNAVAILABLE and any(
                item.get("event") == "DISPATCH_FAILED" for item in request.audit
            ):
                # Legacy records used UNAVAILABLE for transport exceptions.
                # They may have reached the recipient, so require operator
                # reconciliation instead of silently replaying them.
                request.status = CoordinationStatus.OUTCOME_UNKNOWN
                request.unavailable_reason = "Résultat d'une tentative antérieure à réconcilier"
                request.audit.append({"event": "LEGACY_DISPATCH_MARKED_UNKNOWN"})
                request.updated_at = datetime.now(UTC)
                await self._save(request)
                return request
            if not request.participants:
                request.status = CoordinationStatus.UNAVAILABLE
                request.unavailable_reason = request.unavailable_reason or "Aucun participant vérifié"
            elif not self._valid_dispatch_confirmation(request, confirmation_token):
                raise PermissionError("Confirmation de dispatch absente, expirée ou liée à une autre action")
            elif self.transport is None:
                request.status = CoordinationStatus.UNAVAILABLE
                request.unavailable_reason = "Aucun connecteur de communication réel autorisé n'est configuré"
                request.confirmation_token_hash = None
                request.confirmation_action_hash = None
                request.confirmation_expires_at = None
                request.confirmation_consumed_at = datetime.now(UTC)
                request.audit.append({
                    "event": "DISPATCH_CONFIRMATION_INVALIDATED",
                    "reason": "TRANSPORT_UNAVAILABLE",
                })
                request.audit.append({"event": "DISPATCH_BLOCKED", "reason": request.unavailable_reason})
            else:
                request.status = CoordinationStatus.DISPATCHING
                request.updated_at = datetime.now(UTC)
                request.confirmation_consumed_at = request.updated_at
                request.audit.append({"event": "DISPATCH_STARTED"})
                if self.store is not None:
                    claim = getattr(self.store, "claim_dispatch", None)
                    if not callable(claim) or not await claim(request):
                        # A different process already claimed or completed the
                        # action. Never send again based on a stale snapshot.
                        return await self.get(request_id, user_id)
                else:
                    await self._save(request)

                delivered = 0
                uncertain = 0
                errors: list[str] = []
                for participant in request.participants:
                    try:
                        result = await self.transport.send(
                            participant,
                            message=request.message,
                            request_id=request.request_id,
                        )
                        delivery_id = str(result.get("delivery_id") or "").strip()
                        if not delivery_id:
                            raise ValueError("Le transport n'a pas fourni de référence de livraison")
                        participant.status = "CONTACTED"
                        participant.contact_reference = delivery_id
                        participant.metadata["provider"] = result.get("provider")
                        delivered += 1
                    except Exception as exc:  # noqa: BLE001 - frontière transport
                        # A timeout or malformed receipt cannot prove that the
                        # remote service did not accept the message.
                        participant.status = "OUTCOME_UNKNOWN"
                        uncertain += 1
                        errors.append(
                            f"{participant.actor_id}: résultat externe incertain "
                            f"({type(exc).__name__})"
                        )

                if uncertain and not delivered:
                    request.status = CoordinationStatus.OUTCOME_UNKNOWN
                elif uncertain:
                    request.status = CoordinationStatus.PARTIAL
                else:
                    request.status = CoordinationStatus.WAITING_RESPONSE
                request.unavailable_reason = "; ".join(errors) if errors else None
                request.audit.append({
                    "event": "DISPATCH_RESULT",
                    "delivered": delivered,
                    "outcome_unknown": uncertain,
                })
                if (
                    delivered
                    and self.followup_creator is not None
                    and request.case_id
                    and not request.follow_up_ids
                ):
                    follow_up = await self.followup_creator(
                        request, datetime.now(UTC) + timedelta(hours=24)
                    )
                    follow_up_id = getattr(follow_up, "follow_up_id", None)
                    if follow_up_id:
                        request.follow_up_ids.append(str(follow_up_id))
                        request.audit.append({"event": "FOLLOW_UP_CREATED", "follow_up_id": str(follow_up_id)})
            request.updated_at = datetime.now(UTC)
            await self._save(request)
            await self._publish_coordination_event(
                request, EventType.COORDINATION_STATUS_CHANGED
            )
            return request

    def _valid_dispatch_confirmation(self, request: CoordinationRequest, token: str) -> bool:
        if not token or request.status not in {
            CoordinationStatus.WAITING_CONFIRMATION,
            CoordinationStatus.UNAVAILABLE,
        }:
            return False
        if not request.confirmation_token_hash or not request.confirmation_action_hash:
            return False
        expires_at = request.confirmation_expires_at
        if expires_at is None:
            return False
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC) or request.confirmation_consumed_at is not None:
            return False
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        return hmac.compare_digest(token_hash, request.confirmation_token_hash) and hmac.compare_digest(
            self._dispatch_action_hash(request), request.confirmation_action_hash
        )

    async def record_response(
        self,
        request_id: str,
        user_id: str,
        *,
        actor_id: str,
        outcome: str,
        message: str,
        evidence: list[dict[str, Any]] | None = None,
        external_event_id: str | None = None,
    ) -> CoordinationRequest | None:
        request = await self.get(request_id, user_id)
        if request is None:
            return None
        if external_event_id and any(item.get("external_event_id") == external_event_id for item in request.audit):
            return request
        participant = next((item for item in request.participants if item.actor_id == actor_id), None)
        if participant is None:
            raise PermissionError("L'acteur n'appartient pas au plan de coordination")
        participant.status = "RESPONDED"
        response = CoordinationResponse(actor_id=actor_id, outcome=outcome, message=message, evidence=evidence or [])
        request.responses.append(response)
        request.status = CoordinationStatus.RESOLVED if outcome.upper() in {"ACCEPTED", "RESOLVED", "COMPLETED"} else CoordinationStatus.PARTIAL
        response_audit = {"event": "RESPONSE_RECEIVED", "actor_id": actor_id, "outcome": outcome}
        if external_event_id:
            response_audit["external_event_id"] = external_event_id
        request.audit.append(response_audit)
        request.updated_at = datetime.now(UTC)
        await self._save(request)
        await self._publish_coordination_event(
            request, EventType.COORDINATION_STATUS_CHANGED
        )
        if self.case_service is not None and request.case_id:
            case = await self.case_service.get(request.case_id, user_id)
            if case is not None:
                await self.case_service.create_or_update(
                    user_id=user_id,
                    session_id=case.session_id,
                    values={
                        "responses": [item.model_dump(mode="json") for item in request.responses],
                        "communications": [{"coordination_id": request.request_id, "status": request.status.value}],
                    },
                    existing=case,
                    event={"type": "COORDINATION_RESPONSE", "actor_id": actor_id, "outcome": outcome},
                    )
        if self.response_handler is not None:
            try:
                await self.response_handler(request, response)
            except Exception:
                # The response and audit are already durable. A cognitive
                # re-evaluation failure must remain visible to operations but
                # must never erase or falsify the received response.
                logger.exception(
                    "Réévaluation orchestrateur échouée après réponse %s",
                    response.response_id,
                )
        return request

    async def _publish_coordination_event(
        self,
        request: CoordinationRequest,
        event_type: EventType,
    ) -> None:
        """Expose safe lifecycle facts after the durable plan write succeeds."""
        if self.event_bus is None:
            return
        try:
            await self.event_bus.publish(create_event_envelope(
                event_type,
                "tess-coordination-service",
                request.request_id,
                {
                    "user_id": request.user_id,
                    "case_id": request.case_id,
                    "request_id": request.request_id,
                    "capability": request.capability[:160],
                    "status": request.status.value,
                },
            ))
        except Exception:
            # Coordination state is authoritative; event delivery may be retried
            # by the configured outbox without falsifying the operation result.
            logger.exception(
                "Publication événement coordination échouée request_id=%s status=%s",
                request.request_id,
                request.status.value,
            )

    async def get(self, request_id: str, user_id: str) -> CoordinationRequest | None:
        if self.store is not None:
            return await self.store.get(request_id, user_id)
        request = self._items.get(request_id)
        return request if request and request.user_id == user_id else None

    async def attach_case(
        self,
        request_id: str,
        user_id: str,
        case_id: str,
    ) -> CoordinationRequest | None:
        """Attach a pre-planned coordination request to its durable CASE."""
        request = await self.get(request_id, user_id)
        if request is None:
            return None
        if request.case_id not in (None, case_id):
            raise ValueError("Le plan est déjà rattaché à un autre CASE")
        if request.case_id == case_id:
            return request
        if request.status in {
            CoordinationStatus.DISPATCHING,
            CoordinationStatus.DISPATCHED,
            CoordinationStatus.WAITING_RESPONSE,
            CoordinationStatus.PARTIAL,
            CoordinationStatus.OUTCOME_UNKNOWN,
            CoordinationStatus.RESOLVED,
            CoordinationStatus.CANCELLED,
        }:
            raise ValueError("Un plan déjà dispatché ne peut plus être rattaché à un CASE")
        request.case_id = case_id
        if request.confirmation_token_hash is not None:
            request.confirmation_token_hash = None
            request.confirmation_action_hash = None
            request.confirmation_expires_at = None
            request.confirmation_consumed_at = None
            if request.status == CoordinationStatus.WAITING_CONFIRMATION:
                request.status = CoordinationStatus.PLANNED
            request.audit.append({"event": "DISPATCH_CONFIRMATION_INVALIDATED", "reason": "CASE_ATTACHED"})
        request.updated_at = datetime.now(UTC)
        request.audit.append({"event": "CASE_ATTACHED", "case_id": case_id})
        await self._save(request)
        return request

    async def get_by_request_id(self, request_id: str) -> CoordinationRequest | None:
        """Lookup interne pour webhook signé; l'utilisateur vient du plan stocké."""
        if self.store is not None:
            return await self.store.get_any(request_id)
        return self._items.get(request_id)

    async def list_for_user(self, user_id: str) -> list[CoordinationRequest]:
        if self.store is not None:
            return await self.store.list_for_user(user_id)
        return [item for item in self._items.values() if item.user_id == user_id]

    async def _save(self, request: CoordinationRequest) -> None:
        if self.store is not None:
            await self.store.save(request)
        else:
            self._items[request.request_id] = request


__all__ = ["CoordinationParticipant", "CoordinationRequest", "CoordinationResponse", "CoordinationService", "CoordinationStatus"]
