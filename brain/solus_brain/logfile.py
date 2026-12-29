"""Redacted rolling log. Never writes typed text, keys, or tokens."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from .config import data_dir
from .redact import redact

MAX_BYTES = 512 * 1024
_lock = threading.Lock()


def log_path() -> Path:
    folder = data_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "solus.log"


def write_log(message: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {redact(message)}\n"
    path = log_path()
    with _lock:
        try:
            if path.exists() and path.stat().st_size + len(line.encode("utf-8")) > MAX_BYTES:
                rotated = path.with_suffix(".log.1")
                if rotated.exists():
                    rotated.unlink()
                path.replace(rotated)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            return
