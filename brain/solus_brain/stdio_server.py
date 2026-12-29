"""JSON-lines server the Tauri shell talks to on stdin/stdout.

`run_task` runs on a worker thread so `confirm`, `stop`, and `escape` stay
readable while a task is waiting.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Callable, Iterable
from typing import Any, TextIO

from .config import Settings, load_settings, save_settings
from .mcp_server import serve_mcp
from .redact import redact
from .session import Session

WriteFn = Callable[[dict[str, Any]], None]


def _stdout_write(lock: threading.Lock) -> WriteFn:
    def write(obj: dict[str, Any]) -> None:
        line = json.dumps(obj) + "\n"
        with lock:
            sys.stdout.write(line)
            sys.stdout.flush()

    return write


def run_stdio() -> None:
    settings = load_settings()
    session = Session(settings=settings)
    lock = threading.Lock()
    write = _stdout_write(lock)
    session.listeners.append(write)
    httpd, token, port = serve_mcp(session)
    write({"event": "ready", "mcp_port": port, "dry_run": settings.dry_run})
    _ = token
    try:
        serve_lines(session, sys.stdin, write)
    finally:
        httpd.shutdown()


def serve_lines(session: Session, infile: Iterable[str] | TextIO, write: WriteFn) -> None:
    """Read JSON lines. Tasks run one at a time on a worker; other methods stay inline."""
    worker: threading.Thread | None = None

    def start_task(req_id: Any, params: dict[str, Any]) -> None:
        nonlocal worker
        if worker is not None and worker.is_alive():
            write({"id": req_id, "error": "a task is already running"})
            return

        def job() -> None:
            try:
                dry = params.get("dry_run")
                result = session.run_task(
                    str(params.get("task") or ""),
                    dry_run=None if dry is None else bool(dry),
                )
                write({"id": req_id, "result": result})
            except Exception as exc:  # noqa: BLE001
                write({"id": req_id, "error": redact(str(exc))})

        worker = threading.Thread(target=job, name="solus-task", daemon=True)
        worker.start()

    for raw in infile:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            write({"event": "error", "message": "invalid json"})
            continue
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "run_task":
            start_task(req_id, params)
            continue
        try:
            result = handle(session, method, params)
            write({"id": req_id, "result": result})
        except Exception as exc:  # noqa: BLE001
            write({"id": req_id, "error": redact(str(exc))})

    if worker is not None:
        worker.join(timeout=5)


def handle(session: Session, method: str, params: dict[str, Any]) -> Any:
    if method == "status":
        return session.status()
    if method == "screenshot":
        return session.screenshot_payload()
    if method == "stop":
        return session.stop(str(params.get("reason") or "ui stop"))
    if method == "confirm":
        accepted = session.answer_confirm(bool(params.get("allow")), params.get("id"))
        return {"ok": accepted}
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
    if method == "set_api_key":
        import os

        key = str(params.get("key") or "").strip()
        if key:
            os.environ["XAI_API_KEY"] = key
        else:
            os.environ.pop("XAI_API_KEY", None)
        return {"ok": True, "present": bool(key)}
    if method == "escape":
        import time

        fired = session.kill.on_escape(time.time())
        if fired:
            session.stop(session.kill.reason or "Esc pressed twice")
        return {"stopped": fired}
    if method == "control_lost":
        return session.stop(str(params.get("reason") or "control process exited"))
    raise ValueError(f"unknown method {method}")
