"""TranslationAgent — traduction multilingue."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

translation_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="translation-agent",
        name="TranslationAgent",
        domain="communication",
        description="Traduction texte et parole (français, swahili, lingala, anglais).",
        permissions=["communication:translate"],
        tools=["translate_text", "detect_language", "translate_speech", "glossary_lookup"],
        scope=["communication", "translation"],
        risk_level="LOW",
        keywords=[
            "traduire", "translation", "traduction", "swahili",
            "lingala", "anglais", "français", "interpréter",
        ],
        accept_message=(
            "TranslationAgent prépare une traduction via AI Gateway."
        ),
    )
)
