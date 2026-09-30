from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.request import Request, urlopen


class TessApiError(RuntimeError):
    def __init__(self, status: int, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.details = details


Transport = Callable[[str, str, Mapping[str, str], bytes | None], tuple[int, Mapping[str, str], bytes]]


def _default_transport(url: str, method: str, headers: Mapping[str, str], body: bytes | None):
    request = Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except Exception as exc:
        status = getattr(exc, "code", 502)
        payload = getattr(exc, "read", lambda: b"")()
        return int(status), {}, payload


@dataclass
class TessClient:
    base_url: str
    access_token: str | None = None
    api_key: str | None = None
    transport: Transport = _default_transport

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")

    def _request(self, path: str, method: str = "GET", body: Any = None) -> Any:
        headers = {"Accept": "application/json", "X-Request-Id": "sdk-python"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        encoded = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            encoded = json.dumps(body).encode("utf-8")
        status, response_headers, raw = self.transport(f"{self.base_url}{path}", method, headers, encoded)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {"raw": raw.decode("utf-8", errors="replace")}
        if not 200 <= status < 300:
            message = payload.get("detail", "Erreur API TESS") if isinstance(payload, dict) else "Erreur API TESS"
            raise TessApiError(status, str(message), payload)
        return payload

    def chat_create(self, message: str, session_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"message": message}
        if session_id:
            body["session_id"] = session_id
        return self._request("/chat", "POST", body)

    def tools_list(self) -> list[dict[str, Any]]:
        return self._request("/tools")

    def tools_register(self, tool: Mapping[str, Any]) -> dict[str, Any]:
        return self._request("/tools/register", "POST", dict(tool))

    def tools_invoke(
        self,
        tool_id: str,
        params: Mapping[str, Any] | None = None,
        *,
        agent_id: str | None = None,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        from urllib.parse import quote

        body: dict[str, Any] = {
            "params": dict(params or {}),
            "confirmed": confirmed,
        }
        if agent_id:
            body["agent_id"] = agent_id
        return self._request(f"/tools/{quote(tool_id, safe='')}/invoke", "POST", body)

    def oauth_start(self, service_id: str, request: Mapping[str, Any]) -> dict[str, Any]:
        from urllib.parse import quote

        return self._request(f"/connect/{quote(service_id, safe='')}/oauth/start", "POST", dict(request))
