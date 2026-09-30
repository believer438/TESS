"""VisionAgent stub — reconnaissance image locale (TESS Live)."""

from __future__ import annotations

import base64
import logging
from typing import Any

from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole, VisionAnalysisResult

logger = logging.getLogger(__name__)

_VISION_SYSTEM = """Tu analyses une image pour TESS Geo Intelligence (Goma).
Décris indices visuels: enseignes, routes, bâtiments, relief.
Réponds JSON: {
  "description": "...",
  "labels": ["..."],
  "ocr_text": "...",
  "candidates": [{"zone": "...", "confidence": 0.0-1.0}],
  "confidence": 0.0-1.0
}
Marque toujours inference_type=INFERENCE. Ne promets jamais une position exacte sans preuves."""


class VisionAgent:
    """
    Stub Phase 0 pour TESS Live / Visual Geolocation.
    Phase ultérieure: modèle vision + vector search local Goma.
    """

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self._llm = llm or create_llm_provider()

    async def analyze_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/jpeg",
        user_context: dict[str, Any] | None = None,
    ) -> VisionAnalysisResult:
        if not image_bytes:
            return self._empty_result("Image vide")

        context_hint = ""
        if user_context:
            context_hint = f"\nContexte utilisateur autorisé: {user_context}"

        prompt = (
            f"Analyse cette image ({mime_type}, {len(image_bytes)} octets).{context_hint}\n"
            "Note: en Phase 0, décris les indices probables sans certitude absolue."
        )

        try:
            response = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_VISION_SYSTEM),
                    LLMMessage(role=LLMRole.USER, content=prompt),
                ]
            )
        except Exception as exc:
            logger.debug("VisionAgent — erreur LLM: %s", exc)
            return self._heuristic_analysis(image_bytes)

        if response.structured and response.structured.get("description") is not None:
            data = response.structured
            return VisionAnalysisResult(
                description=str(data.get("description", "")),
                labels=[str(l) for l in data.get("labels", [])],
                ocr_text=data.get("ocr_text"),
                candidates=list(data.get("candidates", [])),
                confidence=float(data.get("confidence", 0.0)),
                inference_type="INFERENCE",
                provider=response.provider,
                fallback=response.fallback,
            )

        return self._heuristic_analysis(image_bytes)

    async def analyze_image_base64(
        self,
        image_b64: str,
        **kwargs: Any,
    ) -> VisionAnalysisResult:
        try:
            raw = base64.b64decode(image_b64, validate=True)
        except Exception:
            return self._empty_result("Encodage base64 invalide")
        return await self.analyze_image(raw, **kwargs)

    def _heuristic_analysis(self, image_bytes: bytes) -> VisionAnalysisResult:
        size_kb = len(image_bytes) / 1024
        return VisionAnalysisResult(
            description=(
                "Analyse visuelle stub — pipeline TESS Live non connecté. "
                f"Image reçue ({size_kb:.1f} Ko). Indices non extraits sans modèle vision."
            ),
            labels=["stub", "tess-live", "geolocation-pending"],
            candidates=[
                {
                    "zone": "Goma — zone indéterminée",
                    "confidence": 0.0,
                    "resolution_level": "ville",
                    "note": "Confiance insuffisante — collecte terrain requise",
                }
            ],
            confidence=0.0,
            inference_type="INFERENCE",
            provider="heuristic",
            fallback=True,
        )

    def _empty_result(self, reason: str) -> VisionAnalysisResult:
        return VisionAnalysisResult(
            description=reason,
            confidence=0.0,
            inference_type="INFERENCE",
            provider="stub",
            fallback=True,
        )
