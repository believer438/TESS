"""Mémoire institutionnelle (stub) — séparation BANK / UNIVERSITY / CITY."""

from __future__ import annotations

from typing import Any

from core.memory.base import InMemoryDomainStore, MemoryDomain


class InstitutionalMemoryStub:
    """
    Stubs pour mémoires institutionnelles strictement séparées.
    Chaque sous-store refuse l'accès croisé entre domaines.
    """

    def __init__(self) -> None:
        self._bank = InMemoryDomainStore(MemoryDomain.INSTITUTIONAL_BANK)
        self._university = InMemoryDomainStore(MemoryDomain.INSTITUTIONAL_UNIVERSITY)
        self._city = InMemoryDomainStore(MemoryDomain.INSTITUTIONAL_CITY)

    @property
    def bank(self) -> InMemoryDomainStore:
        return self._bank

    @property
    def university(self) -> InMemoryDomainStore:
        return self._university

    @property
    def city(self) -> InMemoryDomainStore:
        return self._city

    def get_store(self, institution: str) -> InMemoryDomainStore:
        mapping = {
            "bank": self._bank,
            "banking": self._bank,
            "university": self._university,
            "city": self._city,
        }
        store = mapping.get(institution.lower())
        if store is None:
            raise ValueError(
                f"Institution '{institution}' inconnue. Domaines: bank, university, city."
            )
        return store

    def set_record(
        self,
        institution: str,
        org_id: str,
        key: str,
        value: Any,
    ) -> None:
        self.get_store(institution).set(org_id, key, value)

    def get_record(self, institution: str, org_id: str, key: str) -> Any | None:
        return self.get_store(institution).get(org_id, key)
