"""Mémoire mission — opérations en cours et état des tâches."""

from __future__ import annotations

from typing import Any

from core.memory.base import InMemoryDomainStore, MemoryDomain


class MissionMemory(InMemoryDomainStore):
    """État opérationnel des missions actives — isolé du profil utilisateur."""

    def __init__(self) -> None:
        super().__init__(MemoryDomain.MISSION)

    def set_mission_state(self, mission_id: str, state: dict[str, Any]) -> None:
        self.set(mission_id, "state", state)

    def get_mission_state(self, mission_id: str) -> dict[str, Any]:
        return self.get(mission_id, "state") or {}

    def set_step_result(self, mission_id: str, step_id: str, result: dict[str, Any]) -> None:
        results: dict[str, Any] = self.get(mission_id, "step_results") or {}
        results[step_id] = result
        self.set(mission_id, "step_results", results)

    def get_step_result(self, mission_id: str, step_id: str) -> dict[str, Any] | None:
        results: dict[str, Any] = self.get(mission_id, "step_results") or {}
        return results.get(step_id)

    def list_active_missions(self, user_id: str) -> list[str]:
        index: list[str] = self.get(f"user:{user_id}", "active_missions") or []
        return index

    def register_active_mission(self, user_id: str, mission_id: str) -> None:
        index = self.list_active_missions(user_id)
        if mission_id not in index:
            index.append(mission_id)
        self.set(f"user:{user_id}", "active_missions", index)
