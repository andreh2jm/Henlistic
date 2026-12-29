import json

from solus_brain.desktop import FakeDesktop
from solus_brain.logfile import log_path, write_log
from solus_brain.models import MockModel
from solus_brain.planner import PlannerLoop


def test_approved_type_runs_and_plan_continues():
    desktop = FakeDesktop()
    replies = [
        json.dumps(
            {
                "steps": [
                    {"kind": "open_app", "app": "Notepad"},
                    {"kind": "type", "text": "hello world"},
                    {"kind": "hotkey", "keys": "ctrl+s"},
                    {"kind": "done"},
                ]
            }
        ),
        json.dumps({"proceed": True}),
        json.dumps({"proceed": True}),
        json.dumps({"proceed": True}),
    ]
    asked = []

    def confirm(action, reason):
        asked.append(action.kind)
        return True

    loop = PlannerLoop(
        desktop,
        MockModel(replies),
        planner_model="grok-4.5",
        fast_model="grok-4.20-0309-non-reasoning",
        dry_run=False,
        confirm=confirm,
    )
    result = loop.run("open notepad and type hello world")
    assert result.ok
    assert desktop.opened == ["Notepad"]
    assert desktop.typed == ["hello world"]
    assert desktop.hotkeys == ["ctrl+s"]
    assert "type" in asked
    assert desktop.foreground_title() == "Notepad"


def test_focus_failure_stops_the_step():
    class BlindDesktop(FakeDesktop):
        def focus_window(self, name: str) -> None:
            raise RuntimeError("focus blocked")

        def foreground_title(self) -> str:
            return "Solus"

    desktop = BlindDesktop()
    replies = [
        json.dumps(
            {
                "steps": [
                    {"kind": "open_app", "app": "Notepad"},
                    {"kind": "type", "text": "hello world"},
                    {"kind": "done"},
                ]
            }
        ),
        json.dumps({"proceed": True}),
        json.dumps({"proceed": True}),
    ]
    loop = PlannerLoop(
        desktop,
        MockModel(replies),
        planner_model="grok-4.5",
        fast_model="fast",
        dry_run=False,
        confirm=lambda _a, _r: True,
    )
    result = loop.run("open notepad and type hello world")
    assert result.ok is False
    assert desktop.typed == []
    assert "focus" in result.summary


def test_log_file_redacts_typed_text(tmp_path, monkeypatch):
    monkeypatch.setenv("SOLUS_DATA_DIR", str(tmp_path))
    write_log('type "hello world" token=secret-token-value')
    text = log_path().read_text(encoding="utf-8")
    assert "hello world" not in text
    assert "secret-token-value" not in text
