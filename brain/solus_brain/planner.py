"""Planner loop: instant commands, then Grok planner + fast model."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .apps import is_safe_app_name
from .desktop import Desktop, Frame
from .instant import parse_instant
from .killswitch import KillSwitch
from .logfile import write_log
from .models import FAST_SYSTEM, PLANNER_SYSTEM, ChatModel
from .redact import redact, safe_action_for_log
from .safety import Action, SessionGuard, Verdict, apply_confirmation, check_session, classify
from .screen import ChangeGate, frame_id

LogFn = Callable[[str], None]
ConfirmFn = Callable[[Action, str], bool | None]
EventFn = Callable[[dict[str, Any]], None]


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("model reply was not JSON")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise TypeError("model JSON was not an object")
    return data


def action_from_step(step: dict[str, Any]) -> Action:
    return Action(
        kind=str(step.get("kind") or "done"),
        target=str(step.get("target") or ""),
        text=str(step.get("text") or ""),
        keys=str(step.get("keys") or ""),
        x=step.get("x"),
        y=step.get("y"),
        app=str(step.get("app") or ""),
        secure=bool(step.get("secure")),
        element_role=str(step.get("element_role") or ""),
        element_name=str(step.get("element_name") or step.get("target") or ""),
        reason=str(step.get("reason") or ""),
    )


def bind_element(action: Action, frame: Frame) -> Action:
    """Fill coordinates and secure flags from the accessibility list."""
    needle = (action.element_name or action.target or "").lower()
    if not needle or needle == "pointer":
        # If a password field is focused-looking, mark type as secure.
        if action.kind == "type" and action.secure:
            return action
        return action
    for el in frame.elements:
        if needle in el.name.lower() or el.name.lower() in needle:
            action.x = el.x + el.w // 2
            action.y = el.y + el.h // 2
            action.element_name = el.name
            action.element_role = el.role
            action.secure = el.secure
            break
    return action


@dataclass
class RunResult:
    ok: bool
    summary: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    dry_run: bool = True
    stopped: bool = False


class PlannerLoop:
    def __init__(
        self,
        desktop: Desktop,
        model: ChatModel,
        *,
        planner_model: str,
        fast_model: str,
        dry_run: bool = True,
        action_cap: int = 25,
        confirm: ConfirmFn | None = None,
        log: LogFn | None = None,
        emit: EventFn | None = None,
        change_threshold: float = 1.5,
        use_fast_model: bool = True,
        kill: KillSwitch | None = None,
    ):
        self.desktop = desktop
        self.model = model
        self.planner_model = planner_model
        self.fast_model = fast_model
        self.dry_run = dry_run
        self.confirm = confirm
        self.log = log or (lambda _m: None)
        self.emit = emit or (lambda _e: None)
        self.guard = SessionGuard(action_cap=action_cap, dry_run=dry_run)
        self.gate = ChangeGate(threshold=change_threshold)
        self.use_fast_model = use_fast_model
        self.kill = kill
        self.target_window = ""

    def halted(self) -> bool:
        if self.kill is not None and self.kill.stopped:
            self.guard.halt(self.kill.reason or "stopped")
        return self.guard.stopped

    def _log(self, message: str) -> None:
        safe = redact(message)
        self.log(safe)
        self.emit({"event": "log", "message": safe})
        write_log(safe)

    def _ensure_target_foreground(self, action: Action) -> None:
        name = action.app or action.target or self.target_window
        if action.kind in {"click", "type", "write", "paste", "hotkey"}:
            name = self.target_window or name
        if not name or name == "pointer":
            name = self.target_window
        if not name:
            raise RuntimeError("no target window to focus before input")
        started = time.time()
        last_error = ""
        for _ in range(8):
            try:
                self.desktop.focus_window(name)
                title = self.desktop.foreground_title()
                if name.lower() in title.lower() or title.lower() in name.lower():
                    write_log(f"focused {name} in {time.time() - started:.2f}s")
                    return
                last_error = f"foreground is {title or 'unknown'}"
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
            time.sleep(0.15)
        raise RuntimeError(f"could not focus {name} before {action.kind}: {last_error}")

    def observe(self) -> Frame:
        frame = self.desktop.screenshot()
        send, score = self.gate.consider(frame.png)
        self._log(
            f"screenshot {frame.width}x{frame.height} id={frame_id(frame.png)} "
            f"change={score:.2f} send_to_model={send}"
        )
        return frame

    def _screen_context(self, frame: Frame) -> str:
        lines = ["Windows:"]
        for w in frame.windows:
            mark = "*" if w.focused else " "
            lines.append(f" {mark} {w.title}")
        lines.append("Elements:")
        for el in frame.elements:
            secret = " secure" if el.secure else ""
            lines.append(f" - {el.role} '{el.name}' @ {el.x},{el.y} {el.w}x{el.h}{secret}")
        return "\n".join(lines)

    def plan(self, task: str, frame: Frame) -> list[Action]:
        user = f"Task: {task}\n\n{self._screen_context(frame)}"
        raw = self.model.complete(
            model=self.planner_model,
            messages=[
                {"role": "system", "content": PLANNER_SYSTEM},
                {"role": "user", "content": user},
            ],
        )
        if self.halted():
            return []
        data = _extract_json(raw)
        steps = data.get("steps") or []
        actions = [bind_element(action_from_step(step), frame) for step in steps]
        self.emit({"event": "plan", "steps": [safe_action_for_log(a.__dict__) for a in actions]})
        return actions

    def refine(self, action: Action, frame: Frame) -> Action:
        if not self.use_fast_model or action.kind in {"done", "screenshot", "wait"}:
            return action
        raw = self.model.complete(
            model=self.fast_model,
            messages=[
                {"role": "system", "content": FAST_SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "step": safe_action_for_log(action.__dict__),
                            "screen": self._screen_context(frame),
                        }
                    ),
                },
            ],
        )
        if self.halted():
            action.kind = "done"
            action.reason = self.guard.stop_reason or "stopped"
            return action
        try:
            data = _extract_json(raw)
        except (ValueError, json.JSONDecodeError):
            return action
        if data.get("proceed") is False:
            action.kind = "done"
            action.reason = str(data.get("reason") or "fast model stopped")
            return action
        if data.get("x") is not None:
            action.x = int(data["x"])
        if data.get("y") is not None:
            action.y = int(data["y"])
        if data.get("target"):
            action.target = str(data["target"])
        return bind_element(action, frame)

    def execute(self, action: Action) -> None:
        kind = action.kind
        if kind == "click":
            x = int(action.x or 0)
            y = int(action.y or 0)
            button = "right" if action.reason == "right" else "left"
            self.desktop.click(x, y, button)
        elif kind in {"type", "write", "paste"}:
            self.desktop.type_text(action.text)
        elif kind == "hotkey":
            self.desktop.hotkey(action.keys)
        elif kind == "scroll":
            self.desktop.scroll(action.target or "down", int(action.text or 3))
        elif kind == "open_app":
            name = action.app or action.target
            if not is_safe_app_name(name):
                raise RuntimeError("app name rejected")
            self.desktop.open_app(name)
            self.desktop.wait_for_window(name)
            self.target_window = name
        elif kind == "focus_window":
            name = action.app or action.target
            self.desktop.wait_for_window(name)
            self.target_window = name
        elif kind in {"screenshot", "wait", "done", "list_windows"}:
            return
        else:
            raise RuntimeError(f"cannot execute {kind}")

    def run_action(self, action: Action, task: str) -> Verdict:
        if self.halted():
            return Verdict("deny", self.guard.stop_reason or "stopped", action)
        blocked = check_session(self.guard)
        if blocked:
            return blocked
        verdict = classify(action, task)
        verdict = apply_confirmation(verdict, self.confirm, dry_run=self.dry_run)
        if self.halted():
            return Verdict("deny", self.guard.stop_reason or "stopped", action)
        logged = safe_action_for_log(action.__dict__)
        if verdict.decision != "allow":
            self._log(f"denied: {action.summary()} ({verdict.reason})")
            self.guard.note(f"deny {action.kind}")
            return verdict
        if self.dry_run:
            self._log(f"dry-run: would {action.summary()} [{verdict.reason}]")
            self.guard.actions_taken += 1
            self.guard.note(f"dry {action.kind}")
            self.emit({"event": "step", "mode": "dry-run", "action": logged, "reason": verdict.reason})
            return verdict
        started = time.time()
        try:
            if action.kind in {"click", "type", "write", "paste", "hotkey"}:
                self._ensure_target_foreground(action)
            self.execute(action)
        except Exception as exc:  # noqa: BLE001
            message = redact(str(exc))
            self._log(f"step failed: {action.summary()} ({message})")
            return Verdict("deny", message, action)
        self.guard.actions_taken += 1
        self.guard.note(f"did {action.kind}")
        self._log(f"did {action.summary()} in {time.time() - started:.2f}s")
        self.emit({"event": "step", "mode": "live", "action": logged, "reason": verdict.reason})
        return verdict

    def run(self, task: str) -> RunResult:
        self._log(f"task start dry_run={self.dry_run} cap={self.guard.action_cap}")
        try:
            self.target_window = self.desktop.foreground_title()
        except Exception:  # noqa: BLE001
            self.target_window = ""
        if self.halted():
            return RunResult(False, self.guard.stop_reason or "stopped", dry_run=self.dry_run, stopped=True)
        try:
            frame = self.observe()
        except Exception as exc:  # noqa: BLE001
            if self.kill is not None and "control layer closed" in str(exc):
                self.kill.trigger("control process exited")
            self._log(f"screenshot failed: {exc}")
            return RunResult(False, redact(str(exc)), dry_run=self.dry_run, stopped=self.halted())
        instant = parse_instant(task)
        if instant:
            self._log(f"instant command: {instant.label}")
            actions = [bind_element(a, frame) for a in instant.actions]
            self.emit({"event": "plan", "steps": [safe_action_for_log(a.__dict__) for a in actions]})
        else:
            try:
                actions = self.plan(task, frame)
            except Exception as exc:  # noqa: BLE001 — surface a redacted planner error
                self._log(f"planner error: {exc}")
                return RunResult(False, redact(str(exc)), dry_run=self.dry_run)
            if self.halted():
                return RunResult(False, self.guard.stop_reason or "stopped", dry_run=self.dry_run, stopped=True)
        recorded: list[dict[str, Any]] = []
        for action in actions:
            if self.halted():
                break
            if action.kind == "done":
                recorded.append(safe_action_for_log(action.__dict__))
                break
            if not instant:
                action = self.refine(action, frame)
                if self.halted():
                    break
            verdict = self.run_action(action, task)
            recorded.append(
                {
                    "action": safe_action_for_log(action.__dict__),
                    "decision": verdict.decision,
                    "reason": verdict.reason,
                }
            )
            if verdict.decision != "allow":
                return RunResult(
                    False,
                    verdict.reason,
                    recorded,
                    dry_run=self.dry_run,
                    stopped=self.guard.stopped,
                )
            try:
                frame = self.observe()
            except Exception as exc:  # noqa: BLE001
                self._log(f"screenshot failed: {exc}")
                return RunResult(False, redact(str(exc)), recorded, dry_run=self.dry_run, stopped=self.halted())
        summary = "dry-run complete" if self.dry_run else "task complete"
        if self.halted():
            summary = self.guard.stop_reason or "stopped"
            self._log(summary)
            return RunResult(False, summary, recorded, dry_run=self.dry_run, stopped=True)
        self._log(summary)
        return RunResult(True, summary, recorded, dry_run=self.dry_run, stopped=False)
