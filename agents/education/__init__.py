"""Agents domaine Éducation."""

from .university_agent import university_agent
from .school_agent import school_agent
from .student_agent import student_agent
from .academic_agent import academic_agent
from .orchestrator import education_orchestrator

EDUCATION_AGENTS = [
    university_agent,
    school_agent,
    student_agent,
    academic_agent,
    education_orchestrator,
]

__all__ = [
    "EDUCATION_AGENTS",
    "university_agent",
    "school_agent",
    "student_agent",
    "academic_agent",
    "education_orchestrator",
]
