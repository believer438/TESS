"""Routes /marketplace — tools, skills et connecteurs."""

from fastapi import APIRouter, HTTPException, Query, Request

from core.api.dependencies import UserDep
from core.api.schemas import MarketplaceItemSchema
from core.api.services.mappers import skill_to_marketplace_item, tool_definition_to_schema

router = APIRouter()


def _load_marketplace_items(request: Request) -> list[MarketplaceItemSchema]:
    tess = request.app.state.tess
    items: list[MarketplaceItemSchema] = []

    for tool in tess.tool_registry.list():
        schema = tool_definition_to_schema(tool)
        items.append(
            MarketplaceItemSchema(
                id=schema.tool_id,
                type="tool",
                name=schema.name,
                description=schema.description,
                status="AVAILABLE",
                domain=schema.agent_ids[0].split("-")[0] if schema.agent_ids else None,
            )
        )

    if tess.skill_registry is not None:
        for skill in tess.skill_registry.list_skills():
            items.append(skill_to_marketplace_item(skill))

    if tess.connect is not None:
        for service in tess.connect.list_available_services():
            items.append(
                MarketplaceItemSchema(
                    id=service["service_id"],
                    type="connector",
                    name=service.get("label", service["service_id"]),
                    description=f"Connecteur TESS — auth={service.get('auth', 'unknown')}",
                    status="MOCK",
                    domain=service.get("connector_id"),
                )
            )

    return items


@router.get("", response_model=list[MarketplaceItemSchema])
async def list_marketplace(
    request: Request,
    _user: UserDep,
    type: str | None = Query(default=None, description="tool | skill | connector"),
) -> list[MarketplaceItemSchema]:
    items = _load_marketplace_items(request)
    if type:
        items = [i for i in items if i.type == type]
    return items


@router.get("/skills")
async def mobile_list_skills(
    request: Request,
    _user: UserDep,
) -> dict:
    """Skills marketplace — format `{ skills }` pour l'app mobile."""
    items = [i for i in _load_marketplace_items(request) if i.type in ("skill", "tool")]
    skills = [
        {
            "id": item.id,
            "name": item.name,
            "domain": item.domain or "general",
            "description": item.description,
            "status": (
                "installed"
                if item.status in ("INSTALLED", "CONNECTED")
                else "available"
                if item.status in ("AVAILABLE", "MOCK")
                else "planned"
            ),
        }
        for item in items
    ]
    return {"skills": skills}


@router.post("/skills/{skill_id}/install")
async def mobile_install_skill(skill_id: str, request: Request, _user: UserDep) -> dict:
    """Installation skill Phase 0 — stub sans persistance."""
    items = _load_marketplace_items(request)
    if not any(i.id == skill_id for i in items):
        raise HTTPException(status_code=404, detail="Skill introuvable")
    return {"ok": True, "skill_id": skill_id, "status": "installed"}


@router.get("/{item_id}", response_model=MarketplaceItemSchema)
async def get_marketplace_item(
    item_id: str,
    request: Request,
    _user: UserDep,
) -> MarketplaceItemSchema:
    items = _load_marketplace_items(request)
    item = next((i for i in items if i.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Élément marketplace introuvable")
    return item
