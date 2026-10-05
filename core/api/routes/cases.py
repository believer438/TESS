"""Consultation des dossiers automatiquement préparés par TESS."""

from fastapi import APIRouter, HTTPException, Request

from core.api.dependencies import UserDep

router = APIRouter()


def _orchestrator(request: Request):
    service = getattr(request.app.state.tess, "orchestrator", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Gestionnaire de dossiers indisponible")
    return service


@router.get("")
async def list_cases(request: Request, user: UserDep) -> list[dict]:
    """Liste les dossiers de l'utilisateur courant, jamais ceux d'un tiers."""
    return await _orchestrator(request).list_cases(user.user_id)


@router.get("/{case_id}")
async def get_case(case_id: str, request: Request, user: UserDep) -> dict:
    case = await _orchestrator(request).get_case(case_id, user.user_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    return case
