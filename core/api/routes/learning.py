"""API de feedback et de revue humaine pour l'apprentissage TESS."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.learning.service import FeedbackEntry, PromotedKnowledge

router = APIRouter()


class FeedbackCreateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    answer: str = Field(min_length=1, max_length=12000)
    correction: str | None = Field(default=None, max_length=12000)
    rating: int | None = Field(default=None, ge=1, le=5)
    domain: str = Field(default="general", max_length=64)
    agent_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    mission_id: str | None = Field(default=None, max_length=128)


class FeedbackReviewRequest(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=2000)


@router.post("/feedback", response_model=FeedbackEntry, status_code=201)
async def submit_feedback(
    body: FeedbackCreateRequest, request: Request, user: UserDep
) -> FeedbackEntry:
    return await request.app.state.tess.learning.submit(
        FeedbackEntry(user_id=user.user_id, **body.model_dump())
    )


@router.get("/feedback", response_model=list[FeedbackEntry])
async def list_feedback(request: Request, user: UserDep) -> list[FeedbackEntry]:
    return await request.app.state.tess.learning.list_for_user(user.user_id)


@router.post("/feedback/{feedback_id}/review", response_model=FeedbackEntry)
async def review_feedback(
    feedback_id: str,
    body: FeedbackReviewRequest,
    request: Request,
    user: UserDep,
) -> FeedbackEntry:
    if not ({"learning:review", "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Revue humaine requise")
    result = await request.app.state.tess.learning.review(
        feedback_id,
        reviewer_id=user.user_id,
        approve=body.approve,
        reason=body.reason,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Feedback introuvable")
    return result[0]


@router.get("/knowledge", response_model=list[PromotedKnowledge])
async def list_knowledge(request: Request, user: UserDep) -> list[PromotedKnowledge]:
    if not ({"learning:read", "learning:review", "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès apprentissage refusé")
    return await request.app.state.tess.learning.list_knowledge()
