"""Réexport des modèles ORM — source unique : ``core.database.models``."""

from core.database.models.identity import (
    ConnectedAccount,
    Consent,
    Device,
    OAuthAuthorizationCode,
    OAuthClient,
    Profile,
    Session,
    User,
)
from core.database.models.organizations import Membership, Organization, OrganizationRole

# Alias historique utilisé par certains services.
UserProfile = Profile

__all__ = [
    "ConnectedAccount",
    "Consent",
    "Device",
    "Membership",
    "OAuthAuthorizationCode",
    "OAuthClient",
    "Organization",
    "OrganizationRole",
    "Profile",
    "Session",
    "User",
    "UserProfile",
]
