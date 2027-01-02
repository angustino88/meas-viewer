"""The number of each request, and the numbers for a monitoring system."""

import logging
import os
import subprocess
import sys

import pytest
from conftest import API
from pydantic import SecretStr
from test_auth import browser, entra  # noqa: F401

from app.core.config import Settings, get_settings
from app.main import app

TOKEN = "t" * 32


@pytest.fixture
def broken():
    """An endpoint with a mistake"""

    @app.get("/api/broken/{name}", include_in_schema=False)
    def fail(name: str):
        logging.getLogger("app.test").info("working on it")
        raise ValueError("secret detail")

    yield "/api/broken/x"
    app.router.routes.pop()


def test_each_answer_has_a_number(client):
    seen = {client.get("/api/health").headers["x-request-id"] for _ in range(3)}
    assert len(seen) == 3
    given = client.get("/api/health", headers={"X-Request-ID": "abc-12345"})
    assert given.headers["x-request-id"] == "abc-12345", "from nginx"
    for bad in ("short", "x" * 65, "12345678 ERROR forged"):
        r = client.get("/api/health", headers={"X-Request-ID": bad})
        assert r.headers["x-request-id"] not in (bad, ""), "it goes into the log"


def test_people_see_the_number_of_a_mistake(client, broken, caplog):
    r = client.get(broken, headers={"X-Request-ID": "0123456789abcdef"})
    assert r.status_code == 500 and "01234567." in r.json()["detail"]
    assert "secret" not in r.text
    assert "secret detail" in caplog.text, "the log has the reason"


def test_the_number_is_in_the_log():
    """In a process of its own, because pytest has handlers of its own."""
    code = """
import logging
from fastapi.testclient import TestClient
from app.main import app
@app.get("/api/x")
def x(): logging.getLogger("a").info("from a thread"); raise ValueError("why")
c = TestClient(app)
c.get("/api/x", headers={"X-Request-ID": "abcdefgh1"})
"""
    env = {**os.environ}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    lines = [x for x in r.stderr.splitlines() if "abcdefgh1" in x]
    assert any("from a thread" in x for x in lines), r.stderr
    assert any("GET /api/x failed" in x for x in lines)


def test_metrics_need_their_token(client, monkeypatch):
    def ask(token=None):
        headers = {"Authorization": f"Bearer {token}".encode("latin-1")} if token else {}
        return client.get("/api/metrics", headers=headers)

    assert ask().status_code == ask(TOKEN).status_code == 404, "not without the setting"
    monkeypatch.setattr(get_settings(), "metrics_token", SecretStr(TOKEN))
    assert ask().status_code == ask("wrong").status_code == ask("ü").status_code == 401
    assert ask(TOKEN).status_code == 200


def test_metrics(client, blf, monkeypatch):
    monkeypatch.setattr(get_settings(), "metrics_token", SecretStr(TOKEN))
    client.get(f"{API}/measurements/{blf['id']}")
    client.get("/api/nothing/here")
    client.request("STRANGE", "/api/health")
    text = client.get("/api/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).text
    route = 'route="/measurements/{measurement_id}"'
    assert any(route in x and 'status="2xx"' in x for x in text.splitlines()), text[:3000]
    assert blf["id"] not in text and "nothing" not in text and "STRANGE" not in text
    assert 'meadas_part_state{part="disk"} 0.0' in text
    assert 'meadas_jobs{queue="heavy",state="waiting"}' in text
    assert "meadas_disk_free_bytes" in text and "test@example.com" not in text


def test_numbers_of_several_processes(tmp_path):
    """Each request reaches another process, and any of them can be asked."""
    env = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": str(tmp_path / "new")}
    code = "from app.core import metrics as m; m.note_request('GET', '/a', 200, 0.1);"
    for _ in range(3):
        command = [sys.executable, "-c", code + "print(m.of_requests().decode())"]
        text = subprocess.run(command, env=env, capture_output=True, text=True, check=True).stdout
    assert 'meadas_http_request_seconds_count{method="GET",route="/a",status="2xx"} 3.0' in text


def test_no_values_of_other_processes_stay(tmp_path):
    """Else an alarm would go on after another process has seen that all is good again."""
    env = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": str(tmp_path), "METRICS_TOKEN": TOKEN}
    env["DATABASE_URL"] = f"sqlite:///{tmp_path}/new.db"
    code = f"""
from fastapi.testclient import TestClient
from app.core.db import get_engine
from app.domain.models import Base
from app.main import app
Base.metadata.create_all(get_engine())
get = lambda: TestClient(app).get("/api/metrics", headers={{"Authorization": "Bearer {TOKEN}"}})
get()
print(get().text)
"""
    for _ in range(2):
        command = [sys.executable, "-c", code]
        text = subprocess.run(command, env=env, capture_output=True, text=True, check=True).stdout
    assert text.count('meadas_part_state{part="disk"}') == 1 and "pid=" not in text


def test_a_short_token_is_refused():
    with pytest.raises(RuntimeError, match="METRICS_TOKEN"):
        Settings(metrics_token="short").check_metrics()
    Settings(metrics_token=TOKEN).check_metrics()


def test_the_list_of_endpoints_needs_a_login(client, entra):  # noqa: F811
    for path in ("/api/docs", "/api/openapi.json"):
        assert client.get(path).status_code == 200
        assert browser().get(path).status_code == 401
