"""SchoolAgent — écoles primaires et secondaires."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

school_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="school-agent",
        name="SchoolAgent",
        domain="education",
        description="Écoles, horaires, inscriptions et orientation scolaire.",
        permissions=["school:read"],
        tools=["search_school", "school_schedule", "enrollment_info", "school_contact"],
        scope=["education", "school"],
        risk_level="LOW",
        keywords=[
            "école", "school", "primaire", "secondaire", "lycée",
            "collège", "classe", "horaire scolaire", "inscription scolaire",
        ],
        accept_message=(
            "SchoolAgent prépare une consultation scolaire via les tools déclarés."
        ),
    )
)
