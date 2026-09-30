"""Supervision indépendante : arrêt, validation humaine et états fail-safe."""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from core.autonomy.models import ApprovalRequest, AutonomyLevel, GatekeeperState
from core.types.common import RiskLevel


class HumanApprovalStore:
    def __init__(self) -> None:
        self._requests: dict[str, ApprovalRequest] = {}
        self._changed = asyncio.Condition()

    async def request(self, request: ApprovalRequest) -> ApprovalRequest:
        async with self._changed:
            self._requests[request.approval_id] = request
            self._changed.notify_all()
        return request

    def get(self, approval_id: str) -> ApprovalRequest | None:
        return self._requests.get(approval_id)

    def list(self, *, status: str | None = None) -> list[ApprovalRequest]:
        requests = list(self._requests.values())
        if status is not None:
            requests = [request for request in requests if request.status == status]
        return requests

    def find(self, mission_id: str, step_id: str) -> ApprovalRequest | None:
        """Retourne la décision existante pour éviter les doubles approbations."""
        for request in reversed(list(self._requests.values())):
            if request.mission_id == mission_id and request.step_id == step_id:
                return request
        return None

    async def decide(self, approval_id: str, *, approved: bool, decided_by: str) -> ApprovalRequest:
        if not decided_by:
            raise ValueError("Une décision humaine doit être attribuée à un opérateur")
        async with self._changed:
            request = self._requests.get(approval_id)
            if request is None:
                raise KeyError(approval_id)
            if request.status != "PENDING":
                raise ValueError("Cette demande a déjà été décidée")
            request.status = "APPROVED" if approved else "REJECTED"
            request.decided_by = decided_by
            request.decided_at = datetime.now(timezone.utc)
            self._changed.notify_all()
            return request


@dataclass
class _Circuit:
    failures: int = 0
    opened_until: float = 0.0

    async def wait(self, approval_id: str, timeout: float) -> ApprovalRequest:
        async def _wait() -> ApprovalRequest:
            async with self._changed:
                while True:
                    request = self._requests.get(approval_id)
                    if request and request.status != "PENDING":
                        return request
                    await self._changed.wait()

        return await asyncio.wait_for(_wait(), timeout=timeout)


class AutonomyGatekeeper:
    """Kill switch hors boucle agentique et politique d'approbation fail-closed."""

    def __init__(self, approvals: HumanApprovalStore | None = None) -> None:
        self._state = GatekeeperState.RUNNING
        self._reason = ""
        self.approvals = approvals or HumanApprovalStore()
        self._lock = asyncio.Lock()
        self._lockdown = False
        self._tokens: dict[str, tuple[str, float]] = {}
        self._circuits: dict[str, _Circuit] = {}
        self._failure_threshold = 3
        self._cooldown_seconds = 30.0

    @property
    def state(self) -> GatekeeperState:
        return self._state

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def lockdown(self) -> bool:
        return self._lockdown

    async def stop(self, reason: str, *, operator_id: str) -> None:
        if not reason or not operator_id:
            raise ValueError("Arrêt refusé sans raison et opérateur identifié")
        async with self._lock:
            self._state = GatekeeperState.STOPPED
            self._reason = reason

    async def resume(self, *, operator_id: str) -> None:
        if not operator_id:
            raise ValueError("Reprise refusée sans opérateur identifié")
        async with self._lock:
            self._state = GatekeeperState.RUNNING
            self._reason = ""

    async def emergency_lockdown(self, reason: str, *, operator_id: str) -> None:
        """Passe tout le runtime en DEFAULT DENY et révoque les tokens."""
        await self.stop(reason, operator_id=operator_id)
        async with self._lock:
            self._lockdown = True
            self._tokens.clear()

    async def release_lockdown(self, *, operator_id: str) -> None:
        if not operator_id:
            raise ValueError("Sortie de lockdown refusée sans opérateur identifié")
        async with self._lock:
            self._lockdown = False
            self._state = GatekeeperState.RUNNING
            self._reason = ""

    async def issue_token(self, agent_id: str, ttl_seconds: int = 300) -> str:
        if self._lockdown or self._state == GatekeeperState.STOPPED:
            raise PermissionError("Émission de token interdite pendant l'arrêt ou le lockdown")
        if not agent_id or ttl_seconds < 1 or ttl_seconds > 3600:
            raise ValueError("Token agent invalide")
        token = secrets.token_urlsafe(32)
        self._tokens[token] = (agent_id, datetime.now(timezone.utc).timestamp() + ttl_seconds)
        return token

    def validate_token(self, token: str, agent_id: str) -> bool:
        entry = self._tokens.get(token)
        if not entry or entry[0] != agent_id:
            return False
        if entry[1] <= datetime.now(timezone.utc).timestamp() or self._lockdown:
            self._tokens.pop(token, None)
            return False
        return True

    def revoke_token(self, token: str) -> None:
        self._tokens.pop(token, None)

    def record_failure(self, agent_id: str) -> None:
        circuit = self._circuits.setdefault(agent_id, _Circuit())
        circuit.failures += 1
        if circuit.failures >= self._failure_threshold:
            circuit.opened_until = datetime.now(timezone.utc).timestamp() + self._cooldown_seconds

    def record_success(self, agent_id: str) -> None:
        self._circuits.pop(agent_id, None)

    def circuit_open(self, agent_id: str) -> bool:
        circuit = self._circuits.get(agent_id)
        if not circuit:
            return False
        if circuit.opened_until <= datetime.now(timezone.utc).timestamp():
            self._circuits.pop(agent_id, None)
            return False
        return True

    def can_execute(
        self,
        risk: RiskLevel,
        *,
        agent_id: str | None = None,
        autonomy_level: AutonomyLevel = AutonomyLevel.RECOMMEND,
    ) -> tuple[bool, str]:
        if self._lockdown:
            return False, "EMERGENCY_LOCKDOWN: DEFAULT DENY"
        if self._state == GatekeeperState.STOPPED:
            return False, f"Gatekeeper arrêté: {self._reason}"
        if agent_id and self.circuit_open(agent_id):
            return False, f"Circuit ouvert pour {agent_id} après erreurs répétées"
        if autonomy_level == AutonomyLevel.OBSERVE and risk != RiskLevel.LOW:
            return False, "Niveau OBSERVE incompatible avec une action non basse"
        if autonomy_level == AutonomyLevel.ADVANCED:
            return False, "Niveau ADVANCED interdit sans politique et validation dédiées"
        if risk == RiskLevel.CRITICAL:
            return False, "Une approbation humaine est obligatoire pour une action critique"
        return True, "Autorisé par le gatekeeper"

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self._state,
            "reason": self._reason,
            "lockdown": self._lockdown,
            "active_tokens": len(self._tokens),
            "open_circuits": [agent_id for agent_id in self._circuits if self.circuit_open(agent_id)],
        }
