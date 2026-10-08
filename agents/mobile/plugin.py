"""MobileAgent — plugin plug-and-play pour le registre TESS."""

from agents.base.factory import CreateAgentStubOptions, StubAgent, create_agent_stub

# Alias backward-compat (bootstrap legacy importait MobileAgentPlugin)
MobileAgentPlugin = StubAgent

mobile_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="mobile-agent",
        name="MobileAgent",
        domain="mobile",
        description=(
            "Coordonne TessSheet, routage chat mobile et actions UI "
            "déclenchées par l'orchestrateur."
        ),
        permissions=["mobile:read", "mobile:ui"],
        tools=["sheet_control", "chat_route"],
        scope=["mobile"],
        risk_level="LOW",
        # Le nom de l'assistante n'est pas une intention mobile. Le déclarer
        # comme mot-clé détourne les phrases ordinaires (« comment ça va,
        # TESS ? ») vers le pipeline d'agents au lieu de la conversation.
        keywords=["mobile", "sheet", "interface", "écran", "panel"],
        accept_message=(
            "MobileAgent coordonne l'interface mobile et le TessSheet "
            "(Phase 0 — stub UI)."
        ),
    )
)
