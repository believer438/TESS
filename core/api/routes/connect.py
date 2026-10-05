"""Routes TESS Connect — état des services externes et exécution contrôlée."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from core.api.dependencies import UserDep
from core.api.schemas import (
    ConnectExecuteRequest,
    ConnectServiceRequest,
    ConnectedAccountSchema,
    ConnectedServiceSchema,
    ConnectableServiceSchema,
    OAuthConnectRequest,
    OAuthConnectResponse,
)
from core.api.services.mappers import connected_service_to_schema

router = APIRouter()


def _connect(request: Request):
    service = request.app.state.tess.connect
    if service is None:
        raise HTTPException(status_code=503, detail="TESS Connect indisponible")
    return service


@router.get("/available", response_model=list[ConnectableServiceSchema])
async def list_available_services(request: Request, _user: UserDep):
    return _connect(request).list_available_services()


@router.get("", response_model=list[ConnectedAccountSchema])
async def list_connected_accounts(
    user: UserDep, request: Request
) -> list[ConnectedAccountSchema]:
    return [
        connected_service_to_schema(item)
        for item in _connect(request).list_user_services(user.user_id)
    ]


@router.post("/{service_id}", response_model=ConnectedServiceSchema)
async def connect_service(
    service_id: str,
    body: ConnectServiceRequest,
    user: UserDep,
    request: Request,
) -> ConnectedServiceSchema:
    service = _connect(request).connect(
        user.user_id,
        service_id,
        scopes=body.scopes,
        auth_token_ref=body.auth_token_ref,
    )
    return ConnectedServiceSchema(
        service_id=service.service_id,
        label=service.label,
        connector_id=service.connector_id,
        status=service.status.value,
        mode=service.mode.value,
        scopes=service.scopes,
        connected_at=service.connected_at,
        last_sync_at=service.last_sync_at,
        metadata=service.metadata,
    )


@router.post("/{service_id}/oauth/start", response_model=OAuthConnectResponse)
async def start_oauth(
    service_id: str,
    body: OAuthConnectRequest,
    user: UserDep,
    request: Request,
) -> OAuthConnectResponse:
    try:
        result = _connect(request).start_oauth(
            user.user_id,
            service_id,
            provider=body.provider,
            redirect_uri=body.redirect_uri,
            code_challenge=body.code_challenge,
            scopes=body.scopes,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return OAuthConnectResponse(**result)


@router.get("/{service_id}/oauth/callback", response_model=ConnectedServiceSchema)
async def complete_oauth(
    service_id: str,
    user: UserDep,
    request: Request,
    state: str = Query(min_length=20, max_length=256),
    code: str = Query(min_length=1, max_length=512),
) -> ConnectedServiceSchema:
    # Le callback reste attaché à l'utilisateur authentifié en Phase 0 ; une
    # implémentation publique devra transporter la session via un cookie lié.
    try:
        service = _connect(request).complete_oauth(user.user_id, state, code)
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if service.service_id != service_id:
        raise HTTPException(status_code=400, detail="Service OAuth incohérent")
    return ConnectedServiceSchema(
        service_id=service.service_id,
        label=service.label,
        connector_id=service.connector_id,
        status=service.status.value,
        mode=service.mode.value,
        scopes=service.scopes,
        connected_at=service.connected_at,
        last_sync_at=service.last_sync_at,
        metadata=service.metadata,
    )


@router.delete("/{service_id}", response_model=ConnectedServiceSchema)
async def disconnect_service(
    service_id: str, user: UserDep, request: Request
) -> ConnectedServiceSchema:
    service = _connect(request).disconnect(user.user_id, service_id)
    return ConnectedServiceSchema(
        service_id=service.service_id,
        label=service.label,
        connector_id=service.connector_id,
        status=service.status.value,
        mode=service.mode.value,
        scopes=service.scopes,
        connected_at=service.connected_at,
        last_sync_at=service.last_sync_at,
        metadata=service.metadata,
    )


@router.post("/{service_id}/execute")
async def execute_service(
    service_id: str,
    body: ConnectExecuteRequest,
    user: UserDep,
    request: Request,
) -> dict:
    try:
        result = _connect(request).execute_via_connector(
            user.user_id, service_id, body.operation, body.params
        )
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"service_id": service_id, "operation": body.operation, "result": result}
