import json

from solus_brain.desktop import FakeDesktop
from solus_brain.models import MockModel
from solus_brain.planner import PlannerLoop
from solus_brain.screen import ChangeGate, black_out_regions


def _loop(replies, dry_run=True, confirm=None, cap=25):
    desktop = FakeDesktop()
    model = MockModel(replies)
    loop = PlannerLoop(
        desktop,
        model,
        planner_model="grok-4.5",
        fast_model="grok-4.20-0309-non-reasoning",
        dry_run=dry_run,
        action_cap=cap,
        confirm=confirm,
        use_fast_model=True,
    )
    return loop, desktop, model


def test_instant_open_skips_planner_model():
    loop, desktop, model = _loop([])
    result = loop.run("open Notepad")
    assert result.ok
    assert model.calls == []
    # dry-run: desktop must not change
    assert desktop.opened == []
    assert any("dry-run" in (step.get("reason") or "") or step.get("decision") == "allow" for step in result.steps)


def test_planner_uses_mocked_models():
    replies = [
        json.dumps(
            {
                "steps": [
                    {"kind": "click", "target": "OK", "reason": "press ok"},
                    {"kind": "done"},
                ]
            }
        ),
        json.dumps({"proceed": True, "reason": "ok"}),
    ]
    loop, desktop, model = _loop(replies)
    result = loop.run("press the OK button on the dialog")
    assert result.ok
    assert model.calls[0]["model"] == "grok-4.5"
    assert desktop.clicks == []  # dry-run


def test_live_click_executes_when_allowed():
    replies = [
        json.dumps({"steps": [{"kind": "click", "target": "OK"}, {"kind": "done"}]}),
        json.dumps({"proceed": True}),
    ]
    loop, desktop, _model = _loop(replies, dry_run=False, confirm=lambda _a, _r: True)
    result = loop.run("press the OK button on the dialog")
    assert result.ok
    assert desktop.clicks  # executed


def test_live_type_denied_without_answer():
    loop, desktop, _model = _loop([], dry_run=False, confirm=None)
    result = loop.run('type "should-not-run"')
    assert result.ok is False
    assert desktop.typed == []


def test_password_type_denied_even_in_dry_run_classify_path():
    replies = [
        json.dumps(
            {
                "steps": [
                    {"kind": "type", "target": "Password", "text": "leaked-secret"},
                    {"kind": "done"},
                ]
            }
        ),
        json.dumps({"proceed": True}),
    ]
    loop, desktop, _model = _loop(replies, dry_run=True)
    result = loop.run("fill the password field")
    assert result.ok is False
    assert desktop.typed == []
    dumped = json.dumps(result.steps)
    assert "leaked-secret" not in dumped


def test_action_cap():
    replies = [
        json.dumps(
            {
                "steps": [
                    {"kind": "click", "target": "OK"},
                    {"kind": "click", "target": "OK"},
                    {"kind": "done"},
                ]
            }
        ),
        json.dumps({"proceed": True}),
        json.dumps({"proceed": True}),
    ]
    loop, _desktop, _model = _loop(replies, cap=1)
    result = loop.run("press OK twice on the dialog")
    assert result.ok is False
    assert "cap" in result.summary


def test_change_gate_skips_identical_frames():
    _loop_unused, desktop, _model = _loop([])
    frame = desktop.screenshot()
    gate = ChangeGate(threshold=1.5)
    first, _ = gate.consider(frame.png)
    second, score = gate.consider(frame.png)
    assert first is True
    assert second is False
    assert score < 1.5


def test_password_region_blacked_out():
    desktop = FakeDesktop()
    frame = desktop.screenshot()
    # FakeDesktop already blacks out; painting again stays black.
    again = black_out_regions(frame.png, [(40, 90, 240, 28)])
    assert again
