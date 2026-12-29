from solus_brain.apps import has_shell_metacharacters, is_known_app, is_safe_app_name
from solus_brain.instant import parse_instant
from solus_brain.safety import Action, classify


def test_metacharacters_are_rejected():
    assert has_shell_metacharacters("notepad&calc")
    assert not is_safe_app_name("notepad&calc")
    assert parse_instant("open notepad&calc") is None


def test_unknown_app_needs_confirmation():
    verdict = classify(Action(kind="open_app", app="WeirdTool", target="WeirdTool"))
    assert verdict.decision == "confirm"


def test_known_app_is_ordinary_navigation():
    assert is_known_app("Notepad")
    verdict = classify(Action(kind="open_app", app="Notepad", target="Notepad"), "open Notepad")
    assert verdict.decision == "allow"


def test_metachar_open_is_denied():
    verdict = classify(Action(kind="open_app", app="notepad&calc", target="notepad&calc"))
    assert verdict.decision == "deny"
