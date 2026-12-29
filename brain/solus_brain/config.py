"""Runtime configuration. API keys never come from a committed file."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_PLANNER = "grok-4.5"
DEFAULT_FAST = "grok-4.20-0309-non-reasoning"
DEFAULT_BASE_URL = "https://api.x.ai/v1"


def data_dir() -> Path:
    override = os.environ.get("SOLUS_DATA_DIR")
    if override:
        path = Path(override)
    elif os.name == "nt":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(root) / "Solus"
    else:
        path = Path.home() / ".local" / "share" / "solus"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    planner_model: str = DEFAULT_PLANNER
    fast_model: str = DEFAULT_FAST
    base_url: str = DEFAULT_BASE_URL
    dry_run: bool = True
    action_cap: int = 25
    confirm_timeout_s: float = 30.0
    change_threshold: float = 1.5

    def to_json(self) -> dict:
        return asdict(self)


def settings_path() -> Path:
    return data_dir() / "settings.json"


def load_settings() -> Settings:
    path = settings_path()
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    settings = Settings(
        planner_model=os.environ.get("SOLUS_PLANNER_MODEL", data.get("planner_model", DEFAULT_PLANNER)),
        fast_model=os.environ.get("SOLUS_FAST_MODEL", data.get("fast_model", DEFAULT_FAST)),
        base_url=os.environ.get("SOLUS_XAI_BASE_URL", data.get("base_url", DEFAULT_BASE_URL)),
        dry_run=_env_bool("SOLUS_DRY_RUN", data.get("dry_run", True)),
        action_cap=int(os.environ.get("SOLUS_ACTION_CAP", data.get("action_cap", 25))),
        confirm_timeout_s=float(data.get("confirm_timeout_s", 30.0)),
        change_threshold=float(data.get("change_threshold", 1.5)),
    )
    return settings


def save_settings(settings: Settings) -> None:
    path = settings_path()
    path.write_text(json.dumps(settings.to_json(), indent=2) + "\n", encoding="utf-8")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def api_key() -> str | None:
    key = os.environ.get("XAI_API_KEY", "").strip()
    return key or None
