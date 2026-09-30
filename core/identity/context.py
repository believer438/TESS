"""Contexte d'identité tenant/organisation — pont vers Context Engine Core."""

from __future__ import annotations

from dataclasses import dataclass, field

from .schemas import IdentityContextResponse


@dataclass
class TessIdentityContext:
    user_id: str
    session_id: str
    device_id: str | None = None
    application_id: str | None = None
    organization_id: str | None = None
    roles: list[str] = field(default_factory=lambda: ["user"])
    organization_roles: list[str] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)
    locale: str = "fr-CD"
    timezone: str = "Africa/Lubumbashi"

    def to_response(self) -> IdentityContextResponse:
        return IdentityContextResponse(
            user_id=self.user_id,
            session_id=self.session_id,
            device_id=self.device_id,
            application_id=self.application_id,
            organization_id=self.organization_id,
            roles=self.roles,
            organization_roles=self.organization_roles,
            scopes=self.scopes,
            locale=self.locale,
            timezone=self.timezone,
        )

    def to_core_user_context(self) -> dict[str, object]:
        """Format compatible avec `core/types` UserContext TypeScript."""
        permissions = list({*self.roles, *self.organization_roles, *self.scopes})
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "locale": self.locale,
            "timezone": self.timezone,
            "roles": self.roles,
            "permissions": permissions,
        }

    def to_metadata(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "application_id": self.application_id,
            "organization_id": self.organization_id,
            "organization_roles": self.organization_roles,
            "scopes": self.scopes,
        }
