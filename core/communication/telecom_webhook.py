"""Adaptateur sortant TESS vers un webhook télécom configuré par l'opérateur."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from core.cases.service import CaseService

logger = logging.getLogger(__name__)


class TelecomWebhookTool:
    """Exécute un appel/SMS/push après les contrôles du Tool Registry.

    Le webhook doit retourner ``accepted: true`` et une référence propre à
    l'opération. Cette preuve signifie que le fournisseur a accepté la demande,
    jamais que le destinataire a répondu ou que l'appel est terminé.
    """

    _OPERATIONS = {
        "make_call": ("initiate_call", "call_id"),
        "send_sms": ("send_sms", "message_id"),
        "push_notification": ("push_notification", "delivery_id"),
        "send_notification": ("push_notification", "delivery_id"),
    }

    def __init__(
        self,
        endpoint: str | None,
        api_key: str | None = None,
        *,
        production: bool = True,
        mode: str | None = None,
        case_service: CaseService | None = None,
        client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self.endpoint = (endpoint or "").strip()
        self.api_key = api_key
        self.production = production
        self.mode = mode or ("PRODUCTION" if production else "SANDBOX")
        self.case_service = case_service
        self.client_factory = client_factory
        if self.endpoint:
            parsed = urlparse(self.endpoint)
            local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
            if not parsed.netloc or (parsed.scheme != "https" and not (not production and local_http)):
                raise ValueError("Le webhook télécom exige une URL HTTPS")

    async def __call__(
        self,
        user_id: str,
        params: dict[str, Any],
        context: dict[str, Any],
        *,
        tool_id: str,
    ) -> dict[str, Any]:
        operation_spec = self._OPERATIONS.get(tool_id)
        if operation_spec is None:
            return self._result("FAILED", verified=False, error="UNSUPPORTED_TOOL")
        operation, reference_field = operation_spec
        if self.mode not in {"SANDBOX", "PRODUCTION"}:
            return await self._finish(
                user_id, tool_id, context,
                self._result(
                    "UNAVAILABLE", verified=False, error="TELECOM_DISABLED_IN_MOCK_MODE",
                    data={"status": "NOT_EXECUTED"},
                ),
            )
        if not self.endpoint:
            return await self._finish(
                user_id, tool_id, context,
                self._result(
                    "UNAVAILABLE", verified=False, error="TELECOM_PROVIDER_NOT_CONFIGURED",
                    data={"status": "NOT_EXECUTED"},
                ),
            )
        error = self._validate_params(tool_id, params)
        if error:
            return await self._finish(
                user_id, tool_id, context,
                self._result("FAILED", verified=False, error=error),
            )
        request_params = dict(params)
        if tool_id in {"push_notification", "send_notification"}:
            request_params.setdefault("recipient", user_id)

        idempotency_key = self._idempotency_key(user_id, tool_id, request_params, context)
        headers = {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotency_key,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "type": "TESS_TELECOM_ACTION",
            "tool_id": tool_id,
            "idempotency_key": idempotency_key,
            "case_id": context.get("case_id"),
            "correlation_id": context.get("correlation_id"),
            "request": request_params,
        }
        try:
            async with self.client_factory(timeout=15.0) as client:
                response = await client.post(self.endpoint, json=payload, headers=headers)
            result = response.json()
            reference = result.get(reference_field) if isinstance(result, dict) else None
            if (
                not 200 <= response.status_code < 300
                or not isinstance(result, dict)
                or result.get("accepted") is not True
                or not reference
            ):
                return await self._finish(
                    user_id, tool_id, context,
                    self._result(
                        "OUTCOME_UNKNOWN", verified=False, error="PROVIDER_RESULT_UNVERIFIED",
                        data={"status": "OUTCOME_UNKNOWN"},
                    ),
                )
            return await self._finish(
                user_id, tool_id, context,
                self._result(
                    "SUCCESS", verified=True,
                    data={
                        "status": "ACCEPTED_BY_PROVIDER",
                        "provider_reference": str(reference)[:256],
                        "operation": operation,
                    },
                ),
            )
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            return await self._finish(
                user_id, tool_id, context,
                self._result(
                    "OUTCOME_UNKNOWN", verified=False, error="PROVIDER_RESULT_UNVERIFIED",
                    data={"status": "OUTCOME_UNKNOWN"},
                ),
            )

    async def _finish(
        self,
        user_id: str,
        tool_id: str,
        context: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, Any]:
        """Persist a minimal, user-owned communication receipt in its case."""
        case_id = context.get("case_id")
        if self.case_service is None or not isinstance(case_id, str) or not case_id:
            return result
        case = await self.case_service.get(case_id, user_id)
        if case is None:
            return result
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        communication = {
            "tool_id": tool_id,
            "status": str(data.get("status") or result.get("status") or "UNKNOWN"),
            "provider_reference": str(data["provider_reference"])[:256]
            if data.get("provider_reference") else None,
            "correlation_id": str(context.get("correlation_id") or "")[:128],
        }
        try:
            await self.case_service.create_or_update(
                user_id=user_id,
                session_id=case.session_id,
                values={"communications": [*case.communications, communication]},
                existing=case,
                event={
                    "type": "COMMUNICATION_RESULT",
                    "tool_id": tool_id,
                    "status": communication["status"],
                },
            )
        except Exception:
            # A provider receipt stays available to the caller; logging never
            # upgrades or downgrades the external operation's known outcome.
            logger.exception("Enregistrement communication échoué case_id=%s", case_id)
        return result

    @staticmethod
    def _validate_params(tool_id: str, params: dict[str, Any]) -> str | None:
        required = {
            "make_call": ("destination", "purpose"),
            "send_sms": ("to", "body"),
            "push_notification": ("title", "body"),
            "send_notification": ("title", "body"),
        }[tool_id]
        if any(not isinstance(params.get(key), str) or not params[key].strip() for key in required):
            return "REQUIRED_TELECOM_PARAMETER_MISSING"
        return None

    @staticmethod
    def _idempotency_key(
        user_id: str,
        tool_id: str,
        params: dict[str, Any],
        context: dict[str, Any],
    ) -> str:
        supplied = context.get("idempotency_key")
        if isinstance(supplied, str) and supplied.strip():
            seed = f"{user_id}:{tool_id}:{supplied.strip()}"
        else:
            correlation_id = context.get("correlation_id")
            if isinstance(correlation_id, str) and correlation_id.strip():
                seed = correlation_id.strip()
            else:
                canonical = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                seed = f"{user_id}:{tool_id}:{canonical}"
        return "tess_telecom_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()

    def _result(
        self,
        status: str,
        *,
        verified: bool,
        data: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        return {
            "connector_id": "telecom",
            "provider_id": "configured_telecom_webhook",
            "provider_role": "primary",
            "mode": self.mode,
            "status": status,
            "verified": verified,
            "operation": "telecom_action",
            "data": data or {},
            "error_code": error,
        }


__all__ = ["TelecomWebhookTool"]
