"""TESS Connect — gestion des services connectés par utilisateur.

Pattern : TESS orchestre les services externes ; il ne les remplace pas.
L'utilisateur voit l'état de chaque connexion (Connected, Disconnected, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import secrets
from time import time
from typing import Any
from urllib.parse import urlencode, urlparse

from connectors.base import IntegrationMode
from connectors.registry import get_connector_registry
from core.config.settings import PlatformSettings, get_settings


class ServiceConnectionStatus(str, Enum):
    """État d'une connexion service ↔ utilisateur."""

    CONNECTED = "Connected"
    DISCONNECTED = "Disconnected"
    LIMITED = "Limited"
    REQUIRES_AUTH = "Requires authentication"


# Catalogue des services connectables (aligné connectors/registry.json)
_CONNECTABLE_SERVICES: dict[str, dict[str, Any]] = {
    "banking": {"label": "Banque", "connector_id": "banking", "auth": "delegated_provider_auth"},
    "university": {"label": "Université", "connector_id": "university", "auth": "institutional_delegation"},
    "ecommerce": {"label": "E-commerce", "connector_id": "ecommerce", "auth": "provider_oauth_or_api"},
    "smart_home": {"label": "Maison", "connector_id": "smart_home", "auth": "device_delegation"},
    "hospital": {"label": "Hôpital", "connector_id": "hospital", "auth": "institutional_delegation"},
    "telecom": {"label": "Télécom", "connector_id": "telecom", "auth": "provider_specific"},
    "messaging": {"label": "Messagerie", "connector_id": "messaging", "auth": "provider_oauth_or_api"},
    "maps": {"label": "Cartes", "connector_id": "maps", "auth": "none"},
    "emergency": {"label": "Urgences", "connector_id": "emergency", "auth": "institutional_delegation"},
    "government": {"label": "Administration", "connector_id": "government", "auth": "institutional_delegation"},
}


@dataclass
class ConnectedService:
    """Représentation d'un service lié à un compte utilisateur."""

    service_id: str
    label: str
    connector_id: str
    status: ServiceConnectionStatus
    mode: IntegrationMode = IntegrationMode.MOCK
    scopes: list[str] = field(default_factory=list)
    connected_at: str | None = None
    last_sync_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "service_id": self.service_id,
            "label": self.label,
            "connector_id": self.connector_id,
            "status": self.status.value,
            "mode": self.mode.value,
            "scopes": self.scopes,
            "connected_at": self.connected_at,
            "last_sync_at": self.last_sync_at,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class PendingOAuthState:
    """État PKCE court, non sensible et à usage unique."""

    state: str
    user_id: str
    service_id: str
    provider: str
    redirect_uri: str
    code_challenge: str
    scopes: tuple[str, ...]
    expires_at: float


