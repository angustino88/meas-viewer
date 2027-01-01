"""The sign-in with GitHub for Copilot, and the program that asks Copilot"""

import asyncio
import base64
import json
import threading
import time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import API
from pydantic import SecretStr
from sqlalchemy import select
from starlette.testclient import TestClient
from test_admin import root  # noqa: F401
from test_ai_tokens import ann, ask, save, state, use  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import person

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import AiToken
from app.llm import copilot, copilot_service
from app.services.errors import ServiceError

URL = f"{API}/ai/copilot"


def given(n, lasts=8 * 3600):
    return {"access_token": f"ghu_token{n}", "refresh_token": f"ghr_{n}", "expires_in": lasts}


@pytest.fixture
def github(endpoint, monkeypatch):
    """GitHub, and Copilot at another path of the small server for the AI"""
    it = SimpleNamespace(answers=[], asked=[])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            form = self.rfile.read(int(self.headers["Content-Length"])).decode()
            assert self.path == "/login/oauth/access_token"
            it.asked.append({k: v[0] for k, v in parse_qs(form).items()})
            said = it.answers.pop(0)
            self.send_response(said if isinstance(said, int) else 200)
            self.end_headers()
            self.wfile.write(b"" if isinstance(said, int) else json.dumps(said).encode())

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(copilot, "GITHUB", f"http://127.0.0.1:{server.server_port}")
    s = get_settings()
    monkeypatch.setattr(s, "copilot_client_id", "Iv1.app")
    monkeypatch.setattr(s, "copilot_client_secret", SecretStr("app-secret"))
    monkeypatch.setattr(s, "copilot_url", s.ai_base_url.replace("/v1/", "/copilot"))
    yield it
    server.shutdown()
    server.server_close()


def begin(b, model=""):
    """What GitHub gets with the address of its page"""
    r = b.post(URL, json={"model": model}, headers={"Origin": "http://testserver"})
    assert r.status_code == 200, r.text
    page = urlsplit(r.json()["page"])
    assert page.path == "/login/oauth/authorize"
    return {k: v[0] for k, v in parse_qs(page.query).items()}


def finish(b, asked, status=200):
    r = b.post(f"{URL}/finish", json={"code": "the-code", "state": asked["state"]})
    assert r.status_code == status, r.text
    return r.json()


def signed_in(b, github, endpoint, **more):
    github.answers.append(given(1, **more))
    endpoint.says("OK")
    return finish(b, begin(b))


def test_sign_in_with_github(ann, github, endpoint):  # noqa: F811
    last = state(ann)["providers"][-1]
    assert last == {
        "name": "GitHub Copilot",
        "host": "GitHub",
        "model": "auto",
        "takes_own": True,
        "sign_in": True,
    }
    asked = begin(ann, " gpt  x ")
    assert asked["client_id"] == "Iv1.app"
    assert asked["redirect_uri"] == "http://testserver/github"
    assert state(ann)["own"] is None and not github.asked

    github.answers.append(given(1))
    endpoint.says("OK", {"x": 1})
    now = finish(ann, asked)
    (form,) = github.asked
    assert form["code"] == "the-code" and form["client_secret"] == "app-secret"
    assert form["redirect_uri"] == "http://testserver/github"
    hashed = base64.urlsafe_b64encode(sha256(form["code_verifier"].encode()).digest())
    assert asked["code_challenge"] == hashed.decode().rstrip("=")
    assert form["code_verifier"] not in str(asked), "GitHub only gets its hash at first"
    assert now["uses"] == "own" and now["own"]["provider"] == "GitHub Copilot"
    assert now["own"]["model"] == "gpt x" and now["own"]["ending"] == ""
    ask(ann)
    for i in (-1, -2):  # the try, and the question
        assert endpoint.paths[i] == "/copilot/chat/completions"
        assert endpoint.headers[i]["Authorization"] == "Bearer ghu_token1"
        assert endpoint.asked[i]["model"] == "gpt x"
    with session_scope() as s:
        kept = s.scalar(select(AiToken.token))
    assert "ghu_" not in kept and "ghr_" not in kept

    # Another model without another sign-in, and back from the token of the server
    endpoint.says("OK")
    assert save(ann, token="", provider="GitHub Copilot")["own"]["model"] == ""
    assert endpoint.asked[-1]["model"] == "auto"
    assert endpoint.headers[-1]["Authorization"] == "Bearer ghu_token1"
    use(ann, False)
    assert use(ann, True)["uses"] == "own"


