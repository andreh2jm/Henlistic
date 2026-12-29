import json
from urllib.request import Request, urlopen

from solus_brain.config import Settings
from solus_brain.desktop import FakeDesktop
from solus_brain.mcp_server import serve_mcp
from solus_brain.models import MockModel
from solus_brain.session import Session


def test_mcp_requires_token_and_lists_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("SOLUS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SOLUS_FAKE_DESKTOP", "1")
    session = Session(
        settings=Settings(dry_run=True),
        desktop=FakeDesktop(),
        model=MockModel(),
    )
    httpd, token, port = serve_mcp(session, port=0)
    try:
        health = Request(f"http://127.0.0.1:{port}/health", method="GET")
        try:
            urlopen(health, timeout=5)
            assert False, "health must require the token"
        except OSError as exc:
            assert "401" in str(exc)
        health = Request(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with urlopen(health, timeout=5) as resp:
            assert resp.status == 200

        req = Request(
            f"http://127.0.0.1:{port}/",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urlopen(req, timeout=5)
            assert False, "expected 401"
        except OSError as exc:
            assert "401" in str(exc)

        req = Request(
            f"http://127.0.0.1:{port}/",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode())
        names = {t["name"] for t in body["result"]["tools"]}
        assert names == {"solus_status", "solus_screenshot", "solus_stop", "solus_run_task"}

        req = Request(
            f"http://127.0.0.1:{port}/",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "solus_status", "arguments": {}},
                }
            ).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode())
        assert body["result"]["structuredContent"]["name"] == "solus"
        assert body["result"]["structuredContent"]["dry_run"] is True

        req = Request(
            f"http://127.0.0.1:{port}/",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "solus_run_task",
                        "arguments": {"task": "open Notepad", "dry_run": False},
                    },
                }
            ).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode())
        assert body["result"]["structuredContent"]["dry_run"] is True
    finally:
        httpd.shutdown()


def test_mcp_rejects_localhost_bind(tmp_path, monkeypatch):
    monkeypatch.setenv("SOLUS_DATA_DIR", str(tmp_path))
    session = Session(settings=Settings(dry_run=True), desktop=FakeDesktop(), model=MockModel())
    try:
        serve_mcp(session, host="localhost")
        assert False, "localhost bind must be rejected"
    except ValueError:
        pass

