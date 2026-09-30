"""Mappage ORM (core.database.models) → schémas API Identity."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from core.database.models.identity import (
    ConnectedAccount,
    Consent,
    Device,
    OAuthClient,
    Profile,
    Session,
    User,
)
from core.database.models.organizations import Membership, Organization, OrganizationRole

from .schemas import (
    ConnectedAccountResponse,
    ConsentResponse,
    DeviceResponse,
    MembershipResponse,
    OAuthClientResponse,
    OrganizationResponse,
    SessionResponse,
    UserProfileResponse,
    UserResponse,
)


def as_uuid(value: str | UUID) -> UUID:
    return value if isinstance(value, UUID) else UUID(value)


def as_str(value: UUID | str | None) -> str | None:
    if value is None:
        return None
    return str(value)


def is_session_active(session: Session) -> bool:
    return session.revoked_at is None and session.expires_at > datetime.now(UTC)


def user_status(user: User) -> str:
    return "ACTIVE" if user.is_active else "SUSPENDED"


def organization_status(org: Organization) -> str:
    return "ACTIVE" if org.is_active else "SUSPENDED"


def consent_status(consent: Consent) -> str:
    if consent.revoked_at is not None or not consent.granted:
        return "REVOKED"
    if consent.expires_at and consent.expires_at < datetime.now(UTC):
        return "EXPIRED"
    return "GRANTED"


def connected_account_status(account: ConnectedAccount) -> str:
    if account.expires_at and account.expires_at < datetime.now(UTC):
        return "DISCONNECTED"
    return "CONNECTED"


def to_user_profile_response(profile: Profile, user: User) -> UserProfileResponse:
    return UserProfileResponse(
        profile_id=as_str(profile.id) or "",
        display_name=profile.display_name,
        given_name=None,
        family_name=None,
        avatar_url=profile.avatar_url,
        locale=user.locale,
        timezone=user.timezone,
        phone=user.phone,
    )


def to_user_response(user: User, profile: Profile | None = None) -> UserResponse:
    return UserResponse(
        user_id=as_str(user.id) or "",
        email=user.email or "",
        email_verified=user.is_verified,
        status=user_status(user),
        profile=to_user_profile_response(profile, user) if profile else None,
    )


def to_device_response(device: Device) -> DeviceResponse:
    return DeviceResponse(
        device_id=as_str(device.id) or "",
        device_type=device.device_type,
        device_name=None,
        platform=device.platform,
        status="ACTIVE",
        last_seen_at=device.last_seen_at,
    )


def to_session_response(session: Session) -> SessionResponse:
    return SessionResponse(
        session_id=as_str(session.id) or "",
        device_id=None,
        application_id=None,
        status="ACTIVE" if is_session_active(session) else "REVOKED",
        ip_address=session.ip_address,
        expires_at=session.expires_at,
        last_activity_at=session.updated_at,
        created_at=session.created_at,
    )


def to_consent_response(consent: Consent) -> ConsentResponse:
    metadata = consent.metadata_ or {}
    expires_at = consent.expires_at if hasattr(consent, "expires_at") else None
    if expires_at is None and metadata.get("expires_at"):
        try:
            expires_at = datetime.fromisoformat(str(metadata["expires_at"]))
        except ValueError:
            expires_at = None
    return ConsentResponse(
        consent_id=as_str(consent.id) or "",
        consent_type=consent.consent_type,
        scope=str(metadata.get("scope", "")),
        purpose=metadata.get("purpose"),
        status=consent_status(consent),
        granted_at=consent.granted_at or consent.created_at,
        expires_at=expires_at,
    )


def to_connected_account_response(account: ConnectedAccount) -> ConnectedAccountResponse:
    return ConnectedAccountResponse(
        connected_account_id=as_str(account.id) or "",
        provider=account.provider,
        external_account_id=account.provider_account_id,
        display_name=None,
        scopes=list(account.scopes or []),
        credential_reference=account.access_token_ref,
        status=connected_account_status(account),
        connected_at=account.created_at,
    )


def to_organization_response(org: Organization) -> OrganizationResponse:
    return OrganizationResponse(
        organization_id=as_str(org.id) or "",
        organization_type=org.org_type,
        name=org.name,
        slug=org.slug,
        status=organization_status(org),
    )


def to_membership_response(
    membership: Membership,
    role: OrganizationRole | None = None,
) -> MembershipResponse:
    roles = [role.slug] if role else []
    return MembershipResponse(
        membership_id=as_str(membership.id) or "",
        organization_id=as_str(membership.organization_id) or "",
        user_id=as_str(membership.user_id) or "",
        status=membership.status.upper(),
        roles=roles,
    )


def to_oauth_client_response(client: OAuthClient, client_secret: str | None = None) -> OAuthClientResponse:
    response = OAuthClientResponse(
        client_id=as_str(client.id) or "",
        name=client.name,
        redirect_uris=list(client.redirect_uris or []),
        allowed_scopes=list(client.allowed_scopes or []),
        is_confidential=client.is_confidential,
        status="ACTIVE" if client.is_active else "SUSPENDED",
        client_secret=client_secret,
    )
    return response