class ConnectService:
    """Service TESS Connect — état des connexions par utilisateur."""

    def __init__(self, platform_settings: PlatformSettings | None = None) -> None:
        # user_id → service_id → ConnectedService
        self._connections: dict[str, dict[str, ConnectedService]] = {}
        self._oauth_states: dict[str, PendingOAuthState] = {}
        self._platform_settings = platform_settings or get_settings().platform

    @property
    def _production_fail_closed(self) -> bool:
        """Refuse toute exécution simulée dans le runtime de production."""
        return (
            str(self._platform_settings.external_mode).upper() == "PRODUCTION"
            and not self._platform_settings.allow_mock_connectors
        )

    def list_available_services(self) -> list[dict[str, Any]]:
        """Catalogue des services connectables."""
        return [
            {"service_id": sid, **meta}
            for sid, meta in _CONNECTABLE_SERVICES.items()
        ]

    def list_user_services(self, user_id: str) -> list[ConnectedService]:
        """Services connectés (ou en attente) pour un utilisateur."""
        user_connections = self._connections.get(user_id, {})
        if user_connections:
            return list(user_connections.values())

        # Sans intégration réelle, aucun service ne doit apparaître connecté.
        # Les fixtures de tests peuvent explicitement autoriser les connecteurs mock.
        defaults: list[ConnectedService] = []
        for service_id, meta in _CONNECTABLE_SERVICES.items():
            if not self._production_fail_closed and (
                service_id == "maps" or meta.get("auth") == "none"
            ):
                status = ServiceConnectionStatus.CONNECTED
            else:
                status = ServiceConnectionStatus.DISCONNECTED
            defaults.append(
                ConnectedService(
                    service_id=service_id,
                    label=meta["label"],
                    connector_id=meta["connector_id"],
                    status=status,
                    mode=(IntegrationMode.PRODUCTION if self._production_fail_closed else IntegrationMode.MOCK),
                    metadata=(
                        {"availability": "real_connector_required"}
                        if self._production_fail_closed
                        else {}
                    ),
                )
            )
        return defaults

    def get_service(self, user_id: str, service_id: str) -> ConnectedService | None:
        services = {s.service_id: s for s in self.list_user_services(user_id)}
        return services.get(service_id)

    def connect(
        self,
        user_id: str,
        service_id: str,
        *,
        scopes: list[str] | None = None,
        auth_token_ref: str | None = None,
    ) -> ConnectedService:
        """Initie une connexion réelle, ou expose explicitement son indisponibilité."""
        meta = _CONNECTABLE_SERVICES.get(service_id)
        if meta is None:
            raise KeyError(f"Service inconnu : {service_id}")

        if self._production_fail_closed:
            service = ConnectedService(
                service_id=service_id,
                label=meta["label"],
                connector_id=meta["connector_id"],
                status=ServiceConnectionStatus.DISCONNECTED,
                mode=IntegrationMode.PRODUCTION,
                scopes=scopes or [],
                metadata={
                    "availability": "unavailable",
                    "reason": "real_connector_not_configured",
                },
            )
            self._connections.setdefault(user_id, {})[service_id] = service
            return service

        if meta.get("auth") not in ("none",) and auth_token_ref is None:
            service = ConnectedService(
                service_id=service_id,
                label=meta["label"],
                connector_id=meta["connector_id"],
                status=ServiceConnectionStatus.REQUIRES_AUTH,
                mode=IntegrationMode.MOCK,
                metadata={"auth_flow": meta["auth"]},
            )
        else:
            now = datetime.now(timezone.utc).isoformat()
            service = ConnectedService(
                service_id=service_id,
                label=meta["label"],
                connector_id=meta["connector_id"],
                status=ServiceConnectionStatus.CONNECTED,
                mode=IntegrationMode.MOCK,
                scopes=scopes or [],
                connected_at=now,
                last_sync_at=now,
                metadata={"auth_token_ref": auth_token_ref} if auth_token_ref else {},
            )

        self._connections.setdefault(user_id, {})[service_id] = service
        return service

    @staticmethod
    def _validate_redirect_uri(redirect_uri: str) -> None:
        parsed = urlparse(redirect_uri)
        is_local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
        if parsed.scheme != "https" and not is_local_http:
            raise ValueError("redirect_uri doit utiliser HTTPS ou localhost en développement")
        if not parsed.netloc:
            raise ValueError("redirect_uri invalide")

    def start_oauth(
        self,
        user_id: str,
        service_id: str,
        *,
        provider: str,
        redirect_uri: str,
        code_challenge: str,
        scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Prépare une autorisation OAuth uniquement quand un flux réel est configuré."""
        if service_id not in _CONNECTABLE_SERVICES:
            raise KeyError(f"Service inconnu : {service_id}")
        if self._production_fail_closed:
            raise RuntimeError("OAuth indisponible : aucun connecteur réel n'est configuré")
        self._validate_redirect_uri(redirect_uri)
        if not provider.strip():
            raise ValueError("provider requis")
        state = secrets.token_urlsafe(32)
        pending = PendingOAuthState(
            state=state,
            user_id=user_id,
            service_id=service_id,
            provider=provider,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            scopes=tuple(scopes or ()),
            expires_at=time() + 300,
        )
        self._oauth_states[state] = pending
        params = urlencode({
            "response_type": "code",
            "client_id": "tess-phase0",
            "redirect_uri": redirect_uri,
            "scope": " ".join(pending.scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        })
        return {
            "authorization_url": f"https://oauth.{provider}.invalid/authorize?{params}",
            "state": state,
            "expires_in": 300,
        }

    def complete_oauth(self, user_id: str, state: str, code: str) -> ConnectedService:
        pending = self._oauth_states.pop(state, None)
        if pending is None or pending.user_id != user_id:
            raise PermissionError("État OAuth invalide ou déjà utilisé")
        if pending.expires_at < time():
            raise PermissionError("État OAuth expiré")
        if not code or len(code) > 512:
            raise ValueError("Code OAuth invalide")
        return self.connect(
            user_id,
            pending.service_id,
            scopes=list(pending.scopes),
            auth_token_ref=f"oauth-ref:{pending.provider}:{state[:12]}",
        )

    def disconnect(self, user_id: str, service_id: str) -> ConnectedService:
        meta = _CONNECTABLE_SERVICES.get(service_id)
        if meta is None:
            raise KeyError(f"Service inconnu : {service_id}")

        service = ConnectedService(
            service_id=service_id,
            label=meta["label"],
            connector_id=meta["connector_id"],
            status=ServiceConnectionStatus.DISCONNECTED,
            mode=IntegrationMode.MOCK,
        )
        self._connections.setdefault(user_id, {})[service_id] = service
        return service

    def set_limited(self, user_id: str, service_id: str, reason: str) -> ConnectedService:
        """Marque un service en mode limité (ex. offline, quotas)."""
        existing = self.get_service(user_id, service_id)
        if existing is None:
            raise KeyError(f"Service non trouvé pour l'utilisateur : {service_id}")

        limited = ConnectedService(
            service_id=existing.service_id,
            label=existing.label,
            connector_id=existing.connector_id,
            status=ServiceConnectionStatus.LIMITED,
            mode=existing.mode,
            scopes=existing.scopes,
            connected_at=existing.connected_at,
            metadata={**existing.metadata, "limited_reason": reason},
        )
        self._connections.setdefault(user_id, {})[service_id] = limited
        return limited

    def execute_via_connector(
        self,
        user_id: str,
        service_id: str,
        operation: str,
        params: dict[str, Any] | None = None,
    ):
        """Exécute une opération via le connecteur si le service est connecté."""
        service = self.get_service(user_id, service_id)
        if service is None:
            raise KeyError(f"Service inconnu : {service_id}")

        if self._production_fail_closed:
            raise PermissionError(
                f"Connecteur réel indisponible pour {service_id}; aucune exécution simulée autorisée"
            )

        if service.status == ServiceConnectionStatus.DISCONNECTED:
            raise PermissionError(f"Service {service_id} déconnecté pour {user_id}")
        if service.status == ServiceConnectionStatus.REQUIRES_AUTH:
            raise PermissionError(f"Service {service_id} requiert une authentification")

        registry = get_connector_registry()
        connector = registry.get(service.connector_id)
        if connector is None:
            raise KeyError(f"Connecteur absent : {service.connector_id}")

        if service.status == ServiceConnectionStatus.LIMITED:
            params = {**(params or {}), "_limited_mode": True}

        return connector.execute(operation, params or {})


_CONNECT_SERVICE: ConnectService | None = None


def get_connect_service() -> ConnectService:
    global _CONNECT_SERVICE
    if _CONNECT_SERVICE is None:
        _CONNECT_SERVICE = ConnectService()
    return _CONNECT_SERVICE
