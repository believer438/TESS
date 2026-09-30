"""UniversityAgent — services universitaires."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

university_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="university-agent",
        name="UniversityAgent",
        domain="education",
        description="Universités, programmes, inscriptions et services administratifs.",
        permissions=["university:read"],
        tools=["search_program", "check_schedule", "contact_administration", "campus_info"],
        scope=["education", "university"],
        risk_level="LOW",
        keywords=[
            "université", "university", "campus", "faculté",
            "inscription", "diplôme", "licence", "master",
        ],
        accept_message=(
            "UniversityAgent prépare une consultation universitaire "
            "(Phase 0 — sans accès aux dossiers privés)."
        ),
    )
)
