"""The AI endpoint is a small server here, which answers what the test tells it to."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import SecretStr
from sqlalchemy import event, inspect, update

from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.domain.models import AiWay, Team


class Endpoint:
    """`answers` are the JSON objects, texts or HTTP errors that come next."""

    def __init__(self):
        self.answers, self.asked, self.headers, self.paths = [], [], [], []
        self.now = threading.local()  # `body`: what an answer that is a function answers

    def says(self, *answers):
        self.answers += answers

    def question(self, i=-1):
        return self.asked[i]["messages"][1]["content"]

    def line(self, name):
        """Name and number of the line with this signal in the list."""
        listed = self.question().split("Signals of the recording:")[1].splitlines()
        number = next(int(x.split("|")[0]) for x in listed if f"|{name}" in x)
        return {"signal": name, "number": number}


def _uses_the_server(_team, _args, values):
    values.setdefault("ai_way", AiWay.SERVER)


@pytest.fixture
def endpoint(monkeypatch):
    it = Endpoint()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            it.now.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            it.asked.append(it.now.body)
            it.headers.append(dict(self.headers))
            it.paths.append(self.path)
            answer = it.answers.pop(0)
            answer = answer() if callable(answer) else answer
            if isinstance(answer, (int, tuple)):
                code, text = answer if isinstance(answer, tuple) else (answer, "")
                self.send_response(code)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                self.wfile.write(text.encode())
                return
            text = answer if isinstance(answer, str) else json.dumps(answer)
            body = {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
            body["usage"] = {"prompt_tokens": 1234, "completion_tokens": 56}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    s = get_settings()
    monkeypatch.setattr(s, "ai_base_url", f"http://127.0.0.1:{server.server_port}/v1/")
    monkeypatch.setattr(s, "ai_model", "own-model")
    monkeypatch.setattr(s, "ai_api_key", SecretStr("secret"))
    # Most tests are about what is asked. By itself, no team uses the key of the server, see
    # test_ai_tokens.py.
    if inspect(get_engine()).has_table("teams"):
        with session_scope() as session:
            session.execute(update(Team).values(ai_way=AiWay.SERVER))
    event.listen(Team, "init", _uses_the_server)
    yield it
    event.remove(Team, "init", _uses_the_server)
    server.shutdown()
    server.server_close()
