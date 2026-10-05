"""PlanningLLMAgent — plans complexes multi-agents."""

from __future__ import annotations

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
  "steps": [{"step_id": "t1", "action": "...", "agent_hint": "...", "dependencies": [], "parallel_group": 0}]
}
Utilise uniquement les identifiants exacts d'agents et de capacités fournis.
Respecte le principe: policy → permissions → exécution. Pas d'actions sensibles sans confirmation."""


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
            user_prompt += f"\nContexte: {context}"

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
            return self._heuristic_plan(goal, domain, priority, available_agents)

        if response.structured and response.structured.get("steps"):
            return self._from_structured(response.structured, response.provider, response.fallback)

        return self._heuristic_plan(goal, domain, priority, available_agents)

    def _from_structured(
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
        )

    def _heuristic_plan(
        self,
        goal: str,
        domain: str,
        priority: str,
        available_agents: list[str] | None,
    ) -> PlanningResult:
        agent = (available_agents or ["supervisor-agent"])[0]
        steps: list[PlanningStep] = [
            PlanningStep(step_id="t1", action="classify_intent", agent_hint="reasoning-agent"),
            PlanningStep(step_id="t2", action="evaluate_policy", agent_hint="security-agent", dependencies=["t1"]),
        ]

        if domain in ("emergency", "medical"):
            steps.extend(
                [
                    PlanningStep(
                        step_id="t3",
                        action="resolve_location",
                        agent_hint="location-agent",
                        dependencies=["t2"],
                        parallel_group=1,
                    ),
                    PlanningStep(
                        step_id="t4",
                        action="assess_situation",
                        agent_hint=f"{domain}-agent",
                        dependencies=["t2"],
                        parallel_group=1,
                    ),
                    PlanningStep(
                        step_id="t5",
                        action="coordinate_response",
                        agent_hint="communication-agent",
                        dependencies=["t3", "t4"],
                    ),
                ]
            )
        else:
            steps.append(
                PlanningStep(
                    step_id="t3",
                    action="delegate_domain",
                    agent_hint=agent,
                    dependencies=["t2"],
                )
            )

        if priority in ("P0", "P1"):
            steps.insert(
                0,
                PlanningStep(step_id="t0", action="flag_priority", agent_hint="security-agent"),
            )

        return PlanningResult(
            plan_id=f"pln_{uuid.uuid4().hex[:10]}",
            goal=goal,
            steps=steps,
            rationale=f"Plan heuristique {domain} — {len(steps)} étapes",
            provider="heuristic",
            fallback=True,
        )
