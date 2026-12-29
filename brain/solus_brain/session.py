"""In-process session shared by the Tauri stdio server and the MCP server."""

from __future__ import annotations

import base64
import secrets
import threading
from collections.abc import Callable
from typing import Any

from .config import Settings, load_settings
from .desktop import Desktop, resolve_desktop, spawn_control_if_needed
from .killswitch import KillSwitch
from .models import ChatModel, MockModel, XaiClient
from .planner import PlannerLoop, RunResult
from .redact import redact
from .safety import Action

ConfirmFn = Callable[[Action, str], bool | None]


class Session:
    def __init__(
        self,
        settings: Settings | None = None,
        desktop: Desktop | None = None,
        model: ChatModel | None = None,
        confirm: ConfirmFn | None = None,
    ):
        self.settings = settings or load_settings()
        self._control_proc = spawn_control_if_needed()
        self.desktop = desktop or resolve_desktop()
        self.model = model or XaiClient(self.settings)
        self.confirm = confirm
        self.kill = KillSwitch()
        self.lock = threading.Lock()
        self.running = False
        self.last_result: RunResult | None = None
        self.logs: list[str] = []
        self.pending_confirm: dict[str, Any] | None = None
        self._confirm_event = threading.Event()
        self._confirm_answer: bool | None = None
        self._confirm_id: str | None = None
        self.listeners: list[Callable[[dict[str, Any]], None]] = []
        if self._control_proc is not None:
            threading.Thread(target=self._watch_control, name="solus-control-watch", daemon=True).start()

    def _watch_control(self) -> None:
        proc = self._control_proc
        if proc is None:
            return
        proc.wait()
        self.stop("control process exited")

    def emit(self, event: dict[str, Any]) -> None:
        if event.get("event") == "log":
            self.logs.append(str(event.get("message", "")))
            self.logs = self.logs[-400:]
        for listener in list(self.listeners):
            listener(event)

    def status(self) -> dict[str, Any]:
        return {
            "name": "solus",
            "version": "0.1.0",
            "phase": 1,
            "dry_run": self.settings.dry_run,
            "running": self.running,
            "planner_model": self.settings.planner_model,
            "fast_model": self.settings.fast_model,
            "action_cap": self.settings.action_cap,
            "stopped": self.kill.stopped,
            "voice": "stub-phase-2",
            "mcp": "127.0.0.1",
        }

    def screenshot_payload(self) -> dict[str, Any]:
        frame = self.desktop.screenshot()
        return {
            "width": frame.width,
            "height": frame.height,
            "png_b64": base64.b64encode(frame.png).decode("ascii"),
            "windows": [w.__dict__ for w in frame.windows],
            "elements": [
                {
                    "name": e.name,
                    "role": e.role,
                    "x": e.x,
                    "y": e.y,
                    "w": e.w,
                    "h": e.h,
                    "secure": e.secure,
                }
                for e in frame.elements
            ],
        }

    def stop(self, reason: str = "stop requested") -> dict[str, Any]:
        self.kill.trigger(reason)
        self._confirm_answer = False
        self._confirm_event.set()
        from .logfile import write_log

        write_log(f"stopped: {reason}")
        self.emit({"event": "log", "message": redact(f"stopped: {reason}")})
        return {"ok": True, "reason": reason}

    def answer_confirm(self, allow: bool, confirm_id: str | None = None) -> bool:
        pending = self.pending_confirm
        if pending is None:
            return False
        if confirm_id is not None and pending.get("id") != confirm_id:
            return False
        self._confirm_answer = bool(allow)
        self._confirm_event.set()
        return True

    def _confirm(self, action: Action, reason: str) -> bool | None:
        if self.confirm is not None:
            return self.confirm(action, reason)
        self._confirm_event.clear()
        self._confirm_answer = None
        confirm_id = secrets.token_hex(8)
        self._confirm_id = confirm_id
        self.pending_confirm = {"id": confirm_id, "action": action.summary(), "reason": reason}
        from .logfile import write_log

        write_log(f"confirm requested id={confirm_id} {action.summary()} ({reason})")
        self.emit({"event": "confirm", "id": confirm_id, "action": action.summary(), "reason": reason})
        ok = self._confirm_event.wait(self.settings.confirm_timeout_s)
        self.pending_confirm = None
        self._confirm_id = None
        if self.kill.stopped:
            return False
        if not ok:
            return None
        write_log(f"confirm answered id={confirm_id} allow={self._confirm_answer}")
        return self._confirm_answer

    def run_task(self, task: str, *, dry_run: bool | None = None, force_mock: bool = False) -> dict[str, Any]:
        with self.lock:
            if self.running:
                return {"ok": False, "error": "a task is already running"}
            self.running = True
            self.kill.reset()
        dry = self.settings.dry_run if dry_run is None else dry_run
        model: ChatModel = self.model
        from .config import api_key

        if force_mock or (isinstance(self.model, XaiClient) and not api_key()):
            model = MockModel(
                [
                    '{"steps":[{"kind":"open_app","app":"Notepad","reason":"demo plan"},{"kind":"done"}],"summary":"demo"}',
                    '{"proceed": true, "reason": "ok"}',
                ]
            )
        loop = PlannerLoop(
            self.desktop,
            model,
            planner_model=self.settings.planner_model,
            fast_model=self.settings.fast_model,
            dry_run=dry,
            action_cap=self.settings.action_cap,
            confirm=self._confirm,
            emit=self.emit,
            change_threshold=self.settings.change_threshold,
            use_fast_model=True,
            kill=self.kill,
        )
        try:
            result = loop.run(task)
            if self.kill.stopped:
                result.stopped = True
                result.ok = False
                result.summary = self.kill.reason or "stopped"
            self.last_result = result
            payload = {
                "ok": result.ok,
                "summary": result.summary,
                "dry_run": result.dry_run,
                "stopped": result.stopped,
                "steps": result.steps,
            }
            self.emit({"event": "done", **payload})
            return payload
        finally:
            self.running = False
