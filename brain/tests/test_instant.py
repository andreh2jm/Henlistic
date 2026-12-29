from solus_brain.instant import parse_instant


def test_open_app():
    match = parse_instant("open Notepad")
    assert match is not None
    assert match.actions[0].kind == "open_app"
    assert match.actions[0].app == "Notepad"


def test_focus_window():
    match = parse_instant("focus Calculator")
    assert match is not None
    assert match.actions[0].kind == "focus_window"


def test_type_and_hotkey():
    typed = parse_instant('type "hello world"')
    assert typed is not None
    assert typed.actions[0].kind == "type"
    assert typed.actions[0].text == "hello world"
    keys = parse_instant("press ctrl+c")
    assert keys is not None
    assert keys.actions[0].keys == "ctrl+c"


def test_scroll_and_screenshot():
    assert parse_instant("scroll down").actions[0].kind == "scroll"
    assert parse_instant("screenshot").actions[0].kind == "screenshot"


def test_multi_step_goes_to_planner():
    assert parse_instant("open Notepad and type a letter") is None
    assert parse_instant("open the settings and turn on dark mode") is None
    assert parse_instant("press the OK button on the dialog") is None


def test_polite_prefix():
    match = parse_instant("please open Calculator")
    assert match is not None
    assert match.actions[0].app == "Calculator"
