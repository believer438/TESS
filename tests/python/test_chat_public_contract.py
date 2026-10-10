from core.api.routes.chat import _public_relevant_memory, _sanitize_guest_data


def test_public_relevant_memory_removes_runtime_internal_metadata() -> None:
    evidence = _public_relevant_memory([
        {
            "id": "knowledge:tess.identity.name:v1",
            "content": "T.E.S.S. signifie TECHNICAL ENHANCED SMART SYSTEM.",
            "metadata": {
                "knowledge_id": "tess.identity.name",
                "category": "identity",
                "verification_status": "verified",
                "visibility": "public",
                "source": "goal-objective.md",
                "provider": "groq",
                "model": "qwen/qwen3.8-27b",
                "agent_id": "support-agent",
                "tool_id": "internal.lookup",
            },
        },
        {
            "content": "Runtime provider details",
            "metadata": {
                "category": "runtime",
                "verification_status": "verified",
                "visibility": "internal",
                "provider": "groq",
            },
        },
        {
            "content": "Runtime: provider Groq, modèle qwen, PgVectorStore, 5 agents et 49 outils.",
            "metadata": {
                "knowledge_id": "tess.runtime.tools",
                "category": "tools",
                "knowledge_status": "active",
                "source_type": "runtime_authoritative",
                "verification_status": "verified",
                "visibility": "public",
            },
        },
        {
            "content": "Familles d'agents planifiées dans la vision.",
            "metadata": {
                "knowledge_id": "tess.agents.planned_families",
                "category": "agents",
                "knowledge_status": "planned",
                "verification_status": "verified",
                "visibility": "public",
            },
        },
    ])

    assert len(evidence) == 1
    assert evidence[0]["content"].startswith("T.E.S.S.")
    serialized = str(evidence)
    assert "groq" not in serialized
    assert "qwen" not in serialized
    assert "support-agent" not in serialized
    assert "internal.lookup" not in serialized
    assert "PgVectorStore" not in serialized
    assert "49 outils" not in serialized
    assert "planifiées" not in serialized


def test_guest_data_removes_provider_and_model_details() -> None:
    sanitized = _sanitize_guest_data({
        "intelligence": {"provider": "groq", "fallback": False},
        "llm_budget": {"providers": ["groq"], "models": ["qwen"], "model_calls": 2},
        "routing": {"providers": ["groq"], "models": ["qwen"]},
        "self_knowledge": {"AVAILABLE_NOW": {"llm_provider": "groq", "llm_model": "qwen", "capability_count": 3}},
    })

    serialized = str(sanitized)
    assert "groq" not in serialized
    assert "qwen" not in serialized
    assert sanitized["llm_budget"] == {"model_calls": 2}
    assert sanitized["self_knowledge"]["AVAILABLE_NOW"] == {"capability_count": 3}


def test_guest_data_removes_internal_capability_catalog() -> None:
    sanitized = _sanitize_guest_data({
        "capabilities": {
            "agents": [{"id": "support-agent", "name": "SupportAgent"}],
            "tools": [{"id": "internal.lookup"}],
        },
        "capability_resolution": {"capability_id": "support-agent"},
        "self_knowledge": {"CAPABILITIES": [{"id": "city-agent", "name": "CityAgent"}]},
        "llm_budget": {"model_calls": 2},
        "routing": {"path": "external_model"},
        "timings_ms": {"total": 120},
        "reply": "Je peux aider avec les capacités publiques vérifiées.",
    })

    assert "capabilities" not in sanitized
    assert "capability_resolution" not in sanitized
    assert sanitized["self_knowledge"] == {}
    assert "llm_budget" not in sanitized
    assert "routing" not in sanitized
    assert "timings_ms" not in sanitized
    assert sanitized["reply"].startswith("Je peux aider")
