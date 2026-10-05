"""API de mémoire utilisateur — préférences explicites et supprimables."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.memory.service import UserMemoryItem

router = APIRouter()


class MemorySetRequest(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    value: Any


@router.get("", response_model=list[UserMemoryItem])
async def list_memory(request: Request, user: UserDep) -> list[UserMemoryItem]:
    return await request.app.state.tess.memory.list_for_user(user.user_id)


@router.get("/allowed-keys", response_model=list[str])
async def list_allowed_memory_keys(request: Request, user: UserDep) -> list[str]:
    return list(request.app.state.tess.memory.allowed_keys)


@router.put("/{key}", response_model=UserMemoryItem)
async def set_memory(key: str, body: MemorySetRequest, request: Request, user: UserDep) -> UserMemoryItem:
    if body.key != key:
        raise HTTPException(status_code=400, detail="La clé du chemin et du corps doivent correspondre")
    try:
        return await request.app.state.tess.memory.set(user.user_id, key, body.value)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/{key}", status_code=204)
async def delete_memory(key: str, request: Request, user: UserDep) -> None:
    if not await request.app.state.tess.memory.delete(user.user_id, key):
        raise HTTPException(status_code=404, detail="Préférence introuvable")


__all__ = ["router"]
