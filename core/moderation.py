"""Classifieur de modération TESS, déterministe et sans appel LLM inutile."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ModerationRequest(BaseModel):
    content_type: str = Field(pattern=r"^(PRODUCT|REVIEW|IMAGE|MESSAGE|SHOP|SELLER_PROFILE)$")
    text: str = Field(default="", max_length=50_000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModerationResult(BaseModel):
    provider: str = "tess-rules"
    model_version: str = "moderation-rules-v1"
    risk_score: float = Field(ge=0, le=100)
    labels: list[str]
    recommendation: str
    explanation: str


class TessModerationClassifier:
    _hard = ("csam", "child sexual", "terrorist instruction", "explosive recipe")
    _high = ("weapon", "arme", "fraud", "scam", "counterfeit", "contrefaçon", "hate", "haine")
    _medium = ("spam", "whatsapp", "telegram", "contact me", "urgent payment", "paiement urgent")

    def classify(self, request: ModerationRequest) -> ModerationResult:
        normalized = " ".join(request.text.lower().split())
        labels: set[str] = set()
        score = 0.0
        if any(phrase in normalized for phrase in self._hard):
            labels.add("HARD_POLICY")
            score = 99.0
        if any(phrase in normalized for phrase in self._high):
            labels.add("HIGH_RISK")
            score = max(score, 85.0)
        if any(phrase in normalized for phrase in self._medium):
            labels.add("SUSPICIOUS")
            score = max(score, 55.0)
        if request.content_type == "IMAGE" and not str(request.metadata.get("mime_type", "")).startswith("image/"):
            labels.add("INVALID_MEDIA_TYPE")
            score = max(score, 80.0)
        recommendation = "REJECTED" if score >= 95 else "REVIEW" if score >= 40 else "APPROVED"
        return ModerationResult(
            risk_score=score,
            labels=sorted(labels),
            recommendation=recommendation,
            explanation="; ".join(sorted(labels)) or "Aucun signal déterministe.",
        )


classifier = TessModerationClassifier()


__all__ = ["ModerationRequest", "ModerationResult", "TessModerationClassifier", "classifier"]
