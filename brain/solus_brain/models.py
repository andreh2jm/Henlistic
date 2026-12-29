"""xAI / Grok client (OpenAI-compatible) plus a mock for tests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from .config import Settings, api_key
from .redact import redact


class ModelError(RuntimeError):
    pass


class ChatModel(Protocol):
    def complete(self, *, model: str, messages: list[dict[str, Any]], timeout: float = 60.0) -> str: ...


@dataclass
class XaiClient:
    settings: Settings
    key: str | None = None

    def complete(self, *, model: str, messages: list[dict[str, Any]], timeout: float = 60.0) -> str:
        key = self.key or api_key()
        if not key:
            raise ModelError("XAI_API_KEY is not set. Add it in Settings; it is stored in the OS keychain.")
        url = self.settings.base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        body = {"model": model, "messages": messages, "temperature": 0.2}
        try:
            response = httpx.post(url, headers=headers, json=body, timeout=timeout)
        except httpx.HTTPError as exc:
            raise ModelError(redact(f"xAI request failed: {exc}")) from None
        if response.status_code >= 400:
            raise ModelError(redact(f"xAI HTTP {response.status_code}: {response.text[:400]}"))
        data = response.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"unexpected xAI response shape: {exc}") from None


class MockModel:
    """Deterministic stand-in used by unit tests."""

    def __init__(self, replies: list[str] | None = None):
        self.replies = list(replies or [])
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, model: str, messages: list[dict[str, Any]], timeout: float = 60.0) -> str:
        self.calls.append({"model": model, "messages": messages})
        if not self.replies:
            return json.dumps({"steps": [{"kind": "done", "reason": "mock complete"}]})
        return self.replies.pop(0)


PLANNER_SYSTEM = """You are Solus, a Windows desktop planner.
Return ONLY JSON: {"steps":[{"kind":"open_app|focus_window|click|type|hotkey|scroll|wait|done","app":"","target":"","text":"","keys":"","x":0,"y":0,"reason":""}], "summary":"..."}
Rules:
- Prefer named UI elements from the accessibility list.
- Never invent password values. Never ask to type into a password field.
- Keep plans short. Stop with kind=done when the task is finished.
- A task such as "open notepad and type hello world" needs both open_app and type steps, then done.
- Coordinates are pixels on the screenshot.
"""

FAST_SYSTEM = """You are the Solus fast decision model.
Given the current step and screen, return ONLY JSON:
{"proceed": true|false, "kind":"...", "target":"", "x":0, "y":0, "reason":""}
If the step is unsafe or the target is a password field, proceed=false.
"""
