"""Types partagés pour la couche intelligence TESS."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class LLMRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class LLMMessage(BaseModel):
    role: LLMRole
    content: str


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float | None = Field(default=None, ge=0.0)


class LLMCallMetrics(BaseModel):
    """Safe observability record for one gateway call (no prompt content)."""

    provider: str
    model: str
    status: str
    duration_ms: int = Field(ge=0)
    fallback: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float | None = Field(default=None, ge=0.0)
    error: str | None = None


class LLMResponse(BaseModel):
    content: str
    model: str
    provider: str
    usage: LLMUsage = Field(default_factory=LLMUsage)
    structured: dict[str, Any] | None = None
    fallback: bool = False


class LLMStreamChunk(BaseModel):
    """Chunk public de génération, sans chaîne de pensée privée."""

    content: str = ""
    provider: str = "unknown"
    model: str = "unknown"
    done: bool = False
    usage: LLMUsage | None = None


class EmbeddingResult(BaseModel):
    vector: list[float]
    model: str
    provider: str
    fallback: bool = False


class RerankCandidate(BaseModel):
    candidate_id: str
    content: str
    score: float = 0.0


class RerankResult(BaseModel):
    candidate_id: str
    score: float
    original_score: float = 0.0


class TranscriptionResult(BaseModel):
    text: str
    language: str | None = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    provider: str = "stub"
    fallback: bool = True


class SpeechSynthesisResult(BaseModel):
    audio_format: str = "wav"
    duration_ms: int = 0
    provider: str = "stub"
    fallback: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class VisionAnalysisResult(BaseModel):
    description: str
    labels: list[str] = Field(default_factory=list)
    ocr_text: str | None = None
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    inference_type: str = "INFERENCE"
    provider: str = "stub"
    fallback: bool = True


class TranslationResult(BaseModel):
    source_text: str
    translated_text: str
    source_language: str
    target_language: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    provider: str
    fallback: bool = False
    glossary_applied: bool = False


class ReasoningStep(BaseModel):
    step_id: str
    thought: str
    evidence: list[str] = Field(default_factory=list)


class ReasoningResult(BaseModel):
    conclusion: str
    steps: list[ReasoningStep] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    provider: str
    fallback: bool = False


class PlanningStep(BaseModel):
    step_id: str
    action: str
    agent_hint: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    argument_bindings: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    parallel_group: int = 0


class PlanningResult(BaseModel):
    plan_id: str
    goal: str
    steps: list[PlanningStep] = Field(default_factory=list)
    rationale: str = ""
    provider: str
    fallback: bool = False
    # Utilisé par la revue post-exécution : une absence de preuve de besoin
    # supplémentaire ne doit jamais déclencher une seconde action.
    sufficient: bool = True
