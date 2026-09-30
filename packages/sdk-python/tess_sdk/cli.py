from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .client import TessApiError, TessClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tess", description="CLI provider-neutral pour TESS")
    parser.add_argument("--base-url", default=os.getenv("TESS_BASE_URL", "http://127.0.0.1:8000/api/v1"))
    parser.add_argument("--api-key", default=os.getenv("TESS_API_KEY"), help=argparse.SUPPRESS)
    parser.add_argument("--access-token", default=os.getenv("TESS_ACCESS_TOKEN"), help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)

    chat_sub = commands.add_parser("chat", help="Envoyer un message").add_subparsers(dest="chat_command", required=True)
    chat_message = chat_sub.add_parser("message")
    chat_message.add_argument("message")
    chat_message.add_argument("--session-id")

    tools_sub = commands.add_parser("tools", help="Gérer les tools").add_subparsers(dest="tools_command", required=True)
    tools_sub.add_parser("list")
    register = tools_sub.add_parser("register")
    register.add_argument("--tool-id", required=True)
    register.add_argument("--name", required=True)
    register.add_argument("--permission", action="append", default=[])
    register.add_argument("--risk-level", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"], default="LOW")
    register.add_argument("--confirmation-required", action="store_true")
    invoke = tools_sub.add_parser("invoke")
    invoke.add_argument("tool_id")
    invoke.add_argument("--params-json", default="{}")
    invoke.add_argument("--agent-id")
    invoke.add_argument("--confirmed", action="store_true")

    oauth_start = commands.add_parser("oauth", help="Démarrer OAuth PKCE").add_subparsers(dest="oauth_command", required=True).add_parser("start")
    oauth_start.add_argument("service_id")
    oauth_start.add_argument("--provider", required=True)
    oauth_start.add_argument("--redirect-uri", required=True)
    oauth_start.add_argument("--code-challenge", required=True)
    oauth_start.add_argument("--scope", action="append", default=[])
    return parser


def _client(args: argparse.Namespace) -> TessClient:
    return TessClient(args.base_url, access_token=args.access_token, api_key=args.api_key)


def run(args: argparse.Namespace) -> Any:
    client = _client(args)
    if args.command == "chat" and args.chat_command == "message":
        return client.chat_create(args.message, args.session_id)
    if args.command == "tools" and args.tools_command == "list":
        return client.tools_list()
    if args.command == "tools" and args.tools_command == "register":
        return client.tools_register({
            "tool_id": args.tool_id, "name": args.name, "permissions": args.permission,
            "risk_level": args.risk_level, "confirmation_required": args.confirmation_required,
            "input_schema": {"type": "object"}, "output_schema": {"type": "object"},
        })
    if args.command == "tools" and args.tools_command == "invoke":
        params = json.loads(args.params_json)
        if not isinstance(params, dict):
            raise ValueError("--params-json doit être un objet JSON")
        return client.tools_invoke(
            args.tool_id,
            params,
            agent_id=args.agent_id,
            confirmed=args.confirmed,
        )
    if args.command == "oauth" and args.oauth_command == "start":
        return client.oauth_start(args.service_id, {
            "provider": args.provider, "redirect_uri": args.redirect_uri,
            "code_challenge": args.code_challenge, "scopes": args.scope,
        })
    raise ValueError("Commande TESS inconnue")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2))
    except TessApiError as exc:
        print(json.dumps({"error": str(exc), "status": exc.status}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
