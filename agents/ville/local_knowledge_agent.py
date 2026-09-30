"""LocalKnowledgeAgent — connaissance locale de Goma."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

local_knowledge_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="local-knowledge-agent",
        name="LocalKnowledgeAgent",
        domain="ville",
        description=(
            "Connaissance locale : alias de lieux, noms populaires, "
            "quartiers et repères de Goma."
        ),
        permissions=["local:read"],
        tools=[
            "search_local_place",
            "resolve_alias",
            "get_neighborhood_info",
            "local_name_lookup",
        ],
        scope=["ville", "local_knowledge", "geo"],
        risk_level="LOW",
        keywords=[
            "goma", "quartier", "chez", "alias", "repère",
            "connaissance locale", "nom local", "ruelle", "marché",
        ],
        accept_message=(
            "LocalKnowledgeAgent interroge la base de connaissance locale "
            "(Phase 0 — sans accès direct aux intégrations)."
        ),
    )
)
