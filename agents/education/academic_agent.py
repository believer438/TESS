"""AcademicAgent — programmes, cours et calendrier académique."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

academic_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="academic-agent",
        name="AcademicAgent",
        domain="education",
        description="Programmes académiques, cours, examens et calendrier universitaire.",
        permissions=["academic:read"],
        tools=[
            "course_catalog",
            "exam_schedule",
            "academic_calendar",
            "prerequisite_check",
        ],
        scope=["education", "academic"],
        risk_level="LOW",
        keywords=[
            "cours", "academic", "examen", "semestre", "programme",
            "calendrier académique", "crédits", "matière", "professeur",
        ],
        accept_message=(
            "AcademicAgent prépare une consultation du catalogue académique."
        ),
    )
)
