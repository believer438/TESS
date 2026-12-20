"""Persistance et restauration des missions et de leurs tâches PostgreSQL."""

from __future__ import annotations

import asyncio
import logging
import math
import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from sqlalchemy import delete, select

from core.database.connection import DatabaseManager
from core.database.models.core import Mission as MissionORM, Task as TaskORM
from core.mission.models import Mission, MissionTask, MissionType
from core.types.common import ExecutionStatus, MissionPriority, MissionStatus, TraceContext

if TYPE_CHECKING:
    from core.mission.system import MissionSystem

logger = logging.getLogger(__name__)
_OMIT = object()
_RUNTIME_KEY = "_tess_runtime"


def _json_value(value: Any) -> Any:
    """Keep JSON-compatible runtime data and omit live process objects."""
    if isinstance(value, Enum):
        return _json_value(value.value)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else _OMIT
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, BaseModel):
        return _json_value(value.model_dump())
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            converted = _json_value(item)
            if isinstance(key, str) and converted is not _OMIT:
                result[key] = converted
        return result
    if isinstance(value, (list, tuple, set, frozenset)):
        return [converted for item in value if (converted := _json_value(item)) is not _OMIT]
    return _OMIT


def _stable_id(kind: str, external_id: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"tess:{kind}:{external_id}")


def _parse_user_id(user_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(user_id)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_DNS, user_id or "tess-anonymous")


def _timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


async def persist_mission(db: DatabaseManager, mission: Mission) -> None:
    """Upsert a mission and its tasks in one database transaction."""
    try:
        async with db.session() as session:
            existing = await session.execute(select(MissionORM).where(
                MissionORM.context["mission_id"].astext == mission.mission_id
            ))
            row = existing.scalar_one_or_none()
            context = _json_value(mission.context)
            payload = {
                **context, "mission_id": mission.mission_id, "title": mission.title,
                "description": mission.description, "agents": mission.agents,
                "intent_id": mission.intent_id, "status": mission.status.value,
                _RUNTIME_KEY: {
                    "user_id": mission.user_id,
                    "trace": mission.trace.model_dump(mode="json") if mission.trace else None,
                },
            }
            if row is None:
                row = MissionORM(
                    id=_stable_id("mission", mission.mission_id), user_id=_parse_user_id(mission.user_id),
                    intent=mission.type.value, priority=mission.priority.value,
                    status=mission.status.value.lower(), summary=mission.title,
                    context=payload, risk_level=context.get("risk_level"),
                    started_at=datetime.now(UTC) if mission.status in {MissionStatus.RUNNING, MissionStatus.PLANNED} else None,
                )
                session.add(row)
            else:
                row.status = mission.status.value.lower()
                row.priority = mission.priority.value
                row.summary = mission.title or row.summary
                row.context = payload
            if mission.status in {MissionStatus.COMPLETED, MissionStatus.FAILED, MissionStatus.CANCELLED}:
                row.completed_at = datetime.now(UTC)
            for sequence, task in enumerate(mission.tasks):
                task_id = _stable_id("task", f"{mission.mission_id}:{task.task_id}")
                task_row = await session.get(TaskORM, task_id)
                if task_row is None:
                    task_row = TaskORM(id=task_id, mission_id=row.id)
                    session.add(task_row)
                task_row.agent_id = task.assigned_agent
                task_row.tool_name = task.capability
                task_row.status = task.status.value.lower()
                task_row.sequence = sequence
                task_row.input_payload = _json_value({
                    "task_id": task.task_id, "dependencies": task.dependencies,
                    "capability": task.capability, "priority": task.priority.value,
                    "timeout_seconds": task.timeout_seconds, "input": task.input,
                })
                output = _json_value(task.result)
                task_row.output_payload = None if output is _OMIT else output
                task_row.error = task.error
                task_row.started_at = _timestamp(task.started_at)
                task_row.completed_at = _timestamp(task.completed_at)
    except Exception:
        logger.warning("Persistance de la mission %s indisponible", mission.mission_id, exc_info=True)
        raise


async def delete_persisted_mission(db: DatabaseManager, mission_id: str) -> None:
    async with db.session() as session:
        row = (await session.execute(select(MissionORM).where(
            MissionORM.context["mission_id"].astext == mission_id
        ))).scalar_one_or_none()
        if row is not None:
            await session.execute(delete(TaskORM).where(TaskORM.mission_id == row.id))
            await session.execute(delete(MissionORM).where(MissionORM.id == row.id))


