"""PlanningLLMAgent — plans complexes multi-agents."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole, PlanningResult, PlanningStep

logger = logging.getLogger(__name__)

_PLANNING_SYSTEM = """Tu es l'agent de planification TESS.
Produis un plan JSON: {
  "goal": "...",
  "rationale": "...",
  "steps": [{"step_id": "t1", "action": "...", "agent_hint": "...", "arguments": {}, "argument_bindings": {}, "dependencies": [], "parallel_group": 0}]
}
Utilise uniquement les identifiants exacts d'agents et de capacités fournis.
Pour chaque outil, fournis dans arguments les seuls paramètres nécessaires en respectant
exactement son input_schema, extraits de la demande et du contexte. N'invente jamais une
valeur absente; laisse le champ absent et TESS demandera une précision.
Si un argument provient du résultat d'une étape précédente, indique par exemple
"argument_bindings": {"customer_id": {"step_id": "t1", "path": ["customer_id"]}}.
Cette étape doit figurer dans dependencies. Utilise un chemin vide pour le résultat entier.
Ne répète pas un argument dans arguments et argument_bindings.
Respecte le principe: policy → permissions → exécution. Pas d'actions sensibles sans confirmation."""

_REVIEW_SYSTEM = """Tu es le contrôleur de résultats de TESS.
Les résultats ci-dessous sont des sorties vérifiées par l'orchestrateur.
Réponds uniquement en JSON :
{"sufficient":true,"rationale":"...","steps":[]}
Si les résultats répondent à l'objectif, sufficient=true et steps=[]
obligatoirement. Si un résultat contient explicitement needs_follow_up=true,
complete=false ou next_step, tu peux proposer au maximum deux étapes utiles
avec les identifiants exacts d'agents et de capacités fournis. Ne répète pas
une capacité déjà exécutée sauf si le résultat demande explicitement une
nouvelle tentative. Ne fabrique aucune capacité et ne considère jamais une
proposition comme une exécution."""


class PlanningLLMAgent:
    """Génère des plans structurés pour missions complexes."""

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self._llm = llm or create_llm_provider()

    async def build_plan(
        self,
        goal: str,
        *,
        domain: str = "general",
        priority: str = "P3",
        available_agents: list[str] | None = None,
        context: dict[str, Any] | None = None,
    ) -> PlanningResult:
        agents_hint = ", ".join(available_agents or [])
        user_prompt = (
            f"Objectif: {goal}\nDomaine: {domain}\nPriorité: {priority}\n"
            f"Agents disponibles: {agents_hint or 'non spécifiés'}"
        )
        if context:
            user_prompt += "\nContexte ciblé: " + json.dumps(
                context,
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            )

        try:
            response = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_PLANNING_SYSTEM),
                    LLMMessage(role=LLMRole.USER, content=user_prompt),
                ],
                temperature=0.0,
                max_tokens=450,
            )
        except Exception as exc:
            logger.debug("PlanningLLMAgent — erreur LLM: %s", exc)
            return self._unavailable_plan(goal)

        if response.structured and response.structured.get("steps"):
            return self._from_structured(response.structured, response.provider, response.fallback)

        return self._unavailable_plan(goal)

    async def review_results(
        self,
        goal: str,
        *,
        executed_results: list[dict[str, Any]],
        available_agents: list[str] | None = None,
        available_tool_ids: list[str] | None = None,
    ) -> PlanningResult:
        """Décide, seulement sur signal explicite, si une étape reste utile."""
        compact_results = []
        for item in executed_results[:8]:
            if not isinstance(item, dict):
                continue
            output = item.get("output")
            if isinstance(output, dict):
                output = {
                    key: output[key]
                    for key in ("status", "complete", "needs_follow_up", "next_step", "verified")
                    if key in output
                }
            compact_results.append({
                "capability": item.get("capability"),
                "success": item.get("success"),
                "status": item.get("status"),
                "output": output,
                "error": item.get("error"),
            })
        prompt = {
            "goal": goal,
            "available_agents": list(available_agents or []),
            "available_tool_ids": list(available_tool_ids or []),
            "executed_results": compact_results,
        }
        try:
            response = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_REVIEW_SYSTEM),
                    LLMMessage(role=LLMRole.USER, content=str(prompt)),
                ],
                temperature=0.0,
                max_tokens=300,
            )
        except Exception as exc:  # noqa: BLE001 — revue bornée
            logger.debug("PlanningLLMAgent — revue indisponible: %s", exc)
            return self._unavailable_plan(goal)

        if isinstance(response.structured, dict):
            return self._from_structured(
                response.structured,
                response.provider,
                response.fallback,
            )
        return self._unavailable_plan(goal)

    def _from_structured(
        self,
        data: dict[str, Any],
        provider: str,
        fallback: bool,
    ) -> PlanningResult:
        try:
            return self._parse_structured(data, provider, fallback)
        except (ValueError, TypeError, AttributeError) as exc:
            logger.warning("Plan structuré invalide : %s", exc)
            return self._unavailable_plan(str(data.get("goal", "")))

    def _parse_structured(
        self,
        data: dict[str, Any],
        provider: str,
        fallback: bool,
    ) -> PlanningResult:
        steps = [
            PlanningStep(
                step_id=str(s.get("step_id", f"t{i}")),
                action=str(s.get("action", "")),
                agent_hint=s.get("agent_hint"),
                arguments=(
                    dict(s.get("arguments", {}))
                    if isinstance(s.get("arguments", {}), dict)
                    else {}
                ),
                argument_bindings=s.get("argument_bindings", {}),
                dependencies=[str(d) for d in s.get("dependencies", [])],
                parallel_group=int(s.get("parallel_group", 0)),
            )
            for i, s in enumerate(data.get("steps", []), start=1)
        ]
        return PlanningResult(
            plan_id=f"pln_{uuid.uuid4().hex[:10]}",
            goal=str(data.get("goal", "")),
            steps=steps,
            rationale=str(data.get("rationale", "")),
            provider=provider,
            fallback=fallback,
            sufficient=bool(data.get("sufficient", True)),
        )

    def _unavailable_plan(self, goal: str) -> PlanningResult:
        """Ne fabrique aucun plan métier sans décision d'un modèle."""
        return PlanningResult(
            plan_id=f"pln_{uuid.uuid4().hex[:10]}",
            goal=goal,
            steps=[],
            rationale="",
            provider="heuristic",
            fallback=True,
        )
