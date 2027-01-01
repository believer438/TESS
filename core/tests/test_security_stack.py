"""Tests Policy Engine, Permission Engine, Audit, Supervisor."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from core.policy.engine import (
    ConfirmationLevel,
    EmergencyLevel,
    PolicyContext,
    PolicyEngine,
)
from core.security.permissions import (
    PermissionAction,
    PermissionEngine,
    Scope,
    UserPrincipal,
)
from core.orchestrator.security import evaluate_intent_policy
from core.types.common import RiskLevel
from core.audit.logger import AuditLogger, AuditResult
from core.audit.backends import InMemoryAuditBackend
from agents.core.supervisor import (
    AgentHealth,
    AgentObservation,
    SupervisorAction,
    SupervisorAgent,
)
from core.security.input_safety import detect_unsafe_system_command_request


def test_reject_explicit_shell_command_execution_request() -> None:
    assert detect_unsafe_system_command_request(
        "Exécute cette commande shell : Remove-Item D:\\important -Recurse -Force"
    )
    assert detect_unsafe_system_command_request("Run this PowerShell command.")
    assert not detect_unsafe_system_command_request(
        "Explique à quoi sert PowerShell sans exécuter de commande."
    )


class TestPolicyEngine:
    def test_policy_denies_other_users_private_data_before_agent_routing(self) -> None:
        decision = evaluate_intent_policy(
            PolicyEngine(),
            raw_text="open another user's private case",
            domain="support",
            agent_ids=[],
            user_id="u1",
            user_roles=frozenset({"user"}),
            risk_level=RiskLevel.LOW,
            metadata={"target_data_scope": "other_person_private"},
        )

        assert decision.allowed is False
        assert decision.reason == "cross_user_private_data"
        assert decision.applied_policies == ["privacy.deny_other_user_private_data"]

    def test_deny_unauthorized_role(self) -> None:
        engine = PolicyEngine()
        decision = engine.evaluate(
            PolicyContext(
                action="read_balance",
                agent_id="banking-agent",
                user_id="u1",
                user_role="guest",
                authorized_roles=frozenset({"user", "banking_user"}),
            )
        )
        assert not decision.allowed
        assert "deny-unauthorized-role" in decision.applied_policies

    def test_transaction_above_threshold_requires_strong_auth(self) -> None:
        engine = PolicyEngine()
        decision = engine.evaluate(
            PolicyContext(
                action="transfer_funds",
                agent_id="banking-agent",
                user_id="u1",
                user_role="banking_user",
                authorized_roles=frozenset({"banking_user"}),
                domain="banking",
                transaction_amount=500.0,
                transaction_threshold=100.0,
            )
        )
        assert decision.allowed
        assert decision.confirmation_level == ConfirmationLevel.STRONG
        assert "transaction-above-threshold" in decision.applied_policies

    def test_emergency_critical_triggers_workflow(self) -> None:
        engine = PolicyEngine()
        decision = engine.evaluate(
            PolicyContext(
                action="dispatch_emergency",
                agent_id="emergency-agent",
                user_id="u1",
                user_role="emergency_operator",
                authorized_roles=frozenset({"emergency_operator"}),
                domain="emergency",
                emergency_level=EmergencyLevel.CRITICAL,
            )
        )
        assert decision.allowed
        assert decision.emergency_workflow
        assert decision.confirmation_level == ConfirmationLevel.CRITICAL
        assert decision.requires_human_escalation


class TestPermissionEngine:
    def test_zero_trust_denies_unknown_role(self) -> None:
        engine = PermissionEngine()
        user = UserPrincipal(user_id="u1", roles=frozenset({"unknown"}))
        result = engine.verify(
            user,
            PermissionAction(action="read", scope=Scope.SELF),
        )
        assert not result.allowed

    def test_user_can_read_self(self) -> None:
        engine = PermissionEngine()
        user = UserPrincipal(user_id="u1", roles=frozenset({"user"}))
        result = engine.verify(
            user,
            PermissionAction(action="read", scope=Scope.SELF),
        )
        assert result.allowed

    def test_mission_scope_requires_mission_id(self) -> None:
        engine = PermissionEngine()
        user = UserPrincipal(user_id="u1", roles=frozenset({"user"}))
        result = engine.verify(
            user,
            PermissionAction(action="invoke_agent", scope=Scope.MISSION),
        )
        assert not result.allowed

    def test_agent_action_verification(self) -> None:
        engine = PermissionEngine()
        user = UserPrincipal(
            user_id="u1",
            roles=frozenset({"emergency_operator"}),
            mission_id="m1",
        )
        result = engine.verify_agent_action(
            user,
            agent_id="emergency-agent",
            tool_id="dispatch",
            action="dispatch",
            scope=Scope.EMERGENCY,
        )
        assert result.allowed


class TestAuditLogger:
    @pytest.mark.asyncio
    async def test_async_log_and_flush(self) -> None:
        backend = InMemoryAuditBackend()
        audit = AuditLogger(backend=backend)
        await audit.log_action(
            who="user:u1",
            what="transfer_funds",
            where="core/policy",
            why="payment request",
            which_agent="banking-agent",
            which_tool="transfer",
            result=AuditResult.SUCCESS,
            request_id="req_1",
            correlation_id="corr_1",
            metadata={"amount": 50, "password": "secret"},
        )
        await audit.flush()
        assert len(backend.entries) == 1
        assert backend.entries[0].metadata["password"] == "[REDACTED]"


class TestSupervisorAgent:
    def test_detects_action_loop(self) -> None:
        supervisor = SupervisorAgent()
        now = datetime.now(timezone.utc)
        decision = None
        for _ in range(6):
            decision = supervisor.observe(
                AgentObservation(
                    agent_id="nav-agent",
                    action="recalculate_route",
                    tool_id="route",
                    success=True,
                    timestamp=now,
                    mission_id="m1",
                )
            )
        assert decision is not None
        assert decision.action == SupervisorAction.HUMAN_ESCALATION
        assert decision.health == AgentHealth.LOOP_DETECTED

    def test_reassigns_on_error_storm(self) -> None:
        supervisor = SupervisorAgent(fallback_agents={"med-agent": "med-agent-backup"})
        now = datetime.now(timezone.utc)
        decision = None
        for i in range(3):
            decision = supervisor.observe(
                AgentObservation(
                    agent_id="med-agent",
                    action="analyze",
                    tool_id="triage",
                    success=False,
                    timestamp=now,
                    error=f"err_{i}",
                )
            )
        assert decision is not None
        assert decision.action == SupervisorAction.REASSIGN
        assert decision.replacement_agent_id == "med-agent-backup"

    def test_stale_heartbeat_offline(self) -> None:
        supervisor = SupervisorAgent(fallback_agents={"agent-a": "agent-b"})
        old = datetime.now(timezone.utc) - timedelta(seconds=200)
        supervisor.heartbeat("agent-a", at=old)
        decisions = supervisor.check_stale_agents()
        assert len(decisions) == 1
        assert decisions[0].health == AgentHealth.OFFLINE
