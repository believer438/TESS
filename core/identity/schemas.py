"""Schémas Pydantic — contrats API Identity."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str | None = None


# --- Auth ---


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    display_name: str | None = Field(default=None, max_length=255)
    locale: str = "fr-CD"
    timezone: str = "Africa/Lubumbashi"
    device_type: str = "web"
    device_name: str | None = None
    application_id: str | None = None

    @field_validator("password")
    @classmethod
    def password_must_fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Le mot de passe ne peut pas dépasser 72 octets")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)
    device_type: str = "web"
    device_name: str | None = None
    device_fingerprint: str | None = None
    application_id: str | None = None

    @field_validator("password")
    @classmethod
    def password_must_fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Le mot de passe ne peut pas dépasser 72 octets")
        return value


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    session_id: str
    user_id: str
    device_id: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str | None = None
    all_sessions: bool = False


# --- User / Profile ---


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    profile_id: str
    display_name: str | None
    given_name: str | None
    family_name: str | None
    avatar_url: str | None
    locale: str
    timezone: str
    phone: str | None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    email: EmailStr
    email_verified: bool
    status: str
    profile: UserProfileResponse | None = None


# --- Device ---


class DeviceRegisterRequest(BaseModel):
    device_type: str
    device_name: str | None = None
    platform: str | None = None
    fingerprint: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    device_type: str
    device_name: str | None
    platform: str | None
    status: str
    last_seen_at: datetime | None


# --- Session ---


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    device_id: str | None
    application_id: str | None
    status: str
    ip_address: str | None
    expires_at: datetime
    last_activity_at: datetime
    created_at: datetime


# --- Consent ---


class ConsentGrantRequest(BaseModel):
    consent_type: str
    scope: str
    purpose: str | None = None
    expires_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConsentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    consent_id: str
    consent_type: str
    scope: str
    purpose: str | None
    status: str
    granted_at: datetime
    expires_at: datetime | None


class ConsentRevokeRequest(BaseModel):
    consent_id: str


# --- Connected Accounts ---


class ConnectedAccountCreateRequest(BaseModel):
    provider: str
    external_account_id: str
    display_name: str | None = None
    scopes: list[str] = Field(default_factory=list)
    credential_reference: str | None = Field(
        default=None,
        description="Référence vers secret manager (ex. kms://vault/provider/user/token)",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConnectedAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    connected_account_id: str
    provider: str
    external_account_id: str
    display_name: str | None
    scopes: list[str]
    credential_reference: str | None
    status: str
    connected_at: datetime


class ConnectedAccountDisconnectRequest(BaseModel):
    connected_account_id: str


# --- Organizations ---


class OrganizationCreateRequest(BaseModel):
    organization_type: str
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = None
    location: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: str
    organization_type: str
    name: str
    slug: str | None
    status: str


class MembershipAddRequest(BaseModel):
    user_id: str
    roles: list[str] = Field(default_factory=lambda: ["member"])


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    membership_id: str
    organization_id: str
    user_id: str
    status: str
    roles: list[str]


# --- Identity Context ---


class IdentityContextResponse(BaseModel):
    """Contexte propagé au Core, Policy Engine et Orchestrator."""

    user_id: str
    session_id: str
    device_id: str | None = None
    application_id: str | None = None
    organization_id: str | None = None
    roles: list[str] = Field(default_factory=list)
    organization_roles: list[str] = Field(default_factory=list)
    scopes: list[str] = Field(default_factory=list)
    locale: str = "fr-CD"
    timezone: str = "Africa/Lubumbashi"


# --- OAuth2 « Continuer avec TESS » ---


class OAuthScopeInfo(BaseModel):
    scope: str
    description: str
    category: str


class OAuthScopesResponse(BaseModel):
    scopes: list[OAuthScopeInfo]


class OAuthAuthorizeRequest(BaseModel):
    client_id: str
    redirect_uri: str
    response_type: str = "code"
    scope: str = "openid profile"
    state: str | None = None


class OAuthAuthorizeResponse(BaseModel):
    authorization_code: str
    state: str | None = None
    expires_in: int


class OAuthTokenRequest(BaseModel):
    grant_type: str
    code: str | None = None
    redirect_uri: str | None = None
    client_id: str
    client_secret: str | None = None
    refresh_token: str | None = None
    scope: str | None = None


class OAuthClientRegisterRequest(BaseModel):
    name: str
    redirect_uris: list[str]
    allowed_scopes: list[str] = Field(default_factory=lambda: ["openid", "profile", "email"])
    is_confidential: bool = True


class OAuthClientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    client_id: str
    name: str
    redirect_uris: list[str]
    allowed_scopes: list[str]
    is_confidential: bool
    status: str
    client_secret: str | None = None


class HealthResponse(BaseModel):
    service: str = "identity"
    status: str = "ONLINE"
    version: str = "0.1.0"
