"""Permission Engine — User → Roles → Scopes → Permissions → Action.

Principe zero trust: never trust, always verify.
Chaque action agent est re-vérifiée indépendamment du contexte précédent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Iterable


class Scope(StrEnum):
    """Périmètres d'accès (moindre privilège)."""

    SELF = "self"
    ORGANIZATION = "organization"
    MISSION = "mission"
    PUBLIC = "public"
    SYSTEM = "system"
    EMERGENCY = "emergency"
    BANKING = "banking"
    LEGAL = "legal"
    GEO = "geo"


@dataclass(frozen=True, slots=True)
class Permission:
    """Permission atomique: action dans un scope."""

    action: str
    scope: Scope


@dataclass(frozen=True, slots=True)
class Role:
    """Rôle regroupant des permissions."""

    role_id: str
    permissions: frozenset[Permission]
    description: str = ""


@dataclass(frozen=True, slots=True)
class UserPrincipal:
    """Identité utilisateur avec rôles et attributs ABAC."""

    user_id: str
    roles: frozenset[str]
    organization_id: str | None = None
    mission_id: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PermissionAction:
    """Action demandée par un agent avant exécution."""

    action: str
    scope: Scope
    resource_id: str | None = None
    agent_id: str | None = None
    tool_id: str | None = None
    context: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PermissionResult:
    """Résultat de vérification — jamais implicite."""

    allowed: bool
    reason: str
    matched_permission: Permission | None = None
    verified_at: str | None = None


class PermissionEngine:
    """Vérifie les permissions avant chaque action agent (zero trust)."""

    WILDCARD = "*"

    def __init__(self, role_registry: dict[str, Role] | None = None) -> None:
        self._roles: dict[str, Role] = role_registry or self._default_roles()

    @staticmethod
    def _default_roles() -> dict[str, Role]:
        return {
            "user": Role(
                role_id="user",
                permissions=frozenset(
                    {
                        Permission("read", Scope.SELF),
                        Permission("write", Scope.SELF),
                        Permission("invoke_agent", Scope.MISSION),
                    }
                ),
            ),
            "operator": Role(
                role_id="operator",
                permissions=frozenset(
                    {
                        Permission("read", Scope.MISSION),
                        Permission("write", Scope.MISSION),
                        Permission("invoke_agent", Scope.MISSION),
                        Permission("escalate", Scope.EMERGENCY),
                    }
                ),
            ),
            "admin": Role(
                role_id="admin",
                permissions=frozenset(
                    {
                        Permission(PermissionEngine.WILDCARD, Scope.SYSTEM),
                    }
                ),
            ),
            "emergency_operator": Role(
                role_id="emergency_operator",
                permissions=frozenset(
                    {
                        Permission("dispatch", Scope.EMERGENCY),
                        Permission("read", Scope.EMERGENCY),
                        Permission("invoke_agent", Scope.EMERGENCY),
                    }
                ),
            ),
            "banking_user": Role(
                role_id="banking_user",
                permissions=frozenset(
                    {
                        Permission("invoke_agent", Scope.BANKING),
                        Permission("read_balance", Scope.BANKING),
                        Permission("read_transactions", Scope.BANKING),
                        Permission("transfer_funds", Scope.BANKING),
                    }
                ),
            ),
        }

    def register_role(self, role: Role) -> None:
        self._roles[role.role_id] = role

    def verify(
        self,
        user: UserPrincipal,
        requested: PermissionAction,
        *,
        timestamp_iso: str | None = None,
    ) -> PermissionResult:
        """Vérifie une action — appel obligatoire avant chaque exécution agent."""
        if not user.user_id:
            return PermissionResult(
                allowed=False,
                reason="Identité utilisateur absente — refus zero trust",
            )

        if not user.roles:
            return PermissionResult(
                allowed=False,
                reason="Aucun rôle attribué — refus zero trust",
            )

        permissions = self._collect_permissions(user.roles)
        if not permissions:
            return PermissionResult(
                allowed=False,
                reason="Rôles inconnus ou sans permissions",
            )

        if not self._scope_context_valid(user, requested):
            return PermissionResult(
                allowed=False,
                reason=f"Contexte scope '{requested.scope.value}' invalide pour l'utilisateur",
            )

        matched = self._match_permission(permissions, requested)
        if matched is None:
            return PermissionResult(
                allowed=False,
                reason=(
                    f"Permission refusée: '{requested.action}' "
                    f"dans scope '{requested.scope.value}'"
                ),
            )

        return PermissionResult(
            allowed=True,
            reason="Permission accordée après vérification zero trust",
            matched_permission=matched,
            verified_at=timestamp_iso,
        )

    def verify_agent_action(
        self,
        user: UserPrincipal,
        agent_id: str,
        tool_id: str,
        action: str,
        scope: Scope,
        *,
        timestamp_iso: str | None = None,
    ) -> PermissionResult:
        """Point d'entrée standard pour vérifier une action agent/tool."""
        return self.verify(
            user,
            PermissionAction(
                action=action,
                scope=scope,
                agent_id=agent_id,
                tool_id=tool_id,
            ),
            timestamp_iso=timestamp_iso,
        )

    def _collect_permissions(self, role_ids: Iterable[str]) -> set[Permission]:
        collected: set[Permission] = set()
        for role_id in role_ids:
            role = self._roles.get(role_id)
            if role:
                collected.update(role.permissions)
        return collected

    def _match_permission(
        self,
        permissions: set[Permission],
        requested: PermissionAction,
    ) -> Permission | None:
        for perm in permissions:
            if perm.scope != requested.scope and perm.scope != Scope.SYSTEM:
                continue
            if perm.action == self.WILDCARD or perm.action == requested.action:
                return perm
        return None

    def _scope_context_valid(self, user: UserPrincipal, requested: PermissionAction) -> bool:
        """Contrôles ABAC minimaux par scope."""
        if requested.scope == Scope.SELF:
            return True
        if requested.scope == Scope.ORGANIZATION:
            return user.organization_id is not None
        if requested.scope == Scope.MISSION:
            return user.mission_id is not None
        if requested.scope in {Scope.EMERGENCY, Scope.BANKING, Scope.LEGAL}:
            return True
        if requested.scope == Scope.SYSTEM:
            return "admin" in user.roles
        if requested.scope == Scope.PUBLIC:
            return True
        if requested.scope == Scope.GEO:
            return True
        return False
