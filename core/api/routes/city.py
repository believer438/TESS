"""API de la ville virtuelle de Goma — connaissance locale vérifiable."""

from fastapi import APIRouter, HTTPException, Query, Request

from core.api.dependencies import UserDep
from core.city.service import CityPlaceResult

router = APIRouter()


@router.get("/snapshot")
async def city_snapshot(request: Request, _user: UserDep) -> dict:
    return request.app.state.tess.city.snapshot()


@router.get("/places/search", response_model=list[CityPlaceResult])
async def search_places(
    request: Request,
    _user: UserDep,
    q: str = Query(default="", max_length=200),
    node_type: str | None = Query(default=None, max_length=32),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
) -> list[CityPlaceResult]:
    try:
        return request.app.state.tess.city.search(
            q, node_type=node_type, min_confidence=min_confidence
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Type de lieu invalide") from exc


@router.get("/places/{node_id}", response_model=CityPlaceResult)
async def get_place(node_id: str, request: Request, _user: UserDep) -> CityPlaceResult:
    place = request.app.state.tess.city.get(node_id)
    if place is None:
        raise HTTPException(status_code=404, detail="Lieu introuvable")
    return place


@router.get("/resolve", response_model=CityPlaceResult)
async def resolve_place(
    request: Request, _user: UserDep, name: str = Query(min_length=1, max_length=200)
) -> CityPlaceResult:
    place = request.app.state.tess.city.resolve(name)
    if place is None:
        raise HTTPException(status_code=404, detail="Nom local introuvable")
    return place


@router.get("/places/{node_id}/neighbors", response_model=list[CityPlaceResult])
async def neighbors(
    node_id: str,
    request: Request,
    _user: UserDep,
    relation: str | None = Query(default=None, max_length=64),
) -> list[CityPlaceResult]:
    if request.app.state.tess.city.get(node_id) is None:
        raise HTTPException(status_code=404, detail="Lieu introuvable")
    return request.app.state.tess.city.neighbors(node_id, relation)
