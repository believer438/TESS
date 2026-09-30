"""StudentAgent — vie étudiante et services."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

student_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="student-agent",
        name="StudentAgent",
        domain="education",
        description="Services étudiants : bourses, logement, associations et ressources.",
        permissions=["student:read"],
        tools=[
            "student_services",
            "scholarship_info",
            "student_housing",
            "campus_events",
        ],
        scope=["education", "student"],
        risk_level="LOW",
        keywords=[
            "étudiant", "student", "bourse", "campus", "association",
            "logement étudiant", "vie étudiante", "carte étudiante",
        ],
        accept_message=(
            "StudentAgent oriente vers les services étudiants disponibles "
            "(Phase 0 — sans accès aux notes personnelles)."
        ),
    )
)
