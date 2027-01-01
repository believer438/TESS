"""Routes de conversation — frontière unique vers l'orchestrateur."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from core.api.dependencies import ChatUserDep, TraceDep
from core.api.schemas import ChatMessageRequest, ChatMessageResponse, ChatRequest
from core.intelligence.config import get_ai_settings
from core.security.input_safety import (
    detect_prompt_injection,
    detect_unsafe_system_command_request,
    sanitize_untrusted_text,
)
from core.intelligence.request_budget import request_budget
from core.intelligence.preprocessor import preprocess_text
from fastapi import HTTPException

router = APIRouter()
logger = logging.getLogger(__name__)


def _public_relevant_memory(value: object) -> list[dict[str, object]]:
    """Expose only verified, public evidence in the chat response.

    The orchestrator needs the complete evidence set internally, but the
    transport contract must not leak provider, model, registry or connector
    metadata to ordinary clients.
    """
    if not isinstance(value, list):
        return []
    safe_metadata_keys = {
        "knowledge_id",
        "category",
        "verification_status",
        "confidence",
        "citation",
        "visibility",
    }
    public: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content") or "").strip()
        metadata = item.get("metadata")
        if not content or not isinstance(metadata, dict):
            continue
        visibility = str(metadata.get("visibility") or "public").casefold()
        status = str(metadata.get("verification_status") or "").casefold()
        source_type = str(metadata.get("source_type") or "").casefold()
        knowledge_status = str(metadata.get("knowledge_status") or "").casefold()
        category = str(metadata.get("category") or "").casefold()
        if visibility not in {"public", ""} or status not in {"verified", "authoritative", "approved"}:
            continue
        if (
            source_type == "runtime_authoritative"
            or knowledge_status == "planned"
            or category in {"runtime", "agents", "tools", "workflows"}
        ):
            continue
        public.append({
            "content": content,
            "metadata": {
                key: metadata[key]
                for key in safe_metadata_keys
                if key in metadata
            },
        })
    return public


def _sanitize_guest_data(value: dict[str, object]) -> dict[str, object]:
    """Remove provider and routing internals from the guest response payload."""
    data = dict(value)
    # The full catalog is an internal orchestration input. The public reply
    # already contains the allowed human-readable capability summary.
    for key in (
        "capabilities",
        "capability_resolution",
        "ecosystem_resolution",
        "llm_budget",
        "routing",
        "timings_ms",
        "input_profile",
    ):
        data.pop(key, None)
    for key in ("intelligence",):
        section = data.get(key)
        if isinstance(section, dict):
            section = dict(section)
            for internal_key in ("provider", "model", "providers", "models", "llm_provider", "llm_model"):
                section.pop(internal_key, None)
            data[key] = section
    self_knowledge = data.get("self_knowledge")
    if isinstance(self_knowledge, dict):
        self_knowledge = dict(self_knowledge)
        available = self_knowledge.get("AVAILABLE_NOW")
        if isinstance(available, dict):
            available = dict(available)
            for internal_key in ("llm_provider", "llm_model"):
                available.pop(internal_key, None)
            self_knowledge["AVAILABLE_NOW"] = available
        self_knowledge.pop("CAPABILITIES", None)
        data["self_knowledge"] = self_knowledge
    return data


async def _process_message(
    body: ChatMessageRequest,
    user: ChatUserDep,
    trace: TraceDep,
    request: Request,
    progress_callback: Callable[[str], Awaitable[None]] | None = None,
    token_callback: Callable[[str], Awaitable[None]] | None = None,
) -> ChatMessageResponse:
    request_started = time.perf_counter()
    try:
        text = sanitize_untrusted_text(body.text)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if detect_prompt_injection(text):
        raise HTTPException(status_code=400, detail="Tentative de contournement des politiques détectée")
    if detect_unsafe_system_command_request(text):
        raise HTTPException(status_code=400, detail="L'exécution de commandes système arbitraires est refusée")
    input_profile = preprocess_text(text)
    session_id = body.session_id or user.session_id
    conversation_history: list[dict[str, str]] = []
    conversation_summary = ""
    context_started = time.perf_counter()
    conversations = getattr(request.app.state.tess, "conversations", None)
    # Le middleware peut reconstruire une identité de développement avec des
    # rôles par défaut ; l'identifiant guest reste alors la source fiable pour
    # le chat public. Une session authentifiée conserve toujours son token et
    # son identité réelle.
    is_guest = (
        "guest" in user.roles
        or user.user_id.startswith("guest_")
    )
    resolved_user = user.model_copy(update={"session_id": session_id})
    if is_guest:
        # Une session invitée est son propre espace de propriété. Le client
        # peut fournir un identifiant opaque dans le corps sans répéter
        # X-Session-Id ; on dérive toujours le même propriétaire afin que le
        # stockage ne change pas d'identité entre deux tours.
        resolved_user = resolved_user.model_copy(
            update={"user_id": f"guest_{session_id}"}
        )
    elif not is_guest and session_id.startswith("guest_") and conversations is not None:
        try:
            await conversations.claim_session(
                f"guest_{session_id}",
                resolved_user.user_id,
                session_id,
            )
        except (PermissionError, ValueError):
            logger.exception("Réclamation de l'historique invité refusée")
    # Le contexte récent est borné de façon uniforme. Le modèle décide si le
    # message est un suivi et peut demander davantage d'historique ; aucune
    # liste de salutations ne choisit le contexte transmis.
    fast_path = False
    if conversations is not None:
        try:
            conversation_history, conversation_summary = await conversations.context_for_user(
                resolved_user.user_id,
                session_id,
                recent_turns=4 if fast_path else 6,
                summary_chars=800 if fast_path else 1800,
                query=text,
            )
        except (PermissionError, ValueError):
            # Une conversation inaccessible ne doit jamais être réutilisée.
            conversation_history = []
            conversation_summary = ""
    context_ms = round((time.perf_counter() - context_started) * 1000, 2)
    orchestration_started = time.perf_counter()
    ai_settings = get_ai_settings()
    with request_budget(
        trace.request_id,
        max_model_calls=ai_settings.ai_request_max_calls,
        max_prompt_tokens=ai_settings.ai_request_max_prompt_tokens,
        max_completion_tokens=ai_settings.ai_request_max_completion_tokens,
        max_provider_tokens=ai_settings.ai_max_context_tokens,
    ) as llm_budget:
        result = await request.app.state.tess.orchestrator.process_message(
            text,
            resolved_user,
            trace,
            authorization=request.headers.get("Authorization"),
            request_context={
                "mode": body.mode,
                "analysis_mode": body.analysis_mode,
                "long_thinking": body.long_thinking,
                "alert_mode": body.alert_mode,
                "confirmed": body.confirmed and not is_guest,
                "guest_mode": is_guest,
                "conversation_history": conversation_history,
                "conversation_summary": conversation_summary,
                "progress_callback": progress_callback,
                "token_callback": token_callback,
                "input_profile": input_profile.as_dict(),
            },
        )
        llm_budget.mission_id = result.mission_id or None
        result.data["llm_budget"] = llm_budget.snapshot()
        result.data["fast_path"] = fast_path
        result.data["input_profile"] = input_profile.as_dict()
        budget_snapshot = result.data["llm_budget"]
        providers = budget_snapshot.get("providers") or []
        model_calls = int(budget_snapshot.get("model_calls") or 0)
        route_kind = (
            "fast_path"
            if fast_path and model_calls == 0
            else "deterministic_runtime"
            if not model_calls
            else "local_model"
            if any(provider == "ollama" for provider in providers)
            else "external_model"
        )
        result.data["routing"] = {
            "path": route_kind,
            "reason": (
                "short_context_candidate"
                if fast_path and model_calls
                else "casual_conversation"
                if fast_path
                else "runtime_catalog_or_rules"
                if route_kind == "deterministic_runtime"
                else "cognitive_generation_required"
            ),
            "models": budget_snapshot.get("models", []),
            "providers": providers,
        }
        result.data.setdefault("timings_ms", {})["orchestration"] = round(
            (time.perf_counter() - orchestration_started) * 1000, 2
        )
    if conversations is not None:
        persistence_started = time.perf_counter()
        try:
            await conversations.append_turn(
                user_id=resolved_user.user_id,
                session_id=result.session_id,
                role="user",
                content=text,
                mode=body.mode,
                title=text,
            )
            if result.reply.strip():
                await conversations.append_turn(
                    user_id=resolved_user.user_id,
                    session_id=result.session_id,
                    role="assistant",
                    content=result.reply,
                    mode=body.mode,
                )
        except Exception:
            # Conversation history must not make a valid assistant response fail.
            logger.exception("Conversation history append failed")
        persistence_ms = round((time.perf_counter() - persistence_started) * 1000, 2)
    else:
        persistence_ms = 0.0
    result.data.setdefault("timings_ms", {}).update({
        "context": context_ms,
        "persistence": persistence_ms,
        "total": round((time.perf_counter() - request_started) * 1000, 2),
    })
    monitoring = getattr(getattr(request.app.state, "tess", None), "monitoring", None)
    metrics_store = getattr(monitoring, "metrics_store", None)
    if metrics_store is not None:
        budget_snapshot = result.data.get("llm_budget", {})
        intelligence = result.data.get("intelligence", {})
        executions = result.data.get("execution_results", [])
        await metrics_store.record_llm_request({
            "request_id": trace.request_id,
            "mission_id": result.mission_id or None,
            "correlation_id": trace.correlation_id,
            "user_id": resolved_user.user_id,
            "intent": result.intent_domain,
            "agent": next(
                (item.get("agent_id") for item in executions if isinstance(item, dict) and item.get("agent_id")),
                None,
            ),
            "provider": (budget_snapshot.get("providers") or [intelligence.get("provider")])[0],
            "model": (budget_snapshot.get("models") or [None])[0],
            "input_tokens": budget_snapshot.get("estimated_prompt_tokens", 0),
            "reported_input_tokens": budget_snapshot.get("reported_prompt_tokens", 0),
            "output_tokens": budget_snapshot.get("completion_tokens", 0),
            "latency_ms": result.data["timings_ms"].get("total", 0),
            "tool_calls": len(executions),
            "status": "degraded" if intelligence.get("fallback") else "success",
            "estimated_cost": budget_snapshot.get("cost_usd", 0.0),
            "cost_complete": budget_snapshot.get("cost_complete", False),
            "fallback_used": bool(intelligence.get("fallback")),
            "model_calls": budget_snapshot.get("model_calls", 0),
            "fast_path": bool(result.data.get("fast_path")),
        })
    result.data["transport_status"] = (
        "degraded" if intelligence.get("fallback") else "completed"
    )
    # Keep the complete evidence in the internal orchestration/audit path, but
    # never serialize runtime internals through the public chat contract.
    if "relevant_memory" in result.data:
        result.data["relevant_memory"] = _public_relevant_memory(result.data["relevant_memory"])
    # Les callbacks de transport servent uniquement pendant le traitement;
    # ils ne doivent jamais être conservés dans le payload JSON retourné par
    # la route (notamment par le WebSocket qui renvoie le résultat complet).
    request_context_payload = result.data.get("request_context")
    if isinstance(request_context_payload, dict):
        request_context_payload = dict(request_context_payload)
        request_context_payload.pop("progress_callback", None)
        request_context_payload.pop("token_callback", None)
        result.data["request_context"] = request_context_payload
    if is_guest:
        result.data = _sanitize_guest_data(result.data)
    return result


@router.post("/message", response_model=ChatMessageResponse)
async def send_message(
    body: ChatMessageRequest,
    user: ChatUserDep,
    trace: TraceDep,
    request: Request,
) -> ChatMessageResponse:
    return await _process_message(body, user, trace, request)


@router.post("", response_model=ChatMessageResponse)
async def create_chat_message(
    body: ChatRequest,
    user: ChatUserDep,
    trace: TraceDep,
    request: Request,
) -> ChatMessageResponse:
    return await _process_message(
        ChatMessageRequest(
            text=body.message,
            session_id=body.session_id,
            mode=body.mode,
            analysis_mode=body.analysis_mode,
            long_thinking=body.long_thinking,
            alert_mode=body.alert_mode,
            confirmed=body.confirmed,
        ),
        user,
        trace,
        request,
    )


@router.post("/stream")
async def stream_chat_message(
    body: ChatRequest,
    user: ChatUserDep,
    trace: TraceDep,
    request: Request,
) -> StreamingResponse:
    """Flux SSE canonique : statuts contrôlés puis deltas de réponse validés.

    Les providers compatibles remontent des chunks réels; les providers sans
    streaming utilisent automatiquement un delta atomique de compatibilité.
    Aucun raisonnement privé n'est envoyé au frontend.
    """
    async def events():
        phase_titles = {
            "UNDERSTAND": ("Compréhension du contexte", "Le pipeline TESS prépare le contexte pour le LLM."),
            "CONTEXT": ("Contexte et mémoire", "Les faits, permissions et capacités disponibles sont assemblés."),
            "RISK": ("Évaluation des contraintes", "Les risques et les règles de sécurité sont vérifiés."),
            "VERIFY": ("Vérification des autorisations", "La policy décide ce qui peut réellement être exécuté."),
            "PLAN": ("Planification", "Le LLM propose une stratégie structurée, validée par TESS."),
            "ORCHESTRATE": ("Coordination", "Les agents et outils autorisés sont coordonnés."),
            "SUPERVISE": ("Vérification du résultat", "TESS contrôle les résultats réellement retournés."),
            "REPORT": ("Synthèse de la réponse", "Le LLM formule la réponse à partir de l’état vérifié."),
        }
        queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()

        async def progress(phase: str) -> None:
            await queue.put(("phase", phase))

        async def token(content: str) -> None:
            await queue.put(("token", content))

        body_for_processing = ChatMessageRequest(
            text=body.message,
            session_id=body.session_id,
            mode=body.mode,
            analysis_mode=body.analysis_mode,
            long_thinking=body.long_thinking,
            alert_mode=body.alert_mode,
            confirmed=body.confirmed,
        )
        task = asyncio.create_task(
            _process_message(
                body_for_processing,
                user,
                trace,
                request,
                progress_callback=progress,
                token_callback=token,
            )
        )
        yield f"data: {json.dumps({'type': 'status', 'status': 'processing'}, ensure_ascii=False)}\n\n"
        active_phase: str | None = None
        streamed_response = False

        def activity(phase: str, status: str, detail: str | None = None) -> str:
            title, default_detail = phase_titles.get(phase, (phase.title(), "Étape du pipeline TESS."))
            payload = {
                "type": "activity",
                "activity": {
                    "id": phase.lower(),
                    "title": title,
                    "status": status,
                    "detail": detail or default_detail,
                },
            }
            return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        # Do not manufacture a lifecycle step before the orchestrator has
        # classified the message. A greeting or ordinary question can finish
        # through the dialogue lane without any visible activity panel.
        while not task.done():
            try:
                event_type, event_value = await asyncio.wait_for(queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                # Keep the browser/proxy connection alive while the real LLM
                # or an integration is working. This is transport-level
                # liveness, not a fabricated reasoning step.
                yield ":keep-alive\n\n"
                continue
            if event_type == "token":
                streamed_response = True
                yield f"data: {json.dumps({'type': 'delta', 'delta': event_value}, ensure_ascii=False)}\n\n"
                continue
            phase = event_value
            if phase == active_phase:
                continue
            if active_phase:
                yield activity(active_phase, "completed")
            active_phase = phase
            yield activity(phase, "running")

        try:
            result = await task
        except Exception:
            logger.exception("Chat stream processing failed request_id=%s", trace.request_id)
            yield f"data: {json.dumps({'type': 'error', 'message': 'TESS n’a pas pu terminer ce traitement.'}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
            return

        while not queue.empty():
            event_type, event_value = await queue.get()
            if event_type == "token":
                streamed_response = True
                yield f"data: {json.dumps({'type': 'delta', 'delta': event_value}, ensure_ascii=False)}\n\n"
                continue
            phase = event_value
            if phase != active_phase:
                if active_phase:
                    yield activity(active_phase, "completed")
                active_phase = phase
                yield activity(phase, "running")
        if active_phase:
            yield activity(active_phase, "completed")

        for execution in (result.data or {}).get("execution_results", []):
            agent_id = execution.get("agent_id")
            if not agent_id:
                continue
            yield f"data: {json.dumps({'type': 'activity', 'activity': {'id': execution.get('task_id') or agent_id, 'title': f'Agent {agent_id}', 'detail': execution.get('error') or execution.get('status'), 'status': 'completed' if execution.get('success') else 'error', 'metadata': {'agent_id': agent_id, 'task_id': execution.get('task_id') or ''}}}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)
        if not streamed_response:
            yield f"data: {json.dumps({'type': 'delta', 'delta': result.reply}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'meta', 'session_id': result.session_id, 'mission_id': result.mission_id, 'mode': body.mode, 'alert_mode': body.alert_mode, 'analysis_mode': body.analysis_mode, 'long_thinking': body.long_thinking, 'llm_budget': (result.data or {}).get('llm_budget'), 'input_profile': (result.data or {}).get('input_profile'), 'timings_ms': (result.data or {}).get('timings_ms'), 'routing': (result.data or {}).get('routing'), 'fast_path': (result.data or {}).get('fast_path', False)}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'status', 'status': (result.data or {}).get('transport_status', 'completed')}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
