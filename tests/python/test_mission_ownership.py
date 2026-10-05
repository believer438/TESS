import pytest

from core.mission.models import CreateMissionInput
from core.mission.system import MissionSystem
from core.types.common import MissionPriority, MissionStatus


@pytest.mark.asyncio
async def test_missions_are_scoped_to_their_owner() -> None:
    system = MissionSystem()
    alice = await system.create(
        CreateMissionInput(
            title="Mission Alice",
            description="Donnée privée",
            priority=MissionPriority.P3,
            user_id="alice",
            intent_id="int_alice",
        )
    )

    assert system.get_for_user(alice.mission_id, "alice") is alice
    assert system.get_for_user(alice.mission_id, "bob") is None
    assert system.list_missions(user_id="bob") == []
    assert [m.mission_id for m in system.list_missions(user_id="alice")] == [
        alice.mission_id
    ]

    assert (
        await system.update_status(
            alice.mission_id, MissionStatus.COMPLETED, user_id="bob"
        )
        is None
    )
    assert alice.status == MissionStatus.CREATED
    assert await system.delete(alice.mission_id, user_id="bob") is False
    assert system.get(alice.mission_id) is alice


@pytest.mark.asyncio
async def test_owner_can_update_and_delete_mission() -> None:
    system = MissionSystem()
    mission = await system.create(
        CreateMissionInput(
            title="Mission propriétaire",
            description="Contrôle d'accès",
            user_id="owner",
            intent_id="int_owner",
        )
    )

    with pytest.raises(ValueError, match="preuve d'exécution"):
        await system.update_status(
            mission.mission_id, MissionStatus.COMPLETED, user_id="owner"
        )
    assert mission.status == MissionStatus.CREATED
    assert await system.delete(mission.mission_id, user_id="owner") is True
    assert system.get(mission.mission_id) is None
