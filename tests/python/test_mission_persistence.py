"""Aller-retour des missions et reprise des états interrompus."""

from contextlib import asynccontextmanager

import pytest

from core.database.models.core import Mission as MissionORM, Task as TaskORM
from core.mission.models import CreateMissionInput, MissionTask
from core.mission.persistence import (
    attach_mission_persistence, persist_mission, restore_active_missions,
)
from core.mission.system import MissionSystem
from core.types.common import ExecutionStatus, MissionStatus


class Result:
    def __init__(self, rows):
        self.rows = rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return self

    def all(self):
        return self.rows


class MemorySession:
    def __init__(self):
        self.rows = {MissionORM: {}, TaskORM: {}}

    def add(self, row):
        self.rows[type(row)][row.id] = row

    async def get(self, model, key):
        return self.rows[model].get(key)

    async def execute(self, statement):
        model = statement.column_descriptions[0]["entity"]
        return Result(list(self.rows[model].values()))


class MemoryDatabase:
    def __init__(self):
        self.current = MemorySession()

    @asynccontextmanager
    async def session(self):
        yield self.current


@pytest.mark.asyncio
async def test_roundtrip_restores_task_dependencies_and_uncertain_work() -> None:
    db, system = MemoryDatabase(), MissionSystem()
    mission = await system.create(CreateMissionInput(
        title="Lecture", description="Lire un dossier", user_id="user-1", intent_id="i",
        context={"mode": "assistant", "callback": lambda: None},
    ))
    await system.add_tasks(mission.mission_id, [
        MissionTask(task_id="a", capability="read"),
        MissionTask(task_id="b", capability="summarize", dependencies=["a"]),
    ])
    await system.update_task(mission.mission_id, "a", status=ExecutionStatus.SUCCESS, result={"text": "ok"})
    await system.update_task(mission.mission_id, "b", status=ExecutionStatus.RUNNING)
    await system.update_status(mission.mission_id, MissionStatus.RUNNING)
    await persist_mission(db, mission)

    restored = MissionSystem()
    assert await restore_active_missions(db, restored) == 1
    assert await restore_active_missions(db, restored) == 0
    copy = restored.get(mission.mission_id)
    assert copy.user_id == "user-1" and copy.context == {"mode": "assistant"}
    assert copy.status == MissionStatus.WAITING_EXTERNAL_SERVICE
    assert copy.tasks[0].result == {"text": "ok"}
    assert copy.tasks[1].status == ExecutionStatus.WAITING_EXTERNAL
    assert copy.tasks[1].dependencies == ["a"]


@pytest.mark.asyncio
async def test_running_task_waits_for_checkpoint(monkeypatch) -> None:
    import asyncio
    import core.mission.persistence as persistence

    entered, release = asyncio.Event(), asyncio.Event()
    written = []

    async def persist(_db, mission):
        if mission.tasks and mission.tasks[0].status == ExecutionStatus.RUNNING:
            entered.set()
            await release.wait()
        written.append(mission.status)

    monkeypatch.setattr(persistence, "persist_mission", persist)
    system = MissionSystem()
    attach_mission_persistence(system, object())
    mission = await system.create(CreateMissionInput(
        title="Lecture", description="Lecture", user_id="u", intent_id="i",
    ))
    await system.add_task(mission.mission_id, MissionTask(task_id="a"))
    updating = asyncio.create_task(system.update_task(mission.mission_id, "a", status=ExecutionStatus.RUNNING))
    await asyncio.wait_for(entered.wait(), 1)
    assert not updating.done()
    release.set()
    await updating
    assert len(written) >= 2


@pytest.mark.asyncio
async def test_failed_delete_checkpoint_preserves_in_memory_mission() -> None:
    system = MissionSystem()
    mission = await system.create(CreateMissionInput(
        title="Lecture", description="Lecture", user_id="u", intent_id="i",
    ))

    async def fail(_mission):
        raise RuntimeError("database unavailable")

    system.set_checkpoint(fail)
    with pytest.raises(RuntimeError, match="database unavailable"):
        await system.delete(mission.mission_id)
    assert system.get(mission.mission_id) is mission
