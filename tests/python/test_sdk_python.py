import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "sdk-python"))

from tess_sdk import TessClient, TessApiError


def test_python_sdk_uses_versioned_contract_and_bearer() -> None:
    calls = []

    def transport(url, method, headers, body):
        calls.append((url, method, headers, body))
        return 200, {}, b'{"reply":"ok","request_id":"req_1"}'

    client = TessClient("http://localhost:8000/api/v1", access_token="secret", transport=transport)
    response = client.chat_create("Bonjour")
    assert response["reply"] == "ok"
    assert calls[0][0].endswith("/chat")
    assert calls[0][2]["Authorization"] == "Bearer secret"


def test_python_sdk_surfaces_api_errors() -> None:
    def transport(url, method, headers, body):
        return 409, {}, b'{"detail":"duplicate"}'

    client = TessClient("http://localhost/api/v1", transport=transport)
    try:
        client.tools_register({"tool_id": "x", "name": "X"})
    except TessApiError as exc:
        assert exc.status == 409
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("TessApiError attendu")


def test_python_sdk_invokes_tool_with_explicit_confirmation() -> None:
    calls = []

    def transport(url, method, headers, body):
        calls.append((url, method, headers, body))
        return 200, {}, b'{"tool_id":"demo.lookup","result":{"mode":"MOCK"}}'

    client = TessClient("http://localhost/api/v1", api_key="portal.secret", transport=transport)
    response = client.tools_invoke(
        "demo.lookup", {"query": "goma"}, agent_id="demo-agent", confirmed=True
    )
    assert response["result"]["mode"] == "MOCK"
    assert calls[0][0].endswith("/tools/demo.lookup/invoke")
    assert json.loads(calls[0][3].decode())["confirmed"] is True
    assert calls[0][2]["X-API-Key"] == "portal.secret"
