"""Redact secrets and typed text before anything is logged or shown.

Typed values stay in memory for the current action only. Logs record length
and kind, never the characters. API keys, bearer tokens, and password-like
assignments are replaced with [redacted].
"""

from __future__ import annotations

import os
import re
from typing import Any

MARK = "[redacted]"
TYPED_MARK = "[typed {n} chars: {kind}]"

_SECRET_ENV_SUFFIXES = ("_API_KEY", "_KEY", "_TOKEN", "_SECRET")
_MIN_SECRET_LEN = 8

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]{6,}", re.IGNORECASE), r"\1 " + MARK),
    (
        re.compile(r"(authorization\s*[:=]\s*)[^\s\"']+", re.IGNORECASE),
        r"\1" + MARK,
    ),
    (
        re.compile(r"\b(xai-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9_\-]{8,})\b"),
        MARK,
    ),
    (
        re.compile(
            r"((?:api[_-]?key|token|secret|password|passwd|pwd)\s*[:=]\s*)([^\s\"']+)",
            re.IGNORECASE,
        ),
        r"\1" + MARK,
    ),
    (
        re.compile(r"(://[^/\s:]+:)([^@/\s]+)(@)"),
        r"\1" + MARK + r"\3",
    ),
]

_TYPE_LINE = re.compile(
    r"""\b(type|write|paste)(\s+(?:into\s+\S+)?)?(?:\s+|\s*:\s*)(["'])(.*?)(\3)""",
    re.IGNORECASE | re.DOTALL,
)
_TYPE_UNQUOTED = re.compile(
    r"""\b(type|write)\s+(?:into\s+\S+\s+)?(?!["'])(\S[^\n]*)""",
    re.IGNORECASE,
)


def _env_secrets() -> list[str]:
    found: list[str] = []
    for name, value in os.environ.items():
        if not value or len(value) < _MIN_SECRET_LEN:
            continue
        upper = name.upper()
        if upper == "XAI_API_KEY" or upper.endswith(_SECRET_ENV_SUFFIXES):
            found.append(value)
    found.sort(key=len, reverse=True)
    return found


def typed_placeholder(text: str, kind: str = "text") -> str:
    return TYPED_MARK.format(n=len(text), kind=kind)


def redact_typed_text(message: str) -> str:
    """Replace type/write payloads with a length-only placeholder."""

    def quoted(match: re.Match[str]) -> str:
        verb = match.group(1)
        target = match.group(2) or ""
        payload = match.group(4)
        kind = "password" if "password" in message.lower() else "text"
        return f"{verb}{target} {typed_placeholder(payload, kind)}"

    out = _TYPE_LINE.sub(quoted, message)

    def unquoted(match: re.Match[str]) -> str:
        verb = match.group(1)
        payload = match.group(2).strip()
        if payload.startswith("[typed "):
            return match.group(0)
        return f"{verb} {typed_placeholder(payload)}"

    return _TYPE_UNQUOTED.sub(unquoted, out)


def redact(text: str, extra_secrets: list[str] | None = None) -> str:
    """Scrub secrets and typed text from a log or error string."""
    if not text:
        return text
    out = redact_typed_text(text)
    secrets = list(extra_secrets or [])
    secrets.extend(_env_secrets())
    for secret in secrets:
        if secret and len(secret) >= _MIN_SECRET_LEN and secret in out:
            out = out.replace(secret, MARK)
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_value(value: Any, extra_secrets: list[str] | None = None) -> Any:
    if isinstance(value, str):
        return redact(value, extra_secrets)
    if isinstance(value, dict):
        cleaned = {}
        for key, inner in value.items():
            key_l = str(key).lower()
            if key_l in {"text", "typed", "password", "secret", "api_key", "token", "value"}:
                if isinstance(inner, str):
                    if not inner or inner.startswith("[typed ") or inner == MARK:
                        cleaned[key] = inner
                    else:
                        kind = "password" if "pass" in key_l or "secret" in key_l else "text"
                        cleaned[key] = typed_placeholder(inner, kind) if key_l in {"text", "typed", "value"} else MARK
                else:
                    cleaned[key] = MARK
            else:
                cleaned[key] = redact_value(inner, extra_secrets)
        return cleaned
    if isinstance(value, list):
        return [redact_value(item, extra_secrets) for item in value]
    return value


def safe_action_for_log(action: dict[str, Any]) -> dict[str, Any]:
    """Copy of an action dict that is safe to log or send to the UI."""
    logged = dict(action)
    kind = str(logged.get("kind", ""))
    if kind in {"type", "write", "paste"}:
        raw = logged.pop("text", "") or ""
        field_kind = "password" if logged.get("secure") else "text"
        logged["text"] = typed_placeholder(str(raw), field_kind)
        logged["chars"] = len(str(raw))
    return redact_value(logged)
