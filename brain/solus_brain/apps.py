"""Known desktop apps and launch-name checks.

Unknown names need confirmation. Shell metacharacters are rejected outright.
"""

from __future__ import annotations

import re

KNOWN_APPS = frozenset(
    {
        "notepad",
        "notepad.exe",
        "calculator",
        "calc",
        "calc.exe",
        "explorer",
        "explorer.exe",
        "file explorer",
        "paint",
        "mspaint",
        "mspaint.exe",
        "wordpad",
        "snipping tool",
    }
)

_META = re.compile(r"[&|<>^%!`$;\n\r\"']")
_SAFE_NAME = re.compile(r"^[\w .+\-/]{1,60}$")


def has_shell_metacharacters(name: str) -> bool:
    return bool(_META.search(name))


def is_safe_app_name(name: str) -> bool:
    cleaned = name.strip()
    return bool(cleaned) and not has_shell_metacharacters(cleaned) and bool(_SAFE_NAME.match(cleaned))


def is_known_app(name: str) -> bool:
    return name.strip().lower() in KNOWN_APPS
