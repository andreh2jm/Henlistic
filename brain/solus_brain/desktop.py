"""Desktop backends: fake (tests / non-Windows) and a JSON control client."""

from __future__ import annotations

import base64
import io
import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from PIL import Image, ImageDraw

from .screen import black_out_regions


@dataclass
class WindowInfo:
    title: str
    pid: int = 0
    focused: bool = False


@dataclass
class ElementInfo:
    name: str
    role: str
    x: int
    y: int
    w: int
    h: int
    secure: bool = False


@dataclass
class Frame:
    png: bytes
    width: int
    height: int
    elements: list[ElementInfo] = field(default_factory=list)
    windows: list[WindowInfo] = field(default_factory=list)


class Desktop(Protocol):
    def screenshot(self) -> Frame: ...
    def click(self, x: int, y: int, button: str = "left") -> None: ...
    def type_text(self, text: str) -> None: ...
    def hotkey(self, keys: str) -> None: ...
    def scroll(self, direction: str, amount: int = 3) -> None: ...
    def open_app(self, name: str) -> None: ...
    def focus_window(self, name: str) -> None: ...
    def wait_for_window(self, name: str, timeout_s: float = 5.0) -> None: ...
    def foreground_title(self) -> str: ...
    def list_windows(self) -> list[WindowInfo]: ...


