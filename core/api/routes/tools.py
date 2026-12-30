"""Routes /tools — registre des outils (Tool Registry)."""

import hashlib
import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from core.api.dependencies import UserDep
from core.api.schemas import ToolDefinitionSchema, ToolInvokeRequest, ToolRegistrationRequest
from core.api.services.mappers import tool_definition_to_schema
from core.tasks.runtime import IdempotencyConflictError
from core.types.common import ToolDefinition

router = APIRouter()


def _load_tools_from_request(request: Request) -> list[ToolDefinitionSchema]:
    tess = request.app.state.tess
    registry = getattr(tess, "tool_registry", None)
    if registry is None:
        from core.registry.tool_registry import get_tool_registry

        registry = get_tool_registry()
    return [tool_definition_to_schema(t) for t in registry.list()]


@router.get("", response_model=list[ToolDefinitionSchema])
async def list_tools(request: Request, _user: UserDep) -> list[ToolDefinitionSchema]:
    return _load_tools_from_request(request)


@router.post("/register", response_model=ToolDefinitionSchema, status_code=201)
async def register_tool(
    body: ToolRegistrationRequest,
    request: Request,
    user: UserDep,
) -> ToolDefinitionSchema:
    """Enregistre un contrat local; aucun appel externe n'est déclenché."""
    if "*" not in user.permissions and "tools:register" not in user.permissions and "admin:*" not in user.permissions:
        raise HTTPException(status_code=403, detail="Permission tools:register requise")

    registry = getattr(request.app.state.tess, "tool_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="Tool Registry indisponible")
    try:
        registry.register(
            ToolDefinition(
                tool_id=body.tool_id,
                name=body.name,
                description=body.description,
                agent_ids=body.agent_ids,
                permissions=body.permissions,
                risk_level=body.risk_level,
                confirmation_required=body.confirmation_required,
                input_schema=body.input_schema,
                output_schema=body.output_schema,
                effects=body.effects,
                error_codes=body.error_codes,
                result_states=body.result_states,
                timeout_ms=body.timeout_ms,
                verification_required=body.verification_required,
                idempotency_supported=body.idempotency_supported,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return tool_definition_to_schema(registry.get(body.tool_id))


@router.get("/runtime")
async def tool_runtime_capacity(request: Request, _user: UserDep) -> dict:
    """Expose bounded worker capacity without exposing task payloads."""
    runtime = getattr(request.app.state, "tool_invocation_runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="Task runtime indisponible")
    return await runtime.capacity()


@router.post("/{tool_id}/invoke")
async def invoke_tool(
    tool_id: str,
    body: ToolInvokeRequest,
    request: Request,
    user: UserDep,
) -> dict:
    """Exécute un tool via TESS Connect, avec les permissions de l'appelant."""
    registry = getattr(request.app.state.tess, "tool_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="Tool Registry indisponible")
    correlation_id = request.headers.get("X-Correlation-Id", "").strip()
    if not correlation_id or len(correlation_id) > 128:
        correlation_id = f"corr_{uuid4().hex}"
    idempotency_key = request.headers.get("X-Idempotency-Key", "").strip()
    if len(idempotency_key) > 255:
        raise HTTPException(status_code=400, detail="X-Idempotency-Key trop longue")
    definition = registry.get(tool_id)
    retry_safe = bool(definition and definition.idempotency_supported)
    input_hash = hashlib.sha256(
        json.dumps(
            {
                "user_id": user.user_id,
                "session_id": user.session_id,
                "tool_id": tool_id,
                "agent_id": body.agent_id,
                "params": body.params,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    async def execute() -> dict:
        return await registry.execute_async(
            tool_id,
            user.user_id,
            body.params,
            agent_id=body.agent_id,
            permissions=user.permissions,
            confirmed=body.confirmed,
            execution_context={
                "correlation_id": correlation_id,
                # The session comes from authenticated server context, never
                # from tool parameters controlled by the caller.
                "session_id": user.session_id,
                "idempotency_key": idempotency_key or None,
            },
            connect_service=getattr(request.app.state.tess, "connect", None),
        )

    try:
        if idempotency_key:
            runtime = request.app.state.tool_invocation_runtime

            async def run_once() -> dict:
                return await execute()

            record = await runtime.run(
                f"tool:{tool_id}",
                f"{user.user_id}:{tool_id}:{idempotency_key}",
                run_once,
                max_attempts=3 if retry_safe else 1,
                retry_safe=retry_safe,
                input_hash=input_hash,
            )
            if record.result is None:
                raise RuntimeError(record.error or "Échec d'exécution du tool")
            result = record.result
        else:
            result = await execute()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"tool_id": tool_id, "result": result, "idempotent": bool(idempotency_key)}


@router.get("/{tool_id}", response_model=ToolDefinitionSchema)
async def get_tool(tool_id: str, request: Request, _user: UserDep) -> ToolDefinitionSchema:
    tools = _load_tools_from_request(request)
    tool = next((t for t in tools if t.tool_id == tool_id), None)
    if tool is None:
        raise HTTPException(status_code=404, detail="Outil introuvable")
    return tool
