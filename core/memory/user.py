"""Mémoire utilisateur — préférences et lieux privés autorisés uniquement."""

from __future__ import annotations

from typing import Any

from core.memory.base import InMemoryDomainStore, MemoryDomain


class UserMemory(InMemoryDomainStore):
    """
    Préférences utilisateur autorisées (locale, lieux privés, contacts).
    Ne stocke JAMAIS de données bancaires, universitaires ou municipales.
    """

    ALLOWED_KEYS = frozenset(
        {
            "locale",
            "timezone",
            "preferred_language",
            "private_places",
            "favorite_contacts",
            "notification_preferences",
            "accessibility",
        }
    )

    def __init__(self) -> None:
        super().__init__(MemoryDomain.USER)

    def set_preference(self, user_id: str, key: str, value: Any) -> None:
        if key not in self.ALLOWED_KEYS:
            raise PermissionError(
                f"Clé '{key}' interdite en User Memory — utiliser le store institutionnel approprié."
            )
        self.set(user_id, key, value)

    def get_preference(self, user_id: str, key: str, default: Any = None) -> Any:
        return self.get(user_id, key) if self.get(user_id, key) is not None else default

    def add_private_place(self, user_id: str, label: str, place: dict[str, Any]) -> None:
        places: dict[str, Any] = self.get_preference(user_id, "private_places", {})
        places[label] = place
        self.set_preference(user_id, "private_places", places)
