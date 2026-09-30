"""Façade Memory System — accès unifié avec séparation stricte des domaines."""

from __future__ import annotations

from core.memory.conversation import ConversationMemory
from core.memory.geo import GeoMemoryStub
from core.memory.institutional import InstitutionalMemoryStub
from core.memory.mission import MissionMemory
from core.memory.user import UserMemory
from core.memory.vector_store import (
    InMemoryVectorStore,
    PgVectorStore,
    VectorDocument,
    VectorSearchResult,
    VectorStore,
    create_vector_store,
)


class MemorySystem:
    """
    Système mémoire TESS.
    USER ≠ BANK ≠ UNIVERSITY ≠ CITY — chaque store est indépendant.
    """

    def __init__(self) -> None:
        self.conversation = ConversationMemory()
        self.user = UserMemory()
        self.mission = MissionMemory()
        self.institutional = InstitutionalMemoryStub()
        self.geo = GeoMemoryStub()
        self.vector = create_vector_store()

    def clear_session(self, session_id: str) -> None:
        """Efface uniquement la mémoire conversationnelle de session."""
        for key in self.conversation.list_keys(session_id):
            self.conversation.delete(session_id, key)
