from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "sdk-python"))

from tess_sdk.cli import build_parser


def test_cli_exposes_contract_commands() -> None:
    parser = build_parser()
    chat = parser.parse_args(["chat", "message", "Bonjour"])
    assert chat.command == "chat"
    assert chat.message == "Bonjour"
    tool = parser.parse_args(["tools", "register", "--tool-id", "demo.x", "--name", "Demo"])
    assert tool.tools_command == "register"
    invoke = parser.parse_args(["tools", "invoke", "demo.x", "--confirmed"])
    assert invoke.tools_command == "invoke"
    assert invoke.confirmed is True
    oauth = parser.parse_args([
        "oauth", "start", "banking", "--provider", "demo",
        "--redirect-uri", "http://localhost/callback", "--code-challenge", "a" * 43,
    ])
    assert oauth.oauth_command == "start"
