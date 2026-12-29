"""Routes API Identity — /api/v1/auth, sessions, devices, organizations, oauth."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from core.config import get_settings as get_tess_settings
from core.identity.config import local_password_auth_allowed

from .dependencies import ActiveSession, CurrentUserId, DbSession, IdentityContext
from .mappers import to_device_response
from .schemas import (
    ConnectedAccountCreateRequest,
    ConnectedAccountDisconnectRequest,
    ConnectedAccountResponse,
    ConsentGrantRequest,
    ConsentResponse,
    ConsentRevokeRequest,
    DeviceRegisterRequest,
    DeviceResponse,
    HealthResponse,
    IdentityContextResponse,
    LoginRequest,
    LogoutRequest,
    MembershipAddRequest,
    MembershipResponse,
    OAuthAuthorizeRequest,
    OAuthAuthorizeResponse,
    OAuthClientRegisterRequest,
    OAuthClientResponse,
    OAuthScopesResponse,
    OAuthTokenRequest,
    OrganizationCreateRequest,
    OrganizationResponse,
    RefreshRequest,
    RegisterRequest,
    SessionResponse,
    TokenResponse,
    UserResponse,
)
from .services import (
    AuthService,
    ConnectedAccountService,
    ConsentService,
    DeviceService,
    OAuthService,
    OrganizationService,
    SessionService,
)

router = APIRouter(prefix="/api/v1", tags=["identity"])


def _ensure_local_auth_enabled() -> None:
    """Permit local passwords only for isolated development/test environments."""
    settings = get_tess_settings()
    if not local_password_auth_allowed(
        environment=settings.platform.env,
        oidc_client_id=settings.identity.oidc_client_id,
    ):
        raise HTTPException(
            status_code=(
                status.HTTP_501_NOT_IMPLEMENTED
                if settings.identity.oidc_client_id
                else status.HTTP_503_SERVICE_UNAVAILABLE
            ),
            detail=(
                "L'authentification est centralisée par B-ID pour ce déploiement."
                if settings.identity.oidc_client_id
                else "B-ID doit être configuré avant d'activer l'authentification dans cet environnement."
            ),
        )


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return None


# --- Health ---


@router.get("/identity/health", response_model=HealthResponse)
async def identity_health() -> HealthResponse:
    return HealthResponse()


# --- Auth ---


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, request: Request, db: DbSession) -> TokenResponse:
    _ensure_local_auth_enabled()
    return await AuthService(db).register(payload, ip_address=_client_ip(request))


@router.post("/auth/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, db: DbSession) -> TokenResponse:
    _ensure_local_auth_enabled()
    return await AuthService(db).login(payload, ip_address=_client_ip(request))


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, db: DbSession) -> TokenResponse:
    _ensure_local_auth_enabled()
    return await AuthService(db).refresh(payload.refresh_token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def logout(
    payload: LogoutRequest,
    user_id: CurrentUserId,
    session: ActiveSession,
    db: DbSession,
) -> Response:
    _ensure_local_auth_enabled()
    await AuthService(db).logout(
        user_id=user_id,
        session_id=str(session.id),
        refresh_token=payload.refresh_token,
        all_sessions=payload.all_sessions,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me", response_model=UserResponse)
async def get_me(user_id: CurrentUserId, db: DbSession) -> UserResponse:
    return await AuthService(db).get_current_user(user_id)


# --- Identity Context ---


@router.get("/identity/context", response_model=IdentityContextResponse)
async def get_context(ctx: IdentityContext) -> IdentityContextResponse:
    return ctx.to_response()


# --- Sessions ---


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(user_id: CurrentUserId, db: DbSession) -> list[SessionResponse]:
    return await SessionService(db).list_active_sessions(user_id)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_session(session_id: str, user_id: CurrentUserId, db: DbSession) -> Response:
    revoked = await SessionService(db).revoke_session(session_id, user_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="Session introuvable.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Devices ---


@router.post("/devices/register", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def register_device(
    payload: DeviceRegisterRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> DeviceResponse:
    device = await DeviceService(db).register_device(user_id, payload)
    return to_device_response(device)


@router.get("/devices", response_model=list[DeviceResponse])
async def list_devices(user_id: CurrentUserId, db: DbSession) -> list[DeviceResponse]:
    return await DeviceService(db).list_devices(user_id)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_device(device_id: str, user_id: CurrentUserId, db: DbSession) -> Response:
    revoked = await DeviceService(db).revoke_device(user_id, device_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="Appareil introuvable.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Consents ---


@router.post("/consents", response_model=ConsentResponse, status_code=status.HTTP_201_CREATED)
async def grant_consent(
    payload: ConsentGrantRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> ConsentResponse:
    return await ConsentService(db).grant(user_id, payload)


@router.get("/consents", response_model=list[ConsentResponse])
async def list_consents(user_id: CurrentUserId, db: DbSession) -> list[ConsentResponse]:
    return await ConsentService(db).list_consents(user_id)


@router.post("/consents/revoke", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_consent(
    payload: ConsentRevokeRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> Response:
    revoked = await ConsentService(db).revoke(user_id, payload.consent_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="Consentement introuvable.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Connected Accounts ---


@router.post(
    "/connected-accounts",
    response_model=ConnectedAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
async def connect_account(
    payload: ConnectedAccountCreateRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> ConnectedAccountResponse:
    return await ConnectedAccountService(db).connect(user_id, payload)


@router.get("/connected-accounts", response_model=list[ConnectedAccountResponse])
async def list_connected_accounts(
    user_id: CurrentUserId,
    db: DbSession,
) -> list[ConnectedAccountResponse]:
    return await ConnectedAccountService(db).list_accounts(user_id)


@router.post("/connected-accounts/disconnect", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def disconnect_account(
    payload: ConnectedAccountDisconnectRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> Response:
    disconnected = await ConnectedAccountService(db).disconnect(user_id, payload.connected_account_id)
    if not disconnected:
        raise HTTPException(status_code=404, detail="Compte connecté introuvable.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Organizations ---


@router.post("/organizations", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_organization(payload: OrganizationCreateRequest, db: DbSession) -> OrganizationResponse:
    return await OrganizationService(db).create_organization(payload)


@router.post(
    "/organizations/{organization_id}/members",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_organization_member(
    organization_id: str,
    payload: MembershipAddRequest,
    db: DbSession,
) -> MembershipResponse:
    org = await OrganizationService(db).get_organization(organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organisation introuvable.")
    return await OrganizationService(db).add_member(organization_id, payload)


@router.get("/organizations/memberships", response_model=list[MembershipResponse])
async def list_my_memberships(user_id: CurrentUserId, db: DbSession) -> list[MembershipResponse]:
    return await OrganizationService(db).list_user_memberships(user_id)


# --- OAuth2 « Continuer avec TESS » ---


@router.get("/oauth/scopes", response_model=OAuthScopesResponse)
async def oauth_scopes(db: DbSession) -> OAuthScopesResponse:
    return OAuthService(db).list_scopes()


@router.post("/oauth/clients", response_model=OAuthClientResponse, status_code=status.HTTP_201_CREATED)
async def register_oauth_client(payload: OAuthClientRegisterRequest, db: DbSession) -> OAuthClientResponse:
    return await OAuthService(db).register_client(payload)


@router.post("/oauth/authorize", response_model=OAuthAuthorizeResponse)
async def oauth_authorize(
    payload: OAuthAuthorizeRequest,
    user_id: CurrentUserId,
    db: DbSession,
) -> OAuthAuthorizeResponse:
    if payload.response_type != "code":
        raise HTTPException(status_code=400, detail="Seul response_type=code est supporté.")
    return await OAuthService(db).authorize(
        user_id=user_id,
        client_id=payload.client_id,
        redirect_uri=payload.redirect_uri,
        scope=payload.scope,
        state=payload.state,
    )


@router.post("/oauth/token", response_model=TokenResponse)
async def oauth_token(payload: OAuthTokenRequest, db: DbSession) -> TokenResponse:
    return await OAuthService(db).exchange_token(payload)
