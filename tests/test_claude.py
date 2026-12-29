"""The real SDK in the real helper process, talking to a local stand-in for the API."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lazycat.core.claude import Claude, ClaudeError
from lazycat.core.classify import build_request
from lazycat.core.preview import Preview

ANSWER = {"action": "move_existing", "folder": 1, "new_subfolder": "", "filename": "a.pdf", "reason": "Fits.",
          "rename_folder_to": ""}
REQUEST = build_request(Preview("a.pdf", 5, "text"), ["C:\\Docs"], ["Docs"], set())


class Api:
    def __init__(self):
        self.requests, self.replies, self.headers = [], [], {}
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # the check, which looks up the model
                self.reply(200, {"type": "model", "id": self.path.rpartition("/")[2], "display_name": "",
                                 "created_at": "2026-01-01T00:00:00Z"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                api.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                self.reply(*(api.replies.pop(0) if api.replies else (200, message(ANSWER))))

            def reply(self, status, content):
                data = json.dumps(content).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for name, value in api.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


def message(answer, stop_reason="end_turn"):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5",
            "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": text}],
            "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 3}}


def error(status, kind):
    return status, {"type": "error", "error": {"type": kind, "message": kind}}


@pytest.fixture
def api(monkeypatch):
    api = Api()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", api.url)
    yield api
    api.server.shutdown()


@pytest.fixture
def make(api):
    made = []

    def make(key="sk-ant-test", model="claude-sonnet-5"):
        made.append(Claude(key, model))
        return made[-1]

    yield make
    for claude in made:
        claude.close()


def test_conversation(api, make):
    claude = make()
    claude.warm_up()
    assert claude.ask(REQUEST) == ANSWER
    path, headers, body = api.requests[0]
    assert path == "/v1/messages" and headers["authorization"] == "Bearer sk-ant-test"
    assert body["model"] == "claude-sonnet-5"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "tool_choice" not in body and "temperature" not in body

    # Several at once.
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(claude.ask(REQUEST))) for _ in range(6)]
    [thread.start() for thread in threads], [thread.join() for thread in threads]
    assert answers == [ANSWER] * 6

    # Replies that must not be used, although they may contain valid JSON.
    for reason in ("refusal", "max_tokens", "schema_enforcement_failed"):
        api.replies = [(200, message(ANSWER, reason))]
        with pytest.raises(ClaudeError) as caught:
            claude.ask(REQUEST)
        assert caught.value.kind == "answer"
    api.replies = [(200, message("{ cut off"))]
    with pytest.raises(ClaudeError):
        claude.ask(REQUEST)
    assert claude.ask(REQUEST) == ANSWER  # none of these stop the next file

    # The helper process dying is not the end either.
    claude._helper._process.kill()
    assert claude.ask(REQUEST) == ANSWER


def test_declined_files_go_to_another_model(api, make):
    make(model="claude-opus-5-6").ask(REQUEST)
    make(model="claude-sonnet-5").ask(REQUEST)
    (newer_path, newer_headers, newer), (path, headers, usual) = api.requests
    assert newer["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in newer_headers["anthropic-beta"]
    assert newer["output_config"] == usual["output_config"]
    assert path == "/v1/messages" and "fallbacks" not in usual and "anthropic-beta" not in headers


def test_rejected_key_is_not_tried_again(api, make):
    claude = make()
    api.replies = [error(401, "authentication_error")]
    with pytest.raises(ClaudeError, match="API key"):
        claude.ask(REQUEST)
    with pytest.raises(ClaudeError, match="API key"):
        claude.ask(REQUEST)
    assert len(api.requests) == 1 and claude.state == "key"


def test_unknown_model(api, make):
    claude = make(model="claude-haiku-4-5")
    api.replies = [error(404, "not_found_error")]
    with pytest.raises(ClaudeError, match="model"):
        claude.ask(REQUEST)
    assert claude.state == "model"
    assert "effort" not in api.requests[0][2]["output_config"]  # that model rejects it


def test_overload_is_retried_then_reported(api, make):
    claude = make()
    api.replies = [error(529, "overloaded_error")] * 3
    with pytest.raises(ClaudeError, match="busy"):
        claude.ask(REQUEST)
    assert len(api.requests) == 3 and claude.state == "busy"
    with pytest.raises(ClaudeError, match="busy"):
        claude.ask(REQUEST)
    assert len(api.requests) == 3  # it gets a moment of peace
    claude.check()
    assert claude.state == "ok" and claude.ask(REQUEST) == ANSWER


@pytest.mark.parametrize("sign_in", ["never", "lost"])
def test_no_credentials_at_all(api, make, tmp_path, monkeypatch, sign_in):
    monkeypatch.delenv("ANTHROPIC_CONFIG_DIR", raising=False)
    if sign_in == "lost":
        monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "none"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    claude = make(key="")
    with pytest.raises(ClaudeError, match="API key"):
        claude.ask(REQUEST)
    assert api.requests == [] and claude.state == "nokey"


def test_no_connection(make, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(ClaudeError, match="reached"):
        make().ask(REQUEST)


@pytest.mark.parametrize("status, details", [(402, None), (429, {"error_code": "enforced_spend_limit_reached"})])
def test_out_of_credit(api, make, status, details):
    claude = make()
    reply = error(status, "billing_error" if status == 402 else "rate_limit_error")
    if details:
        reply[1]["error"]["details"] = details
    api.replies = [reply] * 3
    with pytest.raises(ClaudeError, match="credit"):
        claude.ask(REQUEST)
    asked = len(api.requests)
    with pytest.raises(ClaudeError, match="credit"):
        claude.ask(REQUEST)
    assert claude.state == "credit" and len(api.requests) == asked


def test_nobody_waits_for_minutes(api, make):
    claude = make()
    claude.check()
    api.headers = {"retry-after": "100"}
    api.replies = [error(429, "rate_limit_error")]
    started = time.monotonic()
    with pytest.raises(ClaudeError, match="busy"):
        claude.ask(REQUEST)
    assert time.monotonic() - started < 5 and len(api.requests) == 1


def test_the_api_explains_itself(api, make):
    claude = make()
    api.replies = [error(400, "invalid_request_error")]
    with pytest.raises(ClaudeError, match='It said: "invalid_request_error"'):
        claude.ask(REQUEST)
    assert claude.ask(REQUEST) == ANSWER


def test_the_sign_in_of_other_programs(api, monkeypatch):
    """Without a key of its own, the app uses that only if it may."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-of-another-program")
    refused, allowed = Claude("", "claude-sonnet-5", sign_in=False), Claude("", "claude-sonnet-5")
    try:
        refused.warm_up()
        refused.check()
        with pytest.raises(ClaudeError, match="no API key"):
            refused.ask(REQUEST)
        assert refused.state == "nokey" and refused._helper is None and api.requests == []
        assert allowed.ask(REQUEST) == ANSWER
    finally:
        refused.close(), allowed.close()