def _png_from_image(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class FakeDesktop:
    """In-memory desktop used by tests and by non-Windows development."""

    def __init__(self) -> None:
        self.width = 640
        self.height = 400
        self.focused = "Solus Fake Desktop"
        self.typed: list[str] = []
        self.clicks: list[tuple[int, int, str]] = []
        self.hotkeys: list[str] = []
        self.opened: list[str] = []
        self.scrolls: list[str] = []
        self.password_value = "should-never-leak"
        self.elements = [
            ElementInfo("Search", "edit", 40, 40, 240, 28, False),
            ElementInfo("Password", "password", 40, 90, 240, 28, True),
            ElementInfo("Send", "button", 40, 150, 80, 28, False),
            ElementInfo("OK", "button", 140, 150, 80, 28, False),
        ]
        self.windows = [
            WindowInfo("Solus Fake Desktop", 1, True),
            WindowInfo("Password Manager", 2, False),
        ]

    def _render(self) -> bytes:
        img = Image.new("RGB", (self.width, self.height), (32, 36, 44))
        draw = ImageDraw.Draw(img)
        draw.rectangle([20, 16, 620, 380], outline=(90, 98, 112))
        draw.text((28, 20), self.focused, fill=(230, 230, 230))
        for el in self.elements:
            color = (20, 20, 20) if el.secure else (48, 54, 66)
            draw.rectangle([el.x, el.y, el.x + el.w, el.y + el.h], fill=color, outline=(140, 148, 160))
            label = "••••" if el.secure else el.name
            draw.text((el.x + 6, el.y + 6), label, fill=(220, 220, 220))
        png = _png_from_image(img)
        regions = [(el.x, el.y, el.w, el.h) for el in self.elements if el.secure]
        return black_out_regions(png, regions)

    def screenshot(self) -> Frame:
        return Frame(
            png=self._render(),
            width=self.width,
            height=self.height,
            elements=list(self.elements),
            windows=list(self.windows),
        )

    def click(self, x: int, y: int, button: str = "left") -> None:
        self.clicks.append((x, y, button))

    def type_text(self, text: str) -> None:
        # Keep the value in process memory for the fake field; never log it here.
        self.typed.append(text)

    def hotkey(self, keys: str) -> None:
        self.hotkeys.append(keys)

    def scroll(self, direction: str, amount: int = 3) -> None:
        self.scrolls.append(f"{direction}:{amount}")

    def open_app(self, name: str) -> None:
        self.opened.append(name)
        self.focused = name
        self.windows = [WindowInfo(name, 10, True)] + [
            WindowInfo(w.title, w.pid, False) for w in self.windows if w.title != name
        ]

    def focus_window(self, name: str) -> None:
        if not any(name.lower() in w.title.lower() for w in self.windows):
            self.windows.insert(0, WindowInfo(name, 11, False))
        self.focused = name
        for w in self.windows:
            w.focused = name.lower() in w.title.lower()

    def wait_for_window(self, name: str, timeout_s: float = 5.0) -> None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if any(name.lower() in w.title.lower() for w in self.windows):
                self.focus_window(name)
                return
            time.sleep(0.05)
        raise RuntimeError(f"window did not appear: {name}")

    def foreground_title(self) -> str:
        return self.focused

    def list_windows(self) -> list[WindowInfo]:
        return list(self.windows)


class ControlClient:
    """Talk to the Rust solus-control process over 127.0.0.1 JSON lines."""

    def __init__(self, host: str, port: int, token: str):
        self.host = host
        self.port = port
        self.token = token

    def _call(self, op: str, **kwargs: Any) -> dict[str, Any]:
        payload = {"op": op, "token": self.token, **kwargs}
        with socket.create_connection((self.host, self.port), timeout=10) as sock:
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            buf = b""
            while b"\n" not in buf:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        if not buf:
            raise RuntimeError("control layer closed the connection")
        # Callers treat a dead control process as a session stop.
        reply = json.loads(buf.decode("utf-8"))
        if reply.get("error"):
            raise RuntimeError(str(reply["error"]))
        return reply

    def screenshot(self) -> Frame:
        reply = self._call("screenshot")
        png = base64.b64decode(reply["png_b64"])
        elements = [
            ElementInfo(
                name=e.get("name", ""),
                role=e.get("role", ""),
                x=int(e.get("x", 0)),
                y=int(e.get("y", 0)),
                w=int(e.get("w", 0)),
                h=int(e.get("h", 0)),
                secure=bool(e.get("secure")),
            )
            for e in reply.get("elements", [])
        ]
        windows = [
            WindowInfo(title=w.get("title", ""), pid=int(w.get("pid", 0)), focused=bool(w.get("focused")))
            for w in reply.get("windows", [])
        ]
        regions = [(el.x, el.y, el.w, el.h) for el in elements if el.secure]
        png = black_out_regions(png, regions)
        return Frame(png=png, width=int(reply["width"]), height=int(reply["height"]), elements=elements, windows=windows)

    def click(self, x: int, y: int, button: str = "left") -> None:
        self._call("click", x=x, y=y, button=button)

    def type_text(self, text: str) -> None:
        self._call("type", text=text)

    def hotkey(self, keys: str) -> None:
        self._call("hotkey", keys=keys)

    def scroll(self, direction: str, amount: int = 3) -> None:
        self._call("scroll", direction=direction, amount=amount)

    def open_app(self, name: str) -> None:
        self._call("open_app", name=name)

    def focus_window(self, name: str) -> None:
        self._call("focus_window", name=name)
        title = self.foreground_title()
        if name.lower() not in title.lower():
            raise RuntimeError(f"window {name} is not in the foreground")

    def wait_for_window(self, name: str, timeout_s: float = 5.0) -> None:
        self._call("wait_for_window", name=name, timeout_s=timeout_s)

    def foreground_title(self) -> str:
        reply = self._call("foreground")
        return str(reply.get("title") or "")

    def list_windows(self) -> list[WindowInfo]:
        reply = self._call("list_windows")
        return [
            WindowInfo(title=w.get("title", ""), pid=int(w.get("pid", 0)), focused=bool(w.get("focused")))
            for w in reply.get("windows", [])
        ]


def resolve_desktop() -> Desktop:
    mode = os.environ.get("SOLUS_DESKTOP", "").strip().lower()
    if mode in {"fake", "test"} or os.environ.get("SOLUS_FAKE_DESKTOP") == "1":
        return FakeDesktop()
    host = os.environ.get("SOLUS_CONTROL_HOST", "127.0.0.1")
    port = os.environ.get("SOLUS_CONTROL_PORT")
    token = os.environ.get("SOLUS_CONTROL_TOKEN", "")
    if port and token:
        return ControlClient(host, int(port), token)
    if sys.platform != "win32":
        return FakeDesktop()
    # Last resort on Windows without a control server: still refuse to invent input.
    return FakeDesktop()


def spawn_control_if_needed() -> subprocess.Popen[str] | None:
    """Start solus-control when a binary is on PATH and no port is set."""
    if os.environ.get("SOLUS_CONTROL_PORT"):
        return None
    if os.environ.get("SOLUS_FAKE_DESKTOP") == "1" or sys.platform != "win32":
        return None
    exe = os.environ.get("SOLUS_CONTROL_BIN", "solus-control")
    try:
        proc = subprocess.Popen(
            [exe, "--stdio-ready"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return None
    deadline = time.time() + 5
    assert proc.stdout is not None
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        if line.startswith("READY "):
            _, port, token = line.strip().split(" ", 2)
            os.environ["SOLUS_CONTROL_PORT"] = port
            os.environ["SOLUS_CONTROL_TOKEN"] = token
            return proc
    proc.kill()
    return None