def test_what_does_not_work(ann, github, endpoint, monkeypatch):  # noqa: F811
    bob, _ = person("Bob")
    asked = begin(ann)
    assert "did not begin in this browser" in finish(bob, asked, 409)["detail"]
    with monkeypatch.context() as m:
        m.setattr(copilot, "TIME", -1)
        finish(ann, asked, 409)
    assert not github.asked
    for error, status in (("bad_verification_code", 409), ("incorrect_client_credentials", 502)):
        github.answers.append({"error": error})
        finish(ann, asked, status)
    github.answers += [404, 503]  # no such app
    finish(ann, asked, 502)
    finish(ann, asked, 502)
    # An account without Copilot
    github.answers.append(given(1))
    endpoint.says(403)
    assert "may not use GitHub Copilot" in finish(ann, asked, 502)["detail"]
    assert state(ann)["own"] is None
    # A token cannot be entered for it, and that of another AI does not go there.
    assert "Sign in with GitHub" in save(ann, 400, provider="GitHub Copilot")["detail"]
    endpoint.says("OK")
    save(ann)
    assert "Sign in" in save(ann, 400, token="", provider="GitHub Copilot")["detail"]

    assert ann.post(URL, json={}).status_code == 400, "no browser"
    evil = ann.post(URL, json={}, headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    monkeypatch.setattr(get_settings(), "copilot_client_id", "")
    assert ann.post(URL, json={}, headers={"Origin": "http://testserver"}).status_code == 404
    assert all(x["name"] != "GitHub Copilot" for x in state(ann)["providers"])


def test_the_token_is_renewed_once(ann, github, endpoint):  # noqa: F811
    signed_in(ann, github, endpoint, lasts=60)  # ends soon
    github.answers.append(given(2))
    endpoint.says({"x": 1}, {"x": 2})
    ask(ann)
    assert endpoint.headers[-1]["Authorization"] == "Bearer ghu_token2"
    assert github.asked[-1]["refresh_token"] == "ghr_1"
    ask(ann)
    assert endpoint.headers[-1]["Authorization"] == "Bearer ghu_token2"
    assert not github.answers and len(github.asked) == 2


def test_a_token_that_cannot_be_renewed(ann, github, endpoint):  # noqa: F811
    signed_in(ann, github, endpoint, lasts=60)
    github.answers.append(503)
    endpoint.says({"x": 1})
    ask(ann)
    assert endpoint.headers[-1]["Authorization"] == "Bearer ghu_token1", "it still works"
    signed_in(ann, github, endpoint, lasts=-1)
    github.answers.append({"error": "bad_refresh_token"})
    with pytest.raises(ServiceError, match="Sign in again under your name"):
        ask(ann)


def test_the_check_of_the_settings(github):
    for error in ("bad_verification_code", "incorrect_client_credentials"):
        github.answers.append({"error": error})
    copilot.check()
    with pytest.raises(ServiceError, match="does not accept"):
        copilot.check()


def test_settings():
    def check(**more):
        more = {"copilot_client_id": "Iv1.app", "copilot_client_secret": "x", **more}
        Settings(_env_file=None, **more).check_ai()

    check()
    check(copilot_url="https://copilot.example.com")
    for url in ("http://copilot.example.com", "ftp://copilot", ""):
        with pytest.raises(RuntimeError, match="COPILOT_URL"):
            check(copilot_url=url)
    with pytest.raises(RuntimeError, match="COPILOT_CLIENT_SECRET"):
        check(copilot_client_secret="")
    with pytest.raises(RuntimeError, match="another name"):
        x = {"name": "GitHub copilot", "url": "https://a.example/v1", "model": "m"}
        check(ai_providers=[x])


# The program that asks Copilot, with a made SDK


class Session:
    def __init__(self, sdk):
        self.sdk = sdk

    def on(self, note):
        self.note = note

    async def send_and_wait(self, question, response_schema, timeout):
        self.sdk.asked.append((question, response_schema))
        for kind, data in self.sdk.events:
            self.note(SimpleNamespace(type=SimpleNamespace(value=kind), data=data))
        if self.sdk.slow:
            await asyncio.sleep(self.sdk.slow)
        if self.sdk.error:
            raise self.sdk.error
        return SimpleNamespace(data=SimpleNamespace(content='{"x": 1}'))


@pytest.fixture
def sdk(monkeypatch):
    it = SimpleNamespace(asked=[], made=[], events=[], error=None, slow=0, stopped=0)

    class Client:
        async def start(self):
            pass

        async def create_session(self, **settings):
            it.made.append(settings)
            return Session(it)

        async def force_stop(self):
            it.stopped += 1

    monkeypatch.setattr(copilot_service, "_client", lambda _home: Client())
    it.browser = TestClient(copilot_service.app)
    return it


def chat(sdk, token="ghu_1"):
    schema = {"type": "object"}
    return sdk.browser.post(
        "/chat/completions",
        headers={"Authorization": f"Bearer {token}"} if token else {},
        json={
            "model": "auto",
            "messages": [
                {"role": "system", "content": "Rules"},
                {"role": "user", "content": "Question"},
            ],
            "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
        },
    )


def test_the_program_gives_copilot_no_tools(sdk):
    used = {"input_tokens": 10, "output_tokens": 5, "finish_reason": "stop", "model": "gpt"}
    sdk.events = [("assistant.usage", SimpleNamespace(**used))]
    said = chat(sdk).json()
    assert said["choices"][0]["message"]["content"] == '{"x": 1}'
    assert said["usage"] == {"prompt_tokens": 10, "completion_tokens": 5}
    assert sdk.asked == [("Question", {"type": "object"})]
    (made,) = sdk.made
    assert made["tools"] == {"available_tools": []}
    assert made["system_message"] == {"mode": "replace", "content": "Rules"}
    assert made["github"] == {"token": "ghu_1", "telemetry_enabled": False}
    assert sdk.stopped == 1, "nothing is left for the next one"
    assert chat(sdk, token="").status_code == 401
    wrong = sdk.browser.post("/chat/completions", headers={"Authorization": "a b"}, json=[])
    assert wrong.status_code == 401
    assert len(sdk.made) == 1


def failed(text="", **data):
    e = Exception(text)
    e.data = data
    return e


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (failed("Failed to fetch Copilot user info: 401 Unauthorized"), 401),
        (failed("Failed to fetch Copilot user info: 404 Not Found"), 403),
        (failed("Failed to fetch Copilot user info: 403 Forbidden"), 403),
        (failed(statusCode=402), 402),
        (failed(statusCode=500), 502),
        (failed("model resolution leaf failed"), 404),
        (TimeoutError(), 504),
        (RuntimeError("?"), 502),
    ],
)
def test_the_program_says_what_is_wrong(sdk, error, code, caplog):
    sdk.error = error
    assert chat(sdk, token="ghu_secret").status_code == code
    assert sdk.stopped == 1 and "ghu_secret" not in caplog.text and "Question" not in caplog.text


def test_the_program_does_not_try_for_minutes(sdk):
    sdk.slow = 60
    again = SimpleNamespace(reason="rate_limit")
    sdk.events = [("assistant.turn_retry", again)] * 3
    start = time.monotonic()
    assert chat(sdk).status_code == 429
    assert time.monotonic() - start < 5 and sdk.stopped == 1
