"""Local MCP-style JSON-RPC server bound to 127.0.0.1 with a bearer token.

Phase 1 tools: solus_status, solus_screenshot, solus_stop, solus_run_task.
run_task respects dry-run and confirmations (no answer = deny).
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import data_dir
from .redact import redact
from .session import Session

TOOLS = [
    {
        "name": "solus_status",
        "description": "Return Solus session status. Read-only.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "solus_screenshot",
        "description": "Capture the screen with password fields blacked out.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "solus_stop",
        "description": "Stop the current task immediately.",
        "inputSchema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
        },
    },
    {
        "name": "solus_run_task",
        "description": "Run a typed task. Honors dry-run and confirmations. MCP callers cannot approve risky live actions; those are denied.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string"},
                "dry_run": {"type": "boolean"},
            },
            "required": ["task"],
        },
    },
]


def token_path() -> Path:
    return data_dir() / "mcp.token"


def endpoint_path() -> Path:
    return data_dir() / "mcp.endpoint.json"


def load_or_create_token() -> str:
    path = token_path()
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


class McpApp:
    def __init__(self, session: Session, token: str):
        self.session = session
        self.token = token

    def authorized(self, header: str | None) -> bool:
        if not header or not header.startswith("Bearer "):
            return False
        got = header[7:].encode("utf-8")
        expected = self.token.encode("utf-8")
        return hmac.compare_digest(got, expected)

    def handle_rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        rpc_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        try:
            result = self._dispatch(method, params)
            return {"jsonrpc": "2.0", "id": rpc_id, "result": result}
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {"code": -32000, "message": redact(str(exc))},
            }

    def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            return {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "solus", "version": "0.1.0"},
                "capabilities": {"tools": {}},
            }
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            return self._call_tool(name, args)
        if method == "ping":
            return {}
        raise ValueError(f"unknown method {method}")

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "solus_status":
            body = self.session.status()
        elif name == "solus_screenshot":
            body = self.session.screenshot_payload()
        elif name == "solus_stop":
            body = self.session.stop(str(args.get("reason") or "mcp stop"))
        elif name == "solus_run_task":
            task = str(args.get("task") or "").strip()
            if not task:
                raise ValueError("task is required")
            dry = args.get("dry_run")
            # MCP may force dry-run on. It may never force live mode.
            if self.session.settings.dry_run or dry is True or dry is None:
                dry_flag = True
            else:
                dry_flag = False
            body = self.session.run_task(task, dry_run=dry_flag)
        else:
            raise ValueError(f"unknown tool {name}")
        return {"content": [{"type": "text", "text": json.dumps(body)}], "structuredContent": body}


def serve_mcp(session: Session, host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, str, int]:
    if host != "127.0.0.1":
        raise ValueError("MCP binds to 127.0.0.1 only")
    token = load_or_create_token()
    app = McpApp(session, token)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _unauthorized(self) -> None:
            self.send_response(401)
            self.send_header("WWW-Authenticate", "Bearer")
            self.end_headers()

        def _local_request(self) -> bool:
            host = (self.headers.get("Host") or "").split("%")[0]
            hostname = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
            if hostname != "127.0.0.1":
                return False
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlparse(origin)
                if parsed.hostname != "127.0.0.1":
                    return False
            return True

        def do_GET(self) -> None:
            if not self._local_request():
                self.send_response(403)
                self.end_headers()
                return
            if urlparse(self.path).path == "/health":
                if not app.authorized(self.headers.get("Authorization")):
                    self._unauthorized()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            if not self._local_request():
                self.send_response(403)
                self.end_headers()
                return
            if not app.authorized(self.headers.get("Authorization")):
                self._unauthorized()
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self.send_response(400)
                self.end_headers()
                return
            reply = app.handle_rpc(payload)
            data = json.dumps(reply).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    httpd = ThreadingHTTPServer((host, port), Handler)
    bound_port = int(httpd.server_address[1])
    endpoint_path().write_text(
        json.dumps({"host": host, "port": bound_port, "token_file": str(token_path())}, indent=2) + "\n",
        encoding="utf-8",
    )
    thread = threading.Thread(target=httpd.serve_forever, name="solus-mcp", daemon=True)
    thread.start()
    return httpd, token, bound_port
