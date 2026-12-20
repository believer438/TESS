"""Mission System — CRUD, suivi temps réel via Event Bus."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.mission.models import CreateMissionInput, Mission, MissionTask, MissionType
from core.mission.task_graph import TaskGraph
from core.types.common import ExecutionStatus, MissionPriority, MissionStatus, RiskLevel


def risk_to_priority(risk: RiskLevel) -> MissionPriority:
    """Mappe le niveau de risque vers une priorité mission P0–P4."""
    mapping = {
        RiskLevel.CRITICAL: MissionPriority.P0,
        RiskLevel.HIGH: MissionPriority.P1,
        RiskLevel.MEDIUM: MissionPriority.P2,
        RiskLevel.LOW: MissionPriority.P3,
    }
    return mapping.get(risk, MissionPriority.P4)


def infer_mission_type(text: str) -> MissionType:
    """Infère le type de mission depuis le texte (stub Phase 0)."""
    lower = text.lower()
    if any(k in lower for k in ("incendie", "fire", "brûle", "brule")):
        return MissionType.FIRE_EMERGENCY
    if any(k in lower for k in ("hôpital", "hopital", "medical", "blessé", "blesse")):
        return MissionType.MEDICAL_ASSISTANCE
    if any(k in lower for k in ("avocat", "legal", "juridique", "employeur")):
        return MissionType.LEGAL_ASSISTANCE
    if any(k in lower for k in ("trafic", "traffic", "route", "navigation")):
        return MissionType.NAVIGATION
    if any(k in lower for k in (
        "acheter", "produit", "article", "catalogue", "prix", "offre", "sac",
        "chaussure", "téléphone", "iphone", "android", "ordinateur", "shopping",
        "marketplace", "boutique", "vendeur", "panier",
        "coupon", "promo", "catégorie", "marque", "note", "avis", "étoile", "rating", "reviews",
    )):
        return MissionType.COMMERCE
    if any(k in lower for k in ("solde", "banque", "paiement", "transfer")):
        return MissionType.BANKING
    if any(k in lower for k in ("lumière", "lumiere", "domotique", "maison")):
        return MissionType.HOME_AUTOMATION
    return MissionType.GENERAL


MissionListener = Callable[[Mission], None]


class MissionSystem:
    """
    Système de missions avec suivi temps réel.

    Chaque mutation publie un événement sur le bus et notifie les listeners locaux.
    """

    def __init__(self, event_bus: AsyncEventBus | None = None) -> None:
        self._missions: dict[str, Mission] = {}
        self._event_bus = event_bus
        self._listeners: list[MissionListener] = []
        self._lock = asyncio.Lock()
        self._checkpoint: Callable[[Mission], Awaitable[None]] | None = None

    def set_checkpoint(self, checkpoint: Callable[[Mission], Awaitable[None]]) -> None:
        """Configure durable checkpoints before starting task execution."""
        self._checkpoint = checkpoint

    async def checkpoint(self, mission_id: str) -> None:
        mission = self.get(mission_id)
        if mission is not None and self._checkpoint is not None:
            await self._checkpoint(mission)

    def on_update(self, listener: MissionListener) -> Callable[[], None]:
        """Enregistre un listener pour le suivi temps réel."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            self._listeners.remove(listener)

        return unsubscribe

    async def create(self, input_data: CreateMissionInput) -> Mission:
        async with self._lock:
            mission = Mission(
                title=input_data.title,
                description=input_data.description,
                type=input_data.type,
                priority=input_data.priority,
                user_id=input_data.user_id,
                intent_id=input_data.intent_id,
                agents=input_data.agents,
                context=input_data.context,
                trace=input_data.trace,
                status=MissionStatus.CREATED,
            )
            self._missions[mission.mission_id] = mission

        await self._emit(mission, EventType.MISSION_CREATED)
        return mission

    def get(self, mission_id: str) -> Mission | None:
        return self._missions.get(mission_id)

    async def restore(self, mission: Mission) -> bool:
        """Restore a persisted mission without publishing new creation events."""
        async with self._lock:
            if mission.mission_id in self._missions:
                return False
            TaskGraph(mission.tasks)
            self._missions[mission.mission_id] = mission
            return True

    def get_for_user(self, mission_id: str, user_id: str) -> Mission | None:
        """Retourne une mission uniquement si elle appartient à l'utilisateur."""
        mission = self._missions.get(mission_id)
        if mission is None or mission.user_id != user_id:
            return None
        return mission

    def list_missions(
        self, status: MissionStatus | None = None, *, user_id: str | None = None
    ) -> list[Mission]:
        missions = list(self._missions.values())
        if user_id is not None:
            missions = [m for m in missions if m.user_id == user_id]
        if status is None:
            return missions
        return [m for m in missions if m.status == status]

    async def update_status(
        self,
        mission_id: str,
        status: MissionStatus,
        *,
        user_id: str | None = None,
        verified_completion: bool = False,
    ) -> Mission | None:
        async with self._lock:
            mission = self._missions.get(mission_id)
            if mission is None or (user_id is not None and mission.user_id != user_id):
                return None
            if status == MissionStatus.COMPLETED and not verified_completion:
                raise ValueError(
                    "Une mission ne peut devenir COMPLETED qu'après une "
                    "preuve d'exécution vérifiée par l'orchestrateur"
                )
            mission.status = status
            mission.updated_at = datetime.now(timezone.utc).isoformat()

        event_type = (
            EventType.MISSION_COMPLETED
            if status == MissionStatus.COMPLETED
            else EventType.MISSION_FAILED
            if status == MissionStatus.FAILED
            else EventType.MISSION_UPDATED
        )
        await self._emit(mission, event_type)
        return mission

    async def add_task(self, mission_id: str, task: MissionTask) -> Mission | None:
        return await self.add_tasks(mission_id, [task])

    async def add_tasks(self, mission_id: str, tasks: list[MissionTask]) -> Mission | None:
        """Attach a complete task batch before publishing its creation events."""
        async with self._lock:
            mission = self._missions.get(mission_id)
            if mission is None:
                return None
            TaskGraph([*mission.tasks, *tasks])
            for task in tasks:
                task.mission_id = mission_id
            mission.tasks.extend(tasks)
            mission.updated_at = datetime.now(timezone.utc).isoformat()
        for task in tasks:
            await self._emit(mission, EventType.TASK_CREATED, {"task_id": task.task_id})
        return mission

    async def update_task(
        self,
        mission_id: str,
        task_id: str,
        *,
        status: ExecutionStatus | None = None,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> Mission | None:
        async with self._lock:
            mission = self._missions.get(mission_id)
            if mission is None:
                return None
            task = next((t for t in mission.tasks if t.task_id == task_id), None)
            if task is None:
                return None
            if status is not None:
                task.status = status
                if status == ExecutionStatus.RUNNING and task.started_at is None:
                    task.started_at = datetime.now(timezone.utc).isoformat()
            if result is not None:
                task.result = result
            if error is not None:
                task.error = error
            elif status == ExecutionStatus.SUCCESS:
                task.error = None
            if status in (ExecutionStatus.SUCCESS, ExecutionStatus.FAILED):
                task.completed_at = datetime.now(timezone.utc).isoformat()
            mission.updated_at = datetime.now(timezone.utc).isoformat()

        if status == ExecutionStatus.RUNNING and self._checkpoint is not None:
            await self._checkpoint(mission)

        event_type = (
            EventType.TASK_COMPLETED
            if status == ExecutionStatus.SUCCESS
            else EventType.TASK_FAILED
            if status == ExecutionStatus.FAILED
            else EventType.TASK_WAITING_EXTERNAL
            if status == ExecutionStatus.WAITING_EXTERNAL
            else EventType.TASK_WAITING_APPROVAL
            if status == ExecutionStatus.WAITING_APPROVAL
            else EventType.TASK_ASSIGNED
        )
        await self._emit(mission, event_type, {"task_id": task_id, "task_status": task.status.value})
        return mission

    def get_task_graph(self, mission_id: str) -> TaskGraph | None:
        mission = self._missions.get(mission_id)
        if mission is None:
            return None
        return TaskGraph(mission.tasks)

    async def append_event(self, mission_id: str, event: Any) -> None:
        async with self._lock:
            mission = self._missions.get(mission_id)
            if mission is None:
                return
            mission.events.append(event)
            mission.updated_at = datetime.now(timezone.utc).isoformat()
        self._notify(mission)

    async def delete(self, mission_id: str, *, user_id: str | None = None) -> bool:
        """Supprime une mission après vérification optionnelle de propriété."""
        async with self._lock:
            mission = self._missions.get(mission_id)
            if mission is None or (user_id is not None and mission.user_id != user_id):
                return False
            del self._missions[mission_id]
            mission.updated_at = datetime.now(timezone.utc).isoformat()
        if self._checkpoint is not None:
            try:
                await self._checkpoint(mission)
            except Exception:
                async with self._lock:
                    self._missions.setdefault(mission_id, mission)
                raise
        await self._emit(mission, EventType.MISSION_DELETED)
        return True

    async def _emit(
        self,
        mission: Mission,
        event_type: EventType,
        extra: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "mission_id": mission.mission_id,
            # Portée d'autorisation nécessaire aux consommateurs temps réel.
            "user_id": mission.user_id,
            "status": mission.status.value,
            "priority": mission.priority.value,
            "type": mission.type.value,
        }
        if extra:
            payload.update(extra)

        correlation_id = (
            mission.trace.correlation_id if mission.trace else mission.mission_id
        )

        envelope = create_event_envelope(
            event_type=event_type,
            producer="mission-system",
            correlation_id=correlation_id,
            payload=payload,
        )

        async with self._lock:
            mission.events.append(envelope)

        if self._event_bus:
            await self._event_bus.publish(envelope)

        self._notify(mission)

    def _notify(self, mission: Mission) -> None:
        for listener in self._listeners:
            try:
                listener(mission)
            except Exception:
                pass
