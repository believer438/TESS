from __future__ import annotations

from types import SimpleNamespace

from core.knowledge.runtime import build_runtime_knowledge
from core.orchestrator.orchestrator import TessOrchestrator


def test_runtime_knowledge_is_explicitly_authoritative() -> None:
    agents = SimpleNamespace(
        list_definitions=lambda: [
            SimpleNamespace(agent_id="planning-agent", status=SimpleNamespace(value="online")),
        ]
    )
    tools = SimpleNamespace(
        list=lambda: [
            SimpleNamespace(tool_id="create_plan", agent_ids=["planning-agent"]),
        ]
    )
    workflows = SimpleNamespace(list_workflows=lambda: [{"id": "navigation"}])

    records = build_runtime_knowledge(
        agent_registry=agents,
        tool_registry=tools,
        workflow_engine=workflows,
    )

    assert {item["metadata"]["knowledge_id"] for item in records} == {
        "tess.runtime.ai_gateway",
        "tess.runtime.agents",
        "tess.runtime.tools",
        "tess.runtime.workflows",
    }
    assert all(
        item["metadata"]["source_type"] == "runtime_authoritative"
        and item["metadata"]["verification_status"] == "verified"
        for item in records
    )
    assert "planning-agent" in next(
        item["content"] for item in records
        if item["metadata"]["knowledge_id"] == "tess.runtime.agents"
    )


def test_self_knowledge_queries_are_not_skipped_by_fast_path() -> None:
    assert TessOrchestrator._should_retrieve_memory("Qui es-tu ?")
    assert TessOrchestrator._should_retrieve_memory("Quel modèle utilises-tu actuellement ?")
    assert TessOrchestrator._should_retrieve_memory("Quels outils sont disponibles ?")
    assert not TessOrchestrator._should_retrieve_memory("Bonjour, comment allez-vous ?")
