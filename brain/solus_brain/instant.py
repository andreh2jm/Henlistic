"""Instant commands: a small grammar matched before any model call.

A match becomes ordinary actions. Anything that looks like a multi-step task
returns None and goes to the planner.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .apps import is_safe_app_name
from .safety import Action

_POLITE = re.compile(
    r"^(?:please\s+|hey\s+solus[,\s]+|solus[,\s]+|can you\s+|could you\s+)+",
    re.IGNORECASE,
)
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.IGNORECASE)
_TASKY = re.compile(
    r"\b(and|then|after|before|until|so that)\b|[,;]",
    re.IGNORECASE,
)

_OPEN = re.compile(r"^(?:open|launch|start)\s+(.+)$", re.IGNORECASE)
_FOCUS = re.compile(r"^(?:focus|switch to|bring up)\s+(.+)$", re.IGNORECASE)
_TYPE = re.compile(r"^(?:type|write)\s+(.+)$", re.IGNORECASE)
_HOTKEY = re.compile(r"^(?:press|hit|hotkey)\s+(.+)$", re.IGNORECASE)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click(?:\s+(.+))?$", re.IGNORECASE)
_SCROLL = re.compile(r"^scroll(?:\s+(up|down))?(?:\s+(\d{1,2}))?$", re.IGNORECASE)
_SCREENSHOT = re.compile(r"^(?:screenshot|capture(?:\s+the)?\s+screen)$", re.IGNORECASE)

_APP_NAME = re.compile(r"^[\w .+\-/]{1,60}$")


@dataclass
class InstantMatch:
    actions: list[Action]
    label: str


def _clean(text: str) -> str:
    phrase = text.strip()
    phrase = _POLITE.sub("", phrase)
    phrase = _PLEASE_SUFFIX.sub("", phrase)
    return phrase.strip().strip(".!")


def parse_instant(text: str) -> InstantMatch | None:
    """Parse a single instant command. None means the planner should handle it."""
    phrase = _clean(text)
    if not phrase:
        return None
    if _TASKY.search(phrase):
        return None

    if _SCREENSHOT.match(phrase):
        return InstantMatch([Action(kind="screenshot")], "screenshot")

    m = _OPEN.match(phrase)
    if m:
        name = m.group(1).strip().strip("\"'")
        if _APP_NAME.match(name) and is_safe_app_name(name) and " and " not in name.lower():
            return InstantMatch([Action(kind="open_app", app=name, target=name)], f"open {name}")
        return None

    m = _FOCUS.match(phrase)
    if m:
        name = m.group(1).strip().strip("\"'")
        if _APP_NAME.match(name) and is_safe_app_name(name):
            return InstantMatch(
                [Action(kind="focus_window", app=name, target=name)],
                f"focus {name}",
            )
        return None

    m = _TYPE.match(phrase)
    if m:
        payload = m.group(1).strip()
        if (payload.startswith('"') and payload.endswith('"')) or (
            payload.startswith("'") and payload.endswith("'")
        ):
            payload = payload[1:-1]
        if payload:
            return InstantMatch([Action(kind="type", text=payload)], "type")
        return None

    m = _HOTKEY.match(phrase)
    if m:
        raw = m.group(1).strip().lower()
        keys = raw.replace(" ", "")
        keys = keys.replace("control", "ctrl").replace("windows", "win")
        # Only a real chord (ctrl+c, alt+f4, enter). "press the OK button" is a task.
        if "+" in keys and re.fullmatch(r"[a-z0-9+]+", keys):
            return InstantMatch([Action(kind="hotkey", keys=keys)], f"hotkey {keys}")
        if re.fullmatch(r"(enter|return|tab|escape|esc|space|backspace|delete)", keys):
            return InstantMatch([Action(kind="hotkey", keys=keys)], f"hotkey {keys}")
        return None

    m = _CLICK.match(phrase)
    if m:
        target = (m.group(2) or "pointer").strip()
        button = "right" if (m.group(1) or "").lower() == "right" else "left"
        kind = "click"
        return InstantMatch(
            [Action(kind=kind, target=target, reason=button)],
            f"click {target}",
        )

    m = _SCROLL.match(phrase)
    if m:
        direction = (m.group(1) or "down").lower()
        amount = m.group(2) or "3"
        return InstantMatch(
            [Action(kind="scroll", target=direction, text=amount)],
            f"scroll {direction}",
        )

    return None
