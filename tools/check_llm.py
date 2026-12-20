"""Vérifie le modèle configuré. Un appel réel exige l'option --call."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

from core.intelligence.base import LLMProvider
from core.intelligence.config import AIProviderName, get_ai_settings
from core.intelligence.factory import create_llm_provider
from core.intelligence.providers.llm_gateway import LLMGateway
from core.intelligence.types import LLMMessage, LLMRole


async def probe(provider: LLMProvider) -> dict[str, Any]:
    """Effectue un seul appel JSON court sans exécuter de tâche métier."""
    started = time.monotonic()
    try:
        response = await provider.complete_json(
            [LLMMessage(role=LLMRole.USER, content='Réponds uniquement avec {"ready": true}.')],
            temperature=0.0,
            max_tokens=48,
        )
        ready = not response.fallback and isinstance(response.structured, dict) and response.structured.get("ready") is True
        return {
            "status": "ok" if ready else "invalid_response",
            "provider": response.provider,
            "model": response.model,
            "duration_ms": round((time.monotonic() - started) * 1000),
            "usage": response.usage.model_dump(),
        }
    except Exception as exc:
        # Les messages d'erreur du fournisseur peuvent contenir des données privées.
        return {"status": "error", "error_type": type(exc).__name__,
                "duration_ms": round((time.monotonic() - started) * 1000)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--call", action="store_true", help="autorise un appel réel, potentiellement facturé")
    args = parser.parse_args()
    settings = get_ai_settings()
    name = settings.effective_provider()
    configured = name != AIProviderName.HEURISTIC and settings.has_llm_credentials()
    if not args.call or not configured:
        print(json.dumps({"provider": name.value, "configured": configured,
                          "status": "not_called" if configured else "unconfigured"}, ensure_ascii=False))
        return 0 if configured else 1
    result = asyncio.run(probe(LLMGateway(create_llm_provider(settings))))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
