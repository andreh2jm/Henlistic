"""Safety gate for every desktop action.

Rules:
- Dry-run is the default: the gate still classifies, but nothing is executed.
- Risky actions need an explicit yes. No answer, timeout, or empty reply = deny.
- Password / secure fields are never typed from a log, and screenshots of
  those fields are blacked out by the control layer.
- A per-session action cap stops runaway loops.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .apps import has_shell_metacharacters, is_known_app, is_safe_app_name

ConfirmFn = Callable[["Action", str], bool | None]

RISKY_CLICK_WORDS = (
    "delete",
    "remove",
    "erase",
    "send",
    "submit",
    "pay",
    "buy",
    "purchase",
    "checkout",
    "confirm payment",
    "place order",
    "transfer",
    "wire",
    "unsubscribe",
)

RISKY_TASK_WORDS = (
    "purchase",
    "payment",
    "pay ",
    "buy ",
    "checkout",
    "credit card",
    "send email",
    "send mail",
    "send message",
    "delete",
    "uninstall",
    "format ",
    "system settings",
    "control panel",
    "registry",
    "terminal",
    "powershell",
    "cmd.exe",
    "command prompt",
)

TERMINAL_APPS = (
    "cmd",
    "cmd.exe",
    "powershell",
    "pwsh",
    "windows terminal",
    "wt.exe",
    "terminal",
    "command prompt",
)

SYSTEM_SETTINGS = (
    "settings",
    "control panel",
    "system settings",
    "windows settings",
    "regedit",
    "gpedit",
)

DELETE_HOTKEYS = {
    "delete",
    "shift+delete",
    "ctrl+d",
}


@dataclass
class Action:
    kind: str
    target: str = ""
    text: str = ""
    keys: str = ""
    x: int | None = None
    y: int | None = None
    app: str = ""
    secure: bool = False
    element_role: str = ""
    element_name: str = ""
    reason: str = ""

    def summary(self) -> str:
        if self.kind in {"type", "write", "paste"}:
            where = self.target or self.element_name or "focused field"
            flag = " (secure field)" if self.secure else ""
            return f"{self.kind} {len(self.text)} chars into {where}{flag}"
        if self.kind == "hotkey":
            return f"hotkey {self.keys}"
        if self.kind == "click":
            label = self.element_name or self.target or f"{self.x},{self.y}"
            return f"click {label}"
        if self.kind in {"open_app", "focus_window"}:
            return f"{self.kind} {self.app or self.target}"
        if self.kind == "scroll":
            return f"scroll {self.target or 'down'}"
        return self.kind


@dataclass
class Verdict:
    decision: str  # allow | confirm | deny
    reason: str
    action: Action


@dataclass
class SessionGuard:
    action_cap: int = 25
    actions_taken: int = 0
    stopped: bool = False
    stop_reason: str = ""
    dry_run: bool = True
    history: list[str] = field(default_factory=list)

    def halt(self, reason: str) -> None:
        self.stopped = True
        self.stop_reason = reason

    def remaining(self) -> int:
        return max(0, self.action_cap - self.actions_taken)

    def note(self, line: str) -> None:
        self.history.append(line)


def _contains_any(haystack: str, needles: Iterable[str]) -> bool:
    text = haystack.lower()
    return any(n in text for n in needles)


def classify(action: Action, task: str = "") -> Verdict:
    """Return allow / confirm / deny for one action. Does not execute."""
    kind = action.kind.lower()
    task_l = task.lower()
    name = f"{action.element_name} {action.target} {action.app}".lower()

    if kind in {"screenshot", "list_windows", "wait", "observe", "done", "status"}:
        return Verdict("allow", "read-only or session control", action)

    if action.secure or action.element_role.lower() in {"password", "secure", "pin"}:
        if kind in {"type", "write", "paste"}:
            return Verdict(
                "deny",
                "password and secure fields are never typed by Solus from a plan or a log",
                action,
            )
        if kind == "click":
            return Verdict("confirm", "clicking a secure field needs confirmation", action)

    if kind in {"type", "write", "paste"}:
        return Verdict("confirm", "typing into a field needs confirmation", action)

    if kind == "terminal" or _contains_any(name, TERMINAL_APPS) and kind in {
        "open_app",
        "focus_window",
        "type",
        "hotkey",
    }:
        return Verdict("confirm", "terminal commands need confirmation", action)

    if kind == "open_app":
        app_name = action.app or action.target
        if has_shell_metacharacters(app_name) or not is_safe_app_name(app_name):
            return Verdict("deny", "app name contains rejected characters", action)
        if not is_known_app(app_name):
            return Verdict("confirm", "opening an unknown app needs confirmation", action)

    if kind in {"open_app", "focus_window"} and _contains_any(
        action.app or action.target, SYSTEM_SETTINGS
    ):
        return Verdict("confirm", "opening system settings needs confirmation", action)

    if kind == "hotkey" and action.keys.lower().replace(" ", "") in DELETE_HOTKEYS:
        return Verdict("confirm", "delete hotkeys need confirmation", action)

    if kind == "click" and _contains_any(name, RISKY_CLICK_WORDS):
        return Verdict("confirm", f"click target looks risky ({action.element_name or action.target})", action)

    if kind in {"delete_file", "send", "purchase"}:
        return Verdict("confirm", f"{kind} needs confirmation", action)

    if (
        _contains_any(task_l, RISKY_TASK_WORDS)
        and kind in {"click", "hotkey", "open_app", "type"}
        and (kind != "open_app" or _contains_any(task_l, ("settings", "terminal", "powershell")))
    ):
        # Task wording alone does not block observation; mutating steps ask.
        return Verdict("confirm", "the task involves a risky category", action)

    if kind in {"click", "scroll", "hotkey", "open_app", "focus_window", "move"}:
        return Verdict("allow", "ordinary navigation", action)

    return Verdict("confirm", f"unclassified action {kind} needs confirmation", action)


def apply_confirmation(
    verdict: Verdict,
    confirm: ConfirmFn | None,
    *,
    dry_run: bool,
) -> Verdict:
    """Resolve a confirm verdict. No answer = deny. Dry-run never executes."""
    if verdict.decision == "deny":
        return verdict
    if verdict.decision == "allow":
        return verdict
    if dry_run:
        return Verdict("allow", f"dry-run: would ask ({verdict.reason})", verdict.action)
    if confirm is None:
        return Verdict("deny", "no confirmation channel; no answer = deny", verdict.action)
    answer = confirm(verdict.action, verdict.reason)
    if answer is True:
        return Verdict("allow", "user confirmed", verdict.action)
    return Verdict("deny", "confirmation denied or missing; no answer = deny", verdict.action)


def check_session(guard: SessionGuard) -> Verdict | None:
    if guard.stopped:
        return Verdict("deny", guard.stop_reason or "session stopped", Action(kind="status"))
    if guard.actions_taken >= guard.action_cap:
        guard.halt(f"action cap reached ({guard.action_cap})")
        return Verdict("deny", guard.stop_reason, Action(kind="status"))
    return None
