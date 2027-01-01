"""Own tokens of people for the AI endpoint, and the limit of a day for that of the server"""

import logging
from datetime import timedelta

import pytest
from conftest import API, upload_ready
from pydantic import SecretStr
from sqlalchemy import select
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import me, person

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import AiToken, AiUsageDay, Base, UserSession, utcnow
from app.llm import ai, ai_tokens, ai_usage
from app.services import auth, maintenance, usage
from app.services.errors import ServiceError

URL = f"{API}/ai/token"
TOKEN = "sk-own-0123456789-abcd"


class Said(ai.Answer):
    x: int


@pytest.fixture
def ann(root):  # noqa: F811
    return person("Ann")[0]


def save(b, status=200, **body):
    r = b.put(URL, json={"token": TOKEN, **body})
    assert r.status_code == status, r.text
    return r.json()


def state(b):
    return b.get(f"{API}/ai").json()


def ask(b):
    return ai.ask("", "", Said, ai.Asker(me(b), "find", b.cookies.get(auth.COOKIE)))


def key_of(endpoint):
    return endpoint.headers[-1]["Authorization"], endpoint.asked[-1]["model"]


def test_own_and_common_token_side_by_side(ann, endpoint):
    bob, _ = person("Bob")
    now = state(ann)
    assert now["available"] and now["own"] is None and now["model"] == "own-model"
    assert now["own_allowed"] and now["hours"] == 12 and now["day"] is None
    assert now["host"].startswith("127.0.0.1:") and "secret" not in str(now)

    endpoint.says("OK")
    own = save(ann, token=f" Bearer {TOKEN}\n", model=" better  model ")["own"]
    assert (own["ending"], own["model"], own["used"]) == ("abcd", "better model", True)
    assert not own["outdated"] and own["used_at"] is None and own["until"] > utcnow().isoformat()
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "better model"), "it was tried"

    endpoint.says({"x": 1}, {"x": 2}, {"x": 3}, {"x": 4})
    ask(ann)
    assert key_of(endpoint) == (f"Bearer {TOKEN}", "better model")
    assert state(ann)["own"]["used_at"]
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
    assert state(ann)["own"] is None
    assert ann.put(f"{URL}/used", json={"used": True}).status_code == 404
    assert save(ann, 400, token="")["detail"] == "Enter your token."


def test_people_see_what_their_own_token_has_used(ann, endpoint):
    bob, _ = person("Bob")

    def used(b, **params):
        r = b.get(f"{API}/ai/usage", params=params)
        assert r.status_code == 200, r.text
        return r.json()

    today = usage.today()
    empty = used(ann)
    assert (empty["days"], empty["since"], empty["uses"]) == (30, None, [])
    assert [(x["day"], x["questions"]) for x in empty["history"]] == [(str(today), 0)]

    endpoint.says("OK", {"x": 1}, {"x": 2}, {"x": 3})
    save(ann, model="better")
    ask(ann)  # with the own token
    ann.put(f"{URL}/used", json={"used": False})
    ask(ann)  # these two with that of the server
    ask(bob)
    one = {"failed": 0, "uncounted": 0, "prompt_tokens": 1000, "answer_tokens": 50, "seconds": 2.5}
    own = f"other{ai_usage.OWN}"
    with session_scope() as s:
        for ago in (3, 60):
            day = today - timedelta(days=ago)
            for who in (me(ann), me(bob)):
                row = {"day": day, "user_id": who, "kind": "assistant", "model": own}
                s.add(AiUsageDay(**row, questions=4, **one))
    mine = used(ann)
    assert mine["since"] == str(today - timedelta(days=60))
    assert [(x["day"], x["questions"]) for x in mine["history"]] == [
        (str(today - timedelta(days=3)), 4), (str(today), 1),
    ]  # fmt: skip
    assert [(x["kind"], x["model"], x["questions"]) for x in mine["uses"]] == [
        ("assistant", "other", 4), ("find", "better", 1),
    ]  # fmt: skip
    assert mine["history"][0]["prompt_tokens"] == 1000
    assert used(ann, days=90)["uses"][0]["questions"] == 8
    # It stays when the token is deleted, which every sign-out does.
    assert ann.delete(URL).status_code == 204
    assert used(ann) == mine
    assert ann.get(f"{API}/ai/usage", params={"days": 0}).status_code == 422


