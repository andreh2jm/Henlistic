"""JSON-lines server the Tauri shell talks to on stdin/stdout."""

from __future__ import annotations

import json
import sys
from typing import Any

from .config import Settings, load_settings, save_settings
from .mcp_server import serve_mcp
from .session import Session


def _write(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def run_stdio() -> None:
    settings = load_settings()
    session = Session(settings=settings)
    session.listeners.append(lambda event: _write(event))
    httpd, token, port = serve_mcp(session)
    _write({"event": "ready", "mcp_port": port, "dry_run": settings.dry_run})
    # Token stays in the local file; never print it on the event stream.
    _ = token
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                _write({"event": "error", "message": "invalid json"})
                continue
            req_id = msg.get("id")
            method = msg.get("method")
            params = msg.get("params") or {}
            try:
                result = _handle(session, method, params)
                _write({"id": req_id, "result": result})
            except Exception as exc:  # noqa: BLE001
                _write({"id": req_id, "error": str(exc)})
    finally:
        httpd.shutdown()


def _handle(session: Session, method: str, params: dict[str, Any]) -> Any:
    if method == "status":
        return session.status()
    if method == "screenshot":
        return session.screenshot_payload()
    if method == "stop":
        return session.stop(str(params.get("reason") or "ui stop"))
    if method == "confirm":
        session.answer_confirm(bool(params.get("allow")))
        return {"ok": True}
    if method == "run_task":
        dry = params.get("dry_run")
        return session.run_task(str(params.get("task") or ""), dry_run=None if dry is None else bool(dry))
    if method == "get_settings":
        return session.settings.to_json()
    if method == "save_settings":
        current = session.settings
        data = {**current.to_json(), **params}
        settings = Settings(
            planner_model=str(data.get("planner_model") or current.planner_model),
            fast_model=str(data.get("fast_model") or current.fast_model),
            base_url=str(data.get("base_url") or current.base_url),
            dry_run=bool(data.get("dry_run", True)),
            action_cap=int(data.get("action_cap") or current.action_cap),
            confirm_timeout_s=float(data.get("confirm_timeout_s") or current.confirm_timeout_s),
            change_threshold=float(data.get("change_threshold") or current.change_threshold),
        )
        save_settings(settings)
        session.settings = settings
        return settings.to_json()
    if method == "escape":
        import time

        fired = session.kill.on_escape(time.time())
        if fired:
            session.stop(session.kill.reason or "Esc pressed twice")
        return {"stopped": fired}
    raise ValueError(f"unknown method {method}")
