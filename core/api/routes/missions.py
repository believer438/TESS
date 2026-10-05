"""Routes /missions — CRUD missions via orchestrateur."""

from fastapi import APIRouter, HTTPException, Query, Request

from core.api.dependencies import TraceDep, UserDep
from core.api.schemas import (
    MissionCreateRequest,
    MissionSchema,
    MissionStatus,
)

router = APIRouter()


@router.get("", response_model=list[MissionSchema])
async def list_missions(
    request: Request,
    user: UserDep,
    status: MissionStatus | None = Query(default=None),
) -> list[MissionSchema]:
    return await request.app.state.tess.orchestrator.list_missions(
        status, user_id=user.user_id
    )


@router.post("", response_model=MissionSchema, status_code=201)
async def create_mission(
    body: MissionCreateRequest,
    trace: TraceDep,
    request: Request,
    user: UserDep,
) -> MissionSchema:
    return await request.app.state.tess.orchestrator.create_mission(
        title=body.title,
        description=body.description,
        priority=body.priority,
        assigned_agents=body.assigned_agents,
        trace=trace,
        user_id=user.user_id,
    )


@router.get("/{mission_id}", response_model=MissionSchema)
async def get_mission(
    mission_id: str,
    request: Request,
    user: UserDep,
) -> MissionSchema:
    mission = await request.app.state.tess.orchestrator.get_mission(
        mission_id, user_id=user.user_id
    )
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    return mission


@router.patch("/{mission_id}", response_model=MissionSchema)
async def update_mission_status(
    mission_id: str,
    status: MissionStatus,
    request: Request,
    user: UserDep,
) -> MissionSchema:
    try:
        mission = await request.app.state.tess.orchestrator.update_mission_status(
            mission_id, status, user_id=user.user_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    return mission


@router.delete("/{mission_id}", status_code=204)
async def delete_mission(
    mission_id: str,
    request: Request,
    user: UserDep,
) -> None:
    deleted = await request.app.state.tess.orchestrator.delete_mission(
        mission_id, user_id=user.user_id
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Mission introuvable")
