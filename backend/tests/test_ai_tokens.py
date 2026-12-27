"""Own tokens of people for the AI endpoint"""

import logging

import pytest
from conftest import API
from pydantic import SecretStr
from sqlalchemy import select, text
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra  # noqa: F401
from test_workspaces import me, person

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import AiUsageDay, User
from app.services import ai, ai_tokens
from app.services.errors import ServiceError

URL = f"{API}/ai/token"
TOKEN = "sk-own-0123456789-abcd"


class Said(ai.Answer):
    x: int


@pytest.fixture
def ann(root):  # noqa: F811
    b, _ = person("Ann")
    with session_scope() as s:
        s.get_one(User, me(b)).role = "member"
    return b


def save(b, status=200, **body):
    r = b.put(URL, json={"token": TOKEN, **body})
    assert r.status_code == status, r.text
    return r.json()


def ask(b):
    return ai.ask("", "", Said, ai.Asker(me(b), "find"))


def key_of(endpoint):
    return endpoint.headers[-1]["Authorization"], endpoint.asked[-1]["model"]


def test_own_and_common_token_side_by_side(ann, endpoint):
    bob, _ = person("Bob")
    state = ann.get(f"{API}/ai").json()
    assert state["available"] and state["own"] is None and state["model"] == "own-model"
    assert state["host"].startswith("127.0.0.1:") and "secret" not in str(state)

    endpoint.says("OK")
    state = save(ann, token=f" Bearer {TOKEN}\n", model=" better  model ")
    assert state["own"] == {
        "ending": "abcd", "model": "better model", "used": True, "outdated": False
    }  # fmt: skip
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "better model"), "it was tried"

    endpoint.says({"x": 1}, {"x": 2}, {"x": 3}, {"x": 4})
    ask(ann)
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "better model")
    ask(bob)
    assert key_of(endpoint) == ("Bearer secret", "own-model"), "only for the owner"
    assert not ann.put(f"{URL}/used", json={"used": False}).json()["own"]["used"]
    ask(ann)
    assert key_of(endpoint) == ("Bearer secret", "own-model")
    assert ann.put(f"{URL}/used", json={"used": True}).json()["own"]["used"]
    ask(ann)
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "better model")
    with session_scope() as s:
        rows = s.execute(
            select(AiUsageDay.model, AiUsageDay.questions).where(AiUsageDay.user_id == me(ann))
        ).all()
    assert dict(map(tuple, rows)) == {"better model (own token)": 2, "own-model": 1}

    # Another model without entering the token again
    endpoint.says("OK")
    assert save(ann, token="", model="")["own"]["model"] == ""
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "own-model")
    assert ann.delete(URL).status_code == 204
    assert ann.get(f"{API}/ai").json()["own"] is None
    assert ann.put(f"{URL}/used", json={"used": True}).status_code == 404
    assert save(ann, 400, token="")["detail"] == "Enter your token."


def test_the_token_is_never_told(ann, endpoint, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    endpoint.says("OK", (401, f"wrong key {TOKEN}"))
    assert TOKEN not in str(save(ann))
    with pytest.raises(ServiceError, match="refused your own token"):
        ask(ann)
    assert len(endpoint.asked) == 2, "the key of the server is not used instead"
    assert TOKEN not in caplog.text
    with session_scope() as s:
        row = s.execute(text("SELECT * FROM ai_tokens")).one()
        assert TOKEN not in str(row)
    key = get_settings().data_dir / "ai-tokens.key"
    assert key.stat().st_mode & 0o077 == 0, "only for the user of the server"
    # With another key, for example after the file was lost
    ai_tokens._cipher.cache_clear()
    old = key.read_bytes()
    key.unlink()
    with pytest.raises(ServiceError, match="cannot be read any more"):
        ask(ann)
    key.write_bytes(old)
    ai_tokens._cipher.cache_clear()


def test_a_token_that_does_not_work_is_not_saved(ann, endpoint):
    endpoint.says(401, 402, 404, 429)
    for words in ("refused your own token", "no credit", "does not know this model", "limit of"):
        assert words in save(ann, 502)["detail"]
    for wrong in ("two words", "line\r\nX-Other: 1", "schlüssel", "x" * 5000):
        r = save(ann, 400, token=wrong)
        assert "This is no token" in r["detail"] and wrong not in str(r)
    assert ann.get(f"{API}/ai").json()["own"] is None and len(endpoint.asked) == 4
    # Of a short token, not even the end is shown.
    endpoint.says("OK")
    assert save(ann, token="short")["own"]["ending"] == ""


def test_a_token_only_goes_to_the_address_it_was_entered_for(ann, endpoint, monkeypatch):
    endpoint.says("OK")
    save(ann)
    s = get_settings()
    monkeypatch.setattr(s, "ai_base_url", s.ai_base_url.replace("/v1", "/v2"))
    assert ann.get(f"{API}/ai").json()["own"]["outdated"]
    with pytest.raises(ServiceError, match="another address now"):
        ask(ann)
    assert "another address" in save(ann, 409, token="")["detail"]
    assert len(endpoint.asked) == 1
    endpoint.says("OK")
    assert not save(ann)["own"]["outdated"]


def test_who_may_have_one(ann, endpoint, monkeypatch):
    visitor, _ = person("Vic", role=None)
    assert visitor.put(URL, json={"token": TOKEN}).status_code == 403
    assert visitor.get(f"{API}/ai").json() == {
        "available": False, "model": "", "host": "", "own": None
    }  # fmt: skip
    # The server has no key itself
    monkeypatch.setattr(get_settings(), "ai_api_key", SecretStr(""))
    endpoint.says("OK", {"x": 1})
    save(ann)
    ask(ann)
    assert key_of(endpoint)[0] == f"Bearer {TOKEN}"
