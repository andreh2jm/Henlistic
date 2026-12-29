import json
import queue
import threading
import time

from solus_brain.config import Settings
from solus_brain.desktop import FakeDesktop
from solus_brain.models import MockModel
from solus_brain.session import Session
from solus_brain.stdio_server import serve_lines


class LinePump:
    def __init__(self) -> None:
        self.q: queue.Queue[str | None] = queue.Queue()

    def __iter__(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            yield item

    def send(self, obj: dict) -> None:
        self.q.put(json.dumps(obj) + "\n")

    def close(self) -> None:
        self.q.put(None)


def _session(desktop=None, dry_run=False):
    return Session(
        settings=Settings(dry_run=dry_run, confirm_timeout_s=5),
        desktop=desktop or FakeDesktop(),
        model=MockModel(),
    )


def test_confirm_is_answered_while_task_runs():
    session = _session(dry_run=False)
    pump = LinePump()
    out: list[dict] = []
    session.listeners.append(out.append)
    thread = threading.Thread(target=serve_lines, args=(session, pump, out.append), daemon=True)
    thread.start()
    pump.send({"id": 1, "method": "run_task", "params": {"task": 'type "hello"', "dry_run": False}})
    confirm = None
    deadline = time.time() + 3
    while time.time() < deadline:
        confirm = next((item for item in out if item.get("event") == "confirm"), None)
        if confirm:
            break
        time.sleep(0.02)
    assert confirm is not None
    assert confirm.get("id")
    pump.send({"id": 2, "method": "confirm", "params": {"allow": True, "id": confirm["id"]}})
    result = None
    deadline = time.time() + 3
    while time.time() < deadline:
        result = next((item for item in out if item.get("id") == 1 and "result" in item), None)
        if result:
            break
        time.sleep(0.02)
    pump.close()
    thread.join(timeout=2)
    assert result is not None
    assert result["result"]["ok"] is True
    assert session.desktop.typed == ["hello"]


def test_stop_arrives_while_task_waits_for_confirm():
    session = _session(dry_run=False)
    pump = LinePump()
    out: list[dict] = []
    session.listeners.append(out.append)
    thread = threading.Thread(target=serve_lines, args=(session, pump, out.append), daemon=True)
    thread.start()
    pump.send({"id": 1, "method": "run_task", "params": {"task": 'type "hello"', "dry_run": False}})
    deadline = time.time() + 3
    while time.time() < deadline and not any(item.get("event") == "confirm" for item in out):
        time.sleep(0.02)
    started = time.time()
    pump.send({"id": 2, "method": "stop", "params": {"reason": "test stop"}})
    stop_reply = None
    result = None
    deadline = time.time() + 3
    while time.time() < deadline:
        stop_reply = next((item for item in out if item.get("id") == 2), None)
        result = next((item for item in out if item.get("id") == 1 and "result" in item), None)
        if stop_reply and result:
            break
        time.sleep(0.02)
    pump.close()
    thread.join(timeout=2)
    assert stop_reply is not None
    assert time.time() - started < 2
    assert result is not None
    assert result["result"]["stopped"] is True
    assert session.desktop.typed == []


def test_stale_confirm_is_ignored():
    session = _session()
    assert session.answer_confirm(True, "nope") is False
