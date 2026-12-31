"""Service de notifications in-app, dérivé d'événements vérifiables."""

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

from core.events.bus import AsyncEventBus, EventEnvelope, EventType, create_event_envelope


class NotificationStatus(StrEnum):
    UNREAD = "UNREAD"
    READ = "READ"
    ARCHIVED = "ARCHIVED"


class Notification(BaseModel):
    notification_id: str = Field(default_factory=lambda: f"not_{uuid4().hex[:12]}")
    user_id: str
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=2000)
    kind: str = Field(default="system", min_length=1, max_length=64)
    source_event_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: NotificationStatus = NotificationStatus.UNREAD
    read_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class NotificationService:
    """Crée des notifications uniquement quand l'événement porte un user_id."""

    _NOTIFIABLE: dict[str, tuple[str, str, str]] = {
        EventType.REMINDER_DUE: ("Rappel arrivé", "Ton rappel est arrivé à échéance.", "reminder"),
        EventType.FOLLOW_UP_TRIGGERED: ("Suivi déclenché", "Le traitement suivi vient de produire un événement.", "follow_up"),
        EventType.MISSION_FAILED: ("Mission échouée", "Une mission TESS a échoué.", "mission"),
        EventType.TASK_FAILED: ("Tâche échouée", "Une tâche TESS a échoué.", "task"),
        EventType.CASE_CREATED: ("Dossier enregistré", "Votre dossier de signalement a été enregistré.", "case"),
        EventType.CASE_STATUS_CHANGED: ("Dossier mis à jour", "Le statut de votre dossier a changé.", "case"),
        EventType.COMMUNICATION_STATUS_CHANGED: (
            "Communication mise à jour",
            "Le statut de la communication liée à votre dossier a changé.",
            "communication",
        ),
        EventType.COORDINATION_CONFIRMATION_REQUIRED: (
            "Confirmation requise",
            "Un plan de coordination attend votre confirmation avant tout envoi.",
            "coordination",
        ),
        EventType.COORDINATION_STATUS_CHANGED: (
            "Coordination mise à jour",
            "Le plan de coordination a changé de statut.",
            "coordination",
        ),
    }

    def __init__(self, *, event_bus: AsyncEventBus, path: str | Path = "data/runtime/notifications.json", store: Any | None = None) -> None:
        self.event_bus = event_bus
        self.store = store
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, Notification] = {}
        self._lock = asyncio.Lock()
        self._unsubscribe = event_bus.subscribe("*", self.handle_event)
        if self.store is None:
            self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    notification = Notification.model_validate(item)
                    self._items[notification.notification_id] = notification
        except (OSError, ValueError):
            return

    async def handle_event(self, event: EventEnvelope) -> None:
        template = self._NOTIFIABLE.get(event.event_type)
        if template is None:
            return
        user_id = str(event.payload.get("user_id") or "")
        if not user_id:
            return
        title, body, kind = template
        if event.event_type in {
            EventType.CASE_CREATED,
            EventType.CASE_STATUS_CHANGED,
            EventType.COMMUNICATION_STATUS_CHANGED,
            EventType.COORDINATION_CONFIRMATION_REQUIRED,
            EventType.COORDINATION_STATUS_CHANGED,
        }:
            reference = str(
                event.payload.get("case_id")
                or event.payload.get("request_id")
                or ""
            ).strip()
            if not reference:
                return
            status = str(event.payload.get("status") or "").strip()
            body = f"{body} Référence : {reference[:128]}"
            if event.event_type in {EventType.CASE_CREATED, EventType.CASE_STATUS_CHANGED} and status:
                body = f"{body}. Statut enregistré : {status[:64]}"
            elif event.event_type == EventType.COMMUNICATION_STATUS_CHANGED:
                communication_status = str(
                    event.payload.get("communication_status") or ""
                ).strip().upper()
                status_messages = {
                    "SENT": "Le fournisseur confirme l'envoi.",
                    "DELIVERED": "Le fournisseur confirme la livraison.",
                    "ACKNOWLEDGED": "Le destinataire a accusé réception.",
                    "RINGING": "L'appel est en cours de sonnerie.",
                    "ANSWERED": "L'appel a été répondu.",
                    "COMPLETED": "L'appel est terminé selon le fournisseur.",
                    "FAILED": "Le fournisseur indique que la communication a échoué.",
                    "REJECTED": "Le fournisseur a refusé la communication.",
                }
                if communication_status in status_messages:
                    body = f"{body} {status_messages[communication_status]}"
            elif event.event_type == EventType.COORDINATION_STATUS_CHANGED:
                status_messages = {
                    "WAITING_RESPONSE": (
                        "Le connecteur a accepté la demande de transmission; la réception par le destinataire reste à confirmer."
                    ),
                    "PARTIAL": (
                        "La transmission est partielle; certains résultats externes restent incertains."
                    ),
                    "OUTCOME_UNKNOWN": (
                        "Le résultat externe est incertain; vérifiez-le avant toute nouvelle tentative."
                    ),
                    "UNAVAILABLE": "Aucun envoi externe n’a été confirmé.",
                    "RESOLVED": "Une réponse a été enregistrée comme résolue.",
                    "CANCELLED": "Le plan a été annulé.",
                }
                if status in status_messages:
                    body = f"{body} {status_messages[status]}"
                elif status:
                    body = f"{body} Statut : {status[:64]}"
        else:
            details = event.payload.get("message") or event.payload.get("description")
            if details:
                body = f"{body} {str(details)[:1500]}"
        notification = Notification(
            user_id=user_id,
            title=title,
            body=body,
            kind=kind,
            source_event_id=event.event_id,
            metadata={"correlation_id": event.correlation_id, "event_type": event.event_type},
        )
        created = True
        async with self._lock:
            if self.store is not None:
                create_if_absent = getattr(self.store, "create_if_absent", None)
                if callable(create_if_absent):
                    notification, created = await create_if_absent(notification)
                else:
                    await self.store.save(notification)
            else:
                existing = next(
                    (
                        item
                        for item in self._items.values()
                        if item.user_id == user_id and item.source_event_id == event.event_id
                    ),
                    None,
                )
                if existing is not None:
                    notification = existing
                    created = False
                else:
                    self._items[notification.notification_id] = notification
                    await self._persist()
        if not created:
            return
        await self.event_bus.publish(
            create_event_envelope(
                EventType.NOTIFICATION_CREATED,
                "tess-notification-service",
                user_id,
                notification.model_dump(mode="json"),
                causation_id=event.event_id,
            )
        )

    async def list_for_user(self, user_id: str, *, include_archived: bool = False) -> list[Notification]:
        async with self._lock:
            if self.store is not None:
                values = await self.store.list_for_user(user_id)
                if include_archived:
                    values.extend(await self.store.list_for_user(user_id, include_archived=True))
                return sorted({item.notification_id: item for item in values}.values(), key=lambda item: item.created_at, reverse=True)
            values = [item for item in self._items.values() if item.user_id == user_id and (include_archived or item.status != NotificationStatus.ARCHIVED)]
            return sorted(values, key=lambda item: item.created_at, reverse=True)

    async def mark_read(self, notification_id: str, user_id: str) -> Notification | None:
        async with self._lock:
            item = await self.store.get_for_user(notification_id, user_id) if self.store is not None else self._items.get(notification_id)
            if item is None or item.user_id != user_id:
                return None
            item.status = NotificationStatus.READ
            item.read_at = item.read_at or datetime.now(UTC)
            if self.store is None:
                self._items[item.notification_id] = item
                await self._persist()
            else:
                await self.store.save(item)
            return item

    async def mark_all_read(self, user_id: str) -> int:
        changed = 0
        async with self._lock:
            if self.store is not None:
                return await self.store.mark_all_read(user_id)
            now = datetime.now(UTC)
            for item in self._items.values():
                if item.user_id == user_id and item.status == NotificationStatus.UNREAD:
                    item.status = NotificationStatus.READ
                    item.read_at = now
                    changed += 1
            if changed:
                await self._persist()
        return changed

    async def delete(self, notification_id: str, user_id: str) -> bool:
        async with self._lock:
            item = await self.store.get_for_user(notification_id, user_id) if self.store is not None else self._items.get(notification_id)
            if item is None or item.user_id != user_id:
                return False
            item.status = NotificationStatus.ARCHIVED
            if self.store is None:
                self._items[item.notification_id] = item
                await self._persist()
            else:
                await self.store.save(item)
            return True

    async def _persist(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps([item.model_dump(mode="json") for item in self._items.values()], ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)

    def close(self) -> None:
        self._unsubscribe()


__all__ = ["Notification", "NotificationService", "NotificationStatus"]