def test_a_worker_knows_who_uses_an_own_token(ann, endpoint):
    """It cannot open the token, so it leaves the work to the browser of this person."""
    bob, _ = person("Bob")

    def who():
        with session_scope() as s:
            return ai_tokens.who_use_them(s, [me(ann), me(bob)])

    assert who() == set()
    endpoint.says("OK")
    save(ann)
    assert who() == {me(ann)}
    ann.put(f"{URL}/used", json={"used": False})
    assert who() == set()


def test_the_requests_of_a_browser_use_its_token(ann, endpoint, samples):
    """Through the API: the cookie of the request opens the token."""
    mid = upload_ready(ann, samples / "sample.asc")["id"]
    endpoint.says("OK", {"found": []})
    save(ann)
    r = ann.post(f"{API}/measurements/{mid}/ai/find", json={"text": "how fast", "where": ""})
    assert r.status_code == 200, r.text
    assert key_of(endpoint)[0] == f"Bearer {TOKEN}"


def test_the_token_is_never_told(ann, endpoint, caplog):
    caplog.set_level(logging.DEBUG)
    endpoint.says("OK", (401, f"wrong key {TOKEN}"))
    assert TOKEN not in str(save(ann))
    with pytest.raises(ServiceError, match="refused your own token"):
        ask(ann)
    assert len(endpoint.asked) == 2, "the key of the server is not used instead"
    assert TOKEN not in caplog.text
    cookie = ann.cookies.get(auth.COOKIE)
    assert cookie not in repr(ai.Asker("x", "find", cookie))


def test_the_server_alone_cannot_open_it(ann, endpoint):
    """Neither the database nor a file has the cookie, or a key."""
    files = set(get_settings().data_dir.rglob("*"))
    endpoint.says("OK")
    save(ann)
    cookie = ann.cookies.get(auth.COOKIE)
    with session_scope() as s:
        everything = str([s.execute(select(x)).all() for x in Base.metadata.sorted_tables])
    assert "abcd" in everything, "with the row of the token"
    assert TOKEN not in everything and cookie not in everything
    assert not any("key" in x.name for x in set(get_settings().data_dir.rglob("*")) - files)
    # The hash of another sign-in does not help
    with session_scope() as s:
        s.get(AiToken, auth.hash_of(cookie)).token = "gAAAAAB" + "x" * 93
    with pytest.raises(ServiceError, match="cannot be read any more"):
        ask(ann)


def test_it_is_gone_after_the_sign_out(root, endpoint):  # noqa: F811
    oid = "11111111-2222-3333-4444-555555555555"
    one, other = sign_in(oid=oid), sign_in(oid=oid)
    assert me(one) == me(other)
    endpoint.says("OK", "OK")
    save(one)
    assert state(other)["own"] is None, "each browser has its own"
    save(other)
    hashes = [auth.hash_of(x.cookies.get(auth.COOKIE)) for x in (one, other)]
    one.post(f"{API}/auth/logout")
    with session_scope() as s:
        assert [s.get(AiToken, x) is None for x in hashes] == [True, False]
        s.get(UserSession, hashes[1]).expires_at = utcnow() - timedelta(minutes=1)
    assert other.get(f"{API}/ai").status_code == 401
    maintenance.run()
    with session_scope() as s:
        assert s.get(AiToken, hashes[1]) is None


