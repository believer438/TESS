"""Persistance missions — ORM core.missions via événements MissionSystem."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select

from core.database.connection import DatabaseManager
from core.database.models.core import Mission as MissionORM
from core.mission.models import Mission

if TYPE_CHECKING:
    from core.mission.system import MissionSystem

logger = logging.getLogger(__name__)


def _parse_user_id(user_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(user_id)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_DNS, user_id or "tess-anonymous")


async def persist_mission(db: DatabaseManager, mission: Mission) -> None:
    """Upsert mission dans core.missions (best-effort, schéma peut être absent en dev)."""
    try:
        async with db.session() as session:
            existing = await session.execute(
                select(MissionORM).where(
                    MissionORM.context["mission_id"].astext == mission.mission_id
                )
            )
            row = existing.scalar_one_or_none()
            payload = {
                "mission_id": mission.mission_id,
                "title": mission.title,
                "description": mission.description,
                "agents": mission.agents,
                "intent_id": mission.intent_id,
                "status": mission.status.value,
                **mission.context,
            }
            if row is None:
                session.add(
                    MissionORM(
                        user_id=_parse_user_id(mission.user_id),
                        intent=mission.type.value,
                        priority=mission.priority.value,
                        status=mission.status.value.lower(),
                        risk_level=mission.context.get("risk_level"),
                        summary=(mission.title or mission.description[:512])
                        if mission.description
                        else mission.title,
                        context=payload,
                        started_at=datetime.now(UTC)
                        if mission.status.value in ("RUNNING", "PLANNED")
                        else None,
                    )
                )
            else:
                row.status = mission.status.value.lower()
                row.priority = mission.priority.value
                row.summary = mission.title or row.summary
                row.context = {**(row.context or {}), **payload}
                if mission.status.value in ("COMPLETED", "FAILED", "CANCELLED"):
                    row.completed_at = datetime.now(UTC)
    except Exception:
        logger.debug("Persistance mission ORM ignorée (schéma absent ou DB)", exc_info=True)


def attach_mission_persistence(
    mission_system: MissionSystem,
    db: DatabaseManager,
) -> None:
    """Abonne un listener MissionSystem → core.missions."""

    def _listener(mission: Mission) -> None:
        import asyncio

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(persist_mission(db, mission))
        except RuntimeError:
            pass

    mission_system.on_update(_listener)
    logger.info("Persistance missions ORM attachée (core.missions)")