def _restore_mission(row: MissionORM, task_rows: list[TaskORM]) -> Mission:
    context = dict(row.context or {})
    runtime = context.pop(_RUNTIME_KEY, {}) or {}
    mission_id = context.pop("mission_id")
    title = context.pop("title", row.summary or "")
    description = context.pop("description", "")
    agents = context.pop("agents", [])
    intent_id = context.pop("intent_id", "")
    context.pop("status", None)
    tasks = []
    interrupted = False
    for record in task_rows:
        data = dict(record.input_payload or {})
        status = ExecutionStatus(record.status.upper())
        if status == ExecutionStatus.RUNNING:
            status = ExecutionStatus.WAITING_EXTERNAL
            interrupted = True
        tasks.append(MissionTask(
            task_id=data["task_id"], mission_id=mission_id,
            capability=data.get("capability", record.tool_name or ""), assigned_agent=record.agent_id or "",
            dependencies=data.get("dependencies", []), priority=data.get("priority", MissionPriority.P3),
            timeout_seconds=data.get("timeout_seconds", 60), status=status, input=data.get("input", {}),
            result=record.output_payload, error=record.error,
            started_at=record.started_at.isoformat() if record.started_at else None,
            completed_at=record.completed_at.isoformat() if record.completed_at else None,
        ))
    status = MissionStatus(row.status.upper())
    if interrupted or status == MissionStatus.RUNNING:
        status = MissionStatus.WAITING_EXTERNAL_SERVICE
    return Mission(
        mission_id=mission_id, type=MissionType(row.intent), title=title, description=description,
        priority=MissionPriority(row.priority), status=status, user_id=runtime.get("user_id", str(row.user_id)),
        intent_id=intent_id, agents=agents, tasks=tasks, context=context,
        trace=TraceContext.model_validate(runtime["trace"]) if runtime.get("trace") else None,
        **({"created_at": row.created_at.isoformat()} if row.created_at else {}),
        **({"updated_at": row.updated_at.isoformat()} if row.updated_at else {}),
    )


async def restore_active_missions(db: DatabaseManager, system: MissionSystem) -> int:
    """Restore unfinished missions; interrupted work is never automatically replayed."""
    count = 0
    active = [status.value.lower() for status in MissionStatus if status not in {
        MissionStatus.COMPLETED, MissionStatus.FAILED, MissionStatus.CANCELLED, MissionStatus.EXPIRED,
    }]
    try:
        async with db.session() as session:
            missions = (await session.execute(select(MissionORM).where(MissionORM.status.in_(active)))).scalars().all()
            for row in missions:
                try:
                    tasks = (await session.execute(select(TaskORM).where(
                        TaskORM.mission_id == row.id
                    ).order_by(TaskORM.sequence))).scalars().all()
                    count += int(await system.restore(_restore_mission(row, tasks)))
                except (ValueError, KeyError, TypeError):
                    logger.warning("Mission persistée %s impossible à restaurer", row.id, exc_info=True)
    except Exception:
        logger.warning("Restauration des missions indisponible", exc_info=True)
    return count


def attach_mission_persistence(mission_system: MissionSystem, db: DatabaseManager) -> None:
    """Serialize snapshots per mission so older updates cannot overtake newer ones."""
    pending: dict[str, asyncio.Task[None]] = {}

    def enqueue(mission: Mission) -> asyncio.Task[None]:
        deleted = mission_system.get(mission.mission_id) is None
        snapshot = mission.model_copy(update={
            "context": _json_value(mission.context),
            "tasks": [task.model_copy(deep=True) for task in mission.tasks], "events": [],
        })
        previous = pending.get(mission.mission_id)

        async def write() -> None:
            if previous is not None:
                try:
                    await asyncio.shield(previous)
                except Exception:
                    pass
            if deleted:
                await delete_persisted_mission(db, snapshot.mission_id)
            else:
                await persist_mission(db, snapshot)

        current = asyncio.create_task(write())
        pending[mission.mission_id] = current

        def cleanup(done: asyncio.Task[None]) -> None:
            if not done.cancelled() and (error := done.exception()) is not None:
                logger.warning("Écriture de mission %s échouée : %s", mission.mission_id, error)
            if pending.get(mission.mission_id) is done:
                pending.pop(mission.mission_id, None)

        current.add_done_callback(cleanup)
        return current

    def listener(mission: Mission) -> None:
        enqueue(mission)

    async def checkpoint(mission: Mission) -> None:
        await asyncio.shield(enqueue(mission))

    mission_system.on_update(listener)
    mission_system.set_checkpoint(checkpoint)
    logger.info("Persistance missions ORM attachée")
