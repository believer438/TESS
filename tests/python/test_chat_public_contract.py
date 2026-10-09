from core.api.routes.chat import _public_relevant_memory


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
    ])

    assert len(evidence) == 1
    assert evidence[0]["content"].startswith("T.E.S.S.")
    serialized = str(evidence)
    assert "groq" not in serialized
    assert "qwen" not in serialized
    assert "support-agent" not in serialized
    assert "internal.lookup" not in serialized
