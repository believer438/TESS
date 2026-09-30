"""Mini-orchestrateur domaine Éducation."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.education.university_agent import university_agent
from agents.education.school_agent import school_agent
from agents.education.student_agent import student_agent
from agents.education.academic_agent import academic_agent

education_orchestrator = MiniOrchestrator(
    _id="education-orchestrator",
    _name="EducationOrchestrator",
    _domain="education",
    _description=(
        "Coordonne UniversityAgent, SchoolAgent, StudentAgent et AcademicAgent."
    ),
    _sub_agents=[university_agent, school_agent, student_agent, academic_agent],
    _permissions=["education:read", "education:coordinate"],
    _scope=["education"],
    _keywords=[
        "éducation", "education", "école", "université", "étudiant",
        "cours", "inscription", "académique",
    ],
    _risk_level="LOW",
)
