"""Point d'entrée interne TESS pour la classification de contenu."""

import hmac
import os

from fastapi import APIRouter, HTTPException, Request, status

from core.api.dependencies import get_current_user
from core.moderation import ModerationRequest, ModerationResult, classifier

router = APIRouter()


@router.post("/classify", response_model=ModerationResult)
async def classify_content(body: ModerationRequest, request: Request) -> ModerationResult:
    """Retourne une recommandation; la décision finale reste au service métier."""
    service_key = os.getenv("TESS_MODERATION_SERVICE_KEY", "")
    if service_key:
        if not hmac.compare_digest(request.headers.get("X-Tess-Service-Key", ""), service_key):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Service key invalide")
    else:
        await get_current_user(request)
    return classifier.classify(body)
