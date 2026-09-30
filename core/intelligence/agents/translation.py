"""TranslationLLMAgent — traduction pour Communication Agent."""

from __future__ import annotations

import logging
import re

from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole, TranslationResult

logger = logging.getLogger(__name__)

_SUPPORTED = frozenset({"fr", "fr-CD", "sw", "sw-CD", "ln", "en", "en-US"})
_GLOSSARY: dict[tuple[str, str], str] = {
    ("TESS", "sw"): "TESS",
    ("urgence", "sw"): "dharura",
    ("Goma", "sw"): "Goma",
}

_TRANSLATION_SYSTEM = """Tu es TranslationAgent pour TESS (RDC).
Traduis fidèlement entre français, swahili, lingala et anglais.
Réponds JSON: {
  "translated_text": "...",
  "source_language": "fr",
  "target_language": "sw",
  "confidence": 0.0-1.0
}"""


class TranslationLLMAgent:
    """Branché sur le domaine communication — AI Gateway."""

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self._llm = llm or create_llm_provider()

    async def translate(
        self,
        text: str,
        *,
        source_language: str = "auto",
        target_language: str = "fr-CD",
    ) -> TranslationResult:
        src = self._normalize_lang(source_language)
        tgt = self._normalize_lang(target_language)
        detected = src if src != "auto" else self.detect_language(text)

        glossary_hit = self._apply_glossary(text, detected, tgt)
        if glossary_hit:
            return TranslationResult(
                source_text=text,
                translated_text=glossary_hit,
                source_language=detected,
                target_language=tgt,
                confidence=0.95,
                provider="glossary",
                fallback=False,
                glossary_applied=True,
            )

        prompt = f"Texte: {text}\nSource: {detected}\nCible: {tgt}"
        try:
            response = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_TRANSLATION_SYSTEM),
                    LLMMessage(role=LLMRole.USER, content=prompt),
                ]
            )
        except Exception as exc:
            logger.debug("TranslationLLMAgent — erreur LLM: %s", exc)
            return self._heuristic_translate(text, detected, tgt)

        if response.structured:
            data = response.structured
            return TranslationResult(
                source_text=text,
                translated_text=str(data.get("translated_text", text)),
                source_language=str(data.get("source_language", detected)),
                target_language=str(data.get("target_language", tgt)),
                confidence=float(data.get("confidence", 0.7)),
                provider=response.provider,
                fallback=response.fallback,
            )

        return self._heuristic_translate(text, detected, tgt)

    def detect_language(self, text: str) -> str:
        lower = text.lower()
        if re.search(r"\b(na|kwa|habari|asante)\b", lower):
            return "sw-CD"
        if re.search(r"\b(mbotama|malamu|mbote)\b", lower):
            return "ln"
        if re.search(r"\b(the|hello|please|thank)\b", lower):
            return "en"
        return "fr-CD"

    def _apply_glossary(self, text: str, src: str, tgt: str) -> str | None:
        for (term, lang), translated in _GLOSSARY.items():
            if lang == tgt.split("-")[0] and term.lower() in text.lower():
                return text.replace(term, translated)
        return None

    def _heuristic_translate(self, text: str, src: str, tgt: str) -> TranslationResult:
        if src.split("-")[0] == tgt.split("-")[0]:
            translated = text
            confidence = 1.0
        else:
            translated = f"[traduction stub {src}→{tgt}] {text}"
            confidence = 0.3

        return TranslationResult(
            source_text=text,
            translated_text=translated,
            source_language=src,
            target_language=tgt,
            confidence=confidence,
            provider="heuristic",
            fallback=True,
        )

    @staticmethod
    def _normalize_lang(code: str) -> str:
        code = code.strip().lower()
        if code in _SUPPORTED or code == "auto":
            return code
        short = code.split("-")[0]
        if short in {"fr", "sw", "ln", "en"}:
            return f"{short}-CD" if short != "en" else "en-US"
        return "fr-CD"
