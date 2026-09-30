"""Authentification — inscription, connexion, refresh, logout."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.database.models.identity import Profile, Session, User

from ..config import get_settings
from ..context import TessIdentityContext
from ..mappers import as_str, as_uuid, is_session_active, to_user_response
from ..schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from ..security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    refresh_token_expires_at,
    verify_password,
)
from .devices import DeviceService
from .organizations import OrganizationService

settings = get_settings()


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._devices = DeviceService(db)
        self._organizations = OrganizationService(db)

    async def register(self, payload: RegisterRequest, ip_address: str | None = None) -> TokenResponse:
        existing = await self._get_user_by_email(payload.email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "EMAIL_EXISTS", "message": "Un compte existe déjà avec cet email."},
            )

        user = User(
            email=payload.email.lower(),
            password_hash=hash_password(payload.password),
            is_active=True,
            locale=payload.locale,
            timezone=payload.timezone,
        )
        profile = Profile(
            user=user,
            display_name=payload.display_name or payload.email.split("@")[0],
        )
        self._db.add(user)
        self._db.add(profile)
        await self._db.flush()

        from ..schemas import DeviceRegisterRequest

        device = await self._devices.register_device(
            as_str(user.id) or "",
            DeviceRegisterRequest(
                device_type=payload.device_type,
                device_name=payload.device_name,
            ),
        )

        return await self._create_session_tokens(
            user=user,
            device_id=as_str(device.id),
            application_id=payload.application_id,
            ip_address=ip_address,
        )

    async def login(self, payload: LoginRequest, ip_address: str | None = None) -> TokenResponse:
        user = await self._get_user_by_email(payload.email)
        if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "INVALID_CREDENTIALS", "message": "Email ou mot de passe incorrect."},
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "ACCOUNT_INACTIVE", "message": "Compte inactif ou suspendu."},
            )

        from ..schemas import DeviceRegisterRequest

        device = await self._devices.register_device(
            as_str(user.id) or "",
            DeviceRegisterRequest(
                device_type=payload.device_type,
                device_name=payload.device_name,
                fingerprint=payload.device_fingerprint,
            ),
        )

        return await self._create_session_tokens(
            user=user,
            device_id=as_str(device.id),
            application_id=payload.application_id,
            ip_address=ip_address,
        )

    async def refresh(self, refresh_token: str) -> TokenResponse:
        token_hash = hash_token(refresh_token)
        result = await self._db.execute(
            select(Session)
            .where(Session.token_hash == token_hash)
            .options(selectinload(Session.user).selectinload(User.profile))
        )
        session = result.scalar_one_or_none()
        if not session or not is_session_active(session):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "INVALID_REFRESH", "message": "Refresh token invalide ou expiré."},
            )

        await self._db.flush()

        user = session.user
        org_roles: list[str] = []
        organization_id: str | None = None
        memberships = await self._organizations.list_user_memberships(as_str(user.id) or "")
        if memberships:
            organization_id = memberships[0].organization_id
            org_roles = memberships[0].roles

        access_token = create_access_token(
            user_id=as_str(user.id) or "",
            session_id=as_str(session.id) or "",
            organization_id=organization_id,
            roles=["user"],
            scopes=org_roles,
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
            session_id=as_str(session.id) or "",
            user_id=as_str(user.id) or "",
        )

    async def logout(
        self,
        user_id: str,
        session_id: str,
        refresh_token: str | None = None,
        all_sessions: bool = False,
    ) -> None:
        if all_sessions:
            from .sessions import SessionService

            await SessionService(self._db).revoke_all_sessions(user_id, except_session_id=session_id)
            return

        if refresh_token:
            token_hash = hash_token(refresh_token)
            result = await self._db.execute(
                select(Session).where(
                    Session.token_hash == token_hash,
                    Session.user_id == as_uuid(user_id),
                )
            )
            session = result.scalar_one_or_none()
            if session:
                session.revoked_at = datetime.now(UTC)
                await self._db.flush()
                return

        result = await self._db.execute(
            select(Session).where(
                Session.id == as_uuid(session_id),
                Session.user_id == as_uuid(user_id),
            )
        )
        session = result.scalar_one_or_none()
        if session:
            session.revoked_at = datetime.now(UTC)
            await self._db.flush()

    async def get_current_user(self, user_id: str) -> UserResponse:
        user = await self._get_user_with_profile(user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "USER_NOT_FOUND", "message": "Utilisateur introuvable."},
            )
        return to_user_response(user, user.profile)

    async def build_identity_context(
        self,
        user_id: str,
        session_id: str,
        device_id: str | None = None,
        application_id: str | None = None,
        organization_id: str | None = None,
    ) -> TessIdentityContext:
        user = await self._get_user_with_profile(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

        org_roles: list[str] = []
        if organization_id:
            org_roles = await self._organizations.get_membership_roles(user_id, organization_id)
        else:
            memberships = await self._organizations.list_user_memberships(user_id)
            if memberships:
                organization_id = memberships[0].organization_id
                org_roles = memberships[0].roles

        return TessIdentityContext(
            user_id=user_id,
            session_id=session_id,
            device_id=device_id,
            application_id=application_id,
            organization_id=organization_id,
            roles=["user"],
            organization_roles=org_roles,
            scopes=org_roles,
            locale=user.locale,
            timezone=user.timezone,
        )

    async def _create_session_tokens(
        self,
        *,
        user: User,
        device_id: str | None,
        application_id: str | None,
        ip_address: str | None,
    ) -> TokenResponse:
        refresh_token = generate_refresh_token()
        session = Session(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_token_expires_at(),
            ip_address=ip_address,
        )
        self._db.add(session)
        await self._db.flush()

        memberships = await self._organizations.list_user_memberships(as_str(user.id) or "")
        organization_id = memberships[0].organization_id if memberships else None
        org_roles = memberships[0].roles if memberships else []

        access_token = create_access_token(
            user_id=as_str(user.id) or "",
            session_id=as_str(session.id) or "",
            device_id=device_id,
            application_id=application_id,
            organization_id=organization_id,
            roles=["user"],
            scopes=org_roles,
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
            session_id=as_str(session.id) or "",
            user_id=as_str(user.id) or "",
            device_id=device_id,
        )

    async def _get_user_by_email(self, email: str) -> User | None:
        result = await self._db.execute(select(User).where(User.email == email.lower()))
        return result.scalar_one_or_none()

    async def _get_user_with_profile(self, user_id: str) -> User | None:
        result = await self._db.execute(
            select(User).where(User.id == as_uuid(user_id)).options(selectinload(User.profile))
        )
        return result.scalar_one_or_none()
