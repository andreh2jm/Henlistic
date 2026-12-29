from solus_brain.safety import (
    Action,
    SessionGuard,
    apply_confirmation,
    check_session,
    classify,
)


def test_dry_run_default_typing_would_ask_but_allows_preview():
    action = Action(kind="type", text="hello")
    verdict = classify(action, "type hello")
    assert verdict.decision == "confirm"
    resolved = apply_confirmation(verdict, confirm=None, dry_run=True)
    assert resolved.decision == "allow"
    assert "dry-run" in resolved.reason


def test_no_answer_denies_live_typing():
    action = Action(kind="type", text="hello")
    verdict = classify(action)
    resolved = apply_confirmation(verdict, confirm=None, dry_run=False)
    assert resolved.decision == "deny"


def test_explicit_no_denies():
    action = Action(kind="click", element_name="Send", target="Send")
    verdict = classify(action, "send the email")
    assert verdict.decision == "confirm"
    resolved = apply_confirmation(verdict, confirm=lambda _a, _r: False, dry_run=False)
    assert resolved.decision == "deny"


def test_explicit_yes_allows_when_live():
    action = Action(kind="type", text="hello")
    verdict = classify(action)
    resolved = apply_confirmation(verdict, confirm=lambda _a, _r: True, dry_run=False)
    assert resolved.decision == "allow"


def test_password_field_typing_is_denied():
    action = Action(kind="type", text="nope", secure=True, element_role="password")
    verdict = classify(action)
    assert verdict.decision == "deny"


def test_purchase_and_delete_need_confirm():
    buy = classify(Action(kind="click", element_name="Buy now", target="Buy now"), "buy the item")
    delete = classify(Action(kind="hotkey", keys="shift+delete"), "delete the file")
    assert buy.decision == "confirm"
    assert delete.decision == "confirm"


def test_terminal_and_settings_need_confirm():
    term = classify(Action(kind="open_app", app="PowerShell", target="PowerShell"))
    settings = classify(Action(kind="open_app", app="Windows Settings", target="Windows Settings"))
    assert term.decision == "confirm"
    assert settings.decision == "confirm"


def test_screenshot_is_allowed():
    assert classify(Action(kind="screenshot")).decision == "allow"


def test_action_cap_stops_session():
    guard = SessionGuard(action_cap=1)
    guard.actions_taken = 1
    blocked = check_session(guard)
    assert blocked is not None
    assert blocked.decision == "deny"
    assert guard.stopped


def test_ordinary_click_allowed():
    verdict = classify(Action(kind="click", element_name="OK", target="OK"), "click ok")
    assert verdict.decision == "allow"