def test_a_token_that_does_not_work_is_not_kept(ann, endpoint):
    endpoint.says(401, 402, 404, 429)
    for words in ("refused your own token", "no credit", "does not know this model", "limit of"):
        assert words in save(ann, 502)["detail"]
    for wrong in ("two words", "line\r\nX-Other: 1", "schlüssel", "x" * 5000):
        r = save(ann, 400, token=wrong)
        assert "This is no token" in r["detail"] and wrong not in str(r)
    assert state(ann)["own"] is None and len(endpoint.asked) == 4
    # Of a short token, not even the end is shown.
    endpoint.says("OK")
    assert save(ann, token="short")["own"]["ending"] == ""


def test_a_token_only_goes_to_the_address_it_was_entered_for(ann, endpoint, monkeypatch):
    endpoint.says("OK")
    save(ann)
    s = get_settings()
    monkeypatch.setattr(s, "ai_base_url", s.ai_base_url.replace("/v1", "/v2"))
    assert state(ann)["own"]["outdated"]
    with pytest.raises(ServiceError, match="another address now"):
        ask(ann)
    assert "another address" in save(ann, 409, token="")["detail"]
    assert len(endpoint.asked) == 1
    endpoint.says("OK")
    assert not save(ann)["own"]["outdated"]


def test_only_over_https(ann, endpoint, monkeypatch):
    def at(address):
        monkeypatch.setattr(get_settings(), "ai_base_url", address)
        return state(ann)["own_allowed"]

    endpoint.says("OK")
    save(ann)
    for address in ("https://ai.example.com/v1", "http://localhost:1/v1", "http://[::1]:1/v1"):
        assert at(address), address
    for address in ("http://ai.example.com/v1", "http://10.0.0.1/v1", "http://localhost.evil.com"):
        assert not at(address), address
        assert "need an AI with HTTPS" in save(ann, 403)["detail"]
        with pytest.raises(ServiceError, match="need an AI with HTTPS"):
            ask(ann)
    assert len(endpoint.asked) == 1


def test_who_may_have_one(ann, endpoint, monkeypatch):
    visitor, _ = person("Vic", role=None)
    assert visitor.put(URL, json={"token": TOKEN}).status_code == 403
    assert state(visitor) == {
        "available": False, "model": "", "host": "", "own_allowed": False, "hours": 0,
        "own": None, "day": None, "source_code": "off",
    }  # fmt: skip
    # The server has no key itself
    monkeypatch.setattr(get_settings(), "ai_api_key", SecretStr(""))
    endpoint.says("OK", {"x": 1})
    save(ann)
    ask(ann)
    assert key_of(endpoint)[0] == f"Bearer {TOKEN}"


def test_the_limit_of_a_day(ann, endpoint, monkeypatch):
    bob, _ = person("Bob")
    monkeypatch.setattr(get_settings(), "ai_day_tokens", 2000)
    assert state(ann)["day"] == {"used": 0, "limit": 2000}
    endpoint.says({"x": 1}, {"x": 2}, {"x": 3}, "OK", {"x": 4})
    ask(ann)
    assert state(ann)["day"]["used"] == 1234 + 56
    ask(ann)  # a question that has begun is not cut off
    with pytest.raises(ServiceError, match="your 2,000 tokens .* enter your own token") as e:
        ask(ann)
    assert e.value.status == 429 and len(endpoint.asked) == 2
    ask(bob)
    # The own token has no limit here, and does not count.
    save(ann)
    ask(ann)
    assert state(ann)["day"]["used"] == 2 * (1234 + 56)
    monkeypatch.setattr(ai_usage, "today", lambda: utcnow().date() + timedelta(days=1))
    assert state(ann)["day"]["used"] == 0


def test_the_limit_without_own_tokens(ann, endpoint, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_day_tokens", 1000)
    endpoint.says({"x": 1})
    ask(ann)
    monkeypatch.setattr(get_settings(), "ai_base_url", "http://ai.example.com/v1")
    with pytest.raises(ServiceError, match="To go on, wait until tomorrow"):
        ask(ann)
