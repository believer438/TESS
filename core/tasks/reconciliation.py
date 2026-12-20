"""Vérification des résultats métier restés inconnus après une interruption."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from core.mission.models import MissionTask
from core.mission.system import MissionSystem
from core.tasks.execution import execute_with_timeout
from core.types.common import ExecutionStatus, MissionStatus


class VerificationStatus(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    PENDING = "pending"
    UNAVAILABLE = "unavailable"


class TaskVerification(BaseModel):
    status: VerificationStatus
    source_reference: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    message: str = ""


@dataclass(frozen=True)
class VerificationRequest:
    mission_id: str
    user_id: str
    task: MissionTask

    @property
    def operation_key(self) -> str:
        return f"{self.mission_id}:{self.task.task_id}"


TaskVerifier = Callable[[VerificationRequest], Awaitable[TaskVerification]]


class TaskReconciler:
    """Les vérificateurs consultent une source métier sans rejouer l'opération."""

    def __init__(self, missions: MissionSystem) -> None:
        self.missions = missions
        self._verifiers: dict[str, TaskVerifier] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def register(self, capability: str, verifier: TaskVerifier) -> None:
        if not capability or capability in self._verifiers:
            raise ValueError("Capacité absente ou vérificateur déjà enregistré")
        if not callable(verifier):
            raise TypeError("Le vérificateur de tâche doit être appelable")
        self._verifiers[capability] = verifier

    @property
    def registered_capabilities(self) -> tuple[str, ...]:
        """Capacités dont les résultats peuvent être réconciliés."""
        return tuple(sorted(self._verifiers))

    def mission_lock(self, mission_id: str) -> asyncio.Lock:
        return self._locks.setdefault(mission_id, asyncio.Lock())

    async def reconcile(self, mission_id: str, task_id: str, *, user_id: str) -> TaskVerification:
        async with self.mission_lock(mission_id):
            mission = self.missions.get_for_user(mission_id, user_id)
            if mission is None:
                raise LookupError("Mission introuvable")
            task = next((item for item in mission.tasks if item.task_id == task_id), None)
            if task is None:
                raise LookupError("Tâche introuvable")
            if task_id in mission.context.get("_reconciled_tasks", []) and task.status == ExecutionStatus.SUCCESS:
                return TaskVerification(
                    status=VerificationStatus.SUCCESS, source_reference=(task.result or {}).get("source_reference"),
                    output=task.result or {},
                )
            if mission.status != MissionStatus.WAITING_EXTERNAL_SERVICE:
                raise ValueError("La mission n'est pas en attente externe")
            if task.status != ExecutionStatus.WAITING_EXTERNAL:
                raise ValueError("La tâche n'est pas en attente externe")
            verifier = self._verifiers.get(task.capability)
            if verifier is None:
                return TaskVerification(status=VerificationStatus.UNAVAILABLE, message="Vérificateur non configuré")
            request = VerificationRequest(mission_id, user_id, task.model_copy(deep=True))
            try:
                result = TaskVerification.model_validate(await execute_with_timeout(
                    verifier(request), timeout_seconds=max(1, task.timeout_seconds)
                ))
            except Exception as exc:
                return TaskVerification(status=VerificationStatus.UNAVAILABLE, message=type(exc).__name__)
            if result.status not in {VerificationStatus.SUCCESS, VerificationStatus.FAILURE}:
                return result
            contradictory = (
                result.output.get("verified") is False or result.output.get("executed") is False
                or str(result.output.get("status") or "").upper() in {"FAILED", "UNAVAILABLE", "SIMULATED", "NOT_EXECUTED"}
            )
            if not (result.source_reference or "").strip() or (
                result.status == VerificationStatus.SUCCESS and (not result.output or contradictory)
            ):
                return TaskVerification(status=VerificationStatus.UNAVAILABLE, message="Preuve métier manquante")
            if result.status == VerificationStatus.FAILURE:
                await self.missions.update_task(
                    mission_id, task_id, status=ExecutionStatus.FAILED,
                    result={"source_reference": result.source_reference}, error=result.message or "Échec confirmé",
                )
                await self._advance_status(mission_id)
                return result
            reconciled = mission.context.setdefault("_reconciled_tasks", [])
            if task_id not in reconciled:
                reconciled.append(task_id)
            await self.missions.update_task(
                mission_id, task_id, status=ExecutionStatus.SUCCESS,
                result={**result.output, "verified": True, "executed": True, "source_reference": result.source_reference},
            )
            await self._advance_status(mission_id)
            return result

    async def _advance_status(self, mission_id: str) -> None:
        mission = self.missions.get(mission_id)
        statuses = {item.status for item in mission.tasks}
        next_status = (
            MissionStatus.WAITING_EXTERNAL_SERVICE if ExecutionStatus.WAITING_EXTERNAL in statuses
            else MissionStatus.FAILED if ExecutionStatus.FAILED in statuses
            else MissionStatus.WAITING_HUMAN if ExecutionStatus.WAITING_APPROVAL in statuses
            else MissionStatus.PLANNED
        )
        await self.missions.update_status(mission_id, next_status)
        await self.missions.checkpoint(mission_id)
