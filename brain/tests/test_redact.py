from solus_brain.redact import redact, redact_typed_text, safe_action_for_log, typed_placeholder


def test_typed_quoted_text_is_not_logged():
    line = 'type "hunter2-secret"'
    out = redact_typed_text(line)
    assert "hunter2-secret" not in out
    assert "typed" in out
    assert "14 chars" in out or "chars" in out


def test_safe_action_strips_text():
    logged = safe_action_for_log({"kind": "type", "text": "correct horse battery"})
    dumped = str(logged)
    assert "correct horse battery" not in dumped
    assert logged["chars"] == len("correct horse battery")
    assert logged["text"] == typed_placeholder("correct horse battery")


def test_api_key_and_bearer_are_redacted(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "xai-test-secret-key-value")
    text = "Authorization: Bearer xai-test-secret-key-value failed"
    out = redact(text)
    assert "xai-test-secret-key-value" not in out
    assert "[redacted]" in out


def test_password_assignment_redacted():
    out = redact("password=s3cret-value")
    assert "s3cret-value" not in out
