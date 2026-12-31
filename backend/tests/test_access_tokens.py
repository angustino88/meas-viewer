"""Own tokens for Jira, GitHub and Bitbucket, also those that people keep for all browsers"""

import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import API
from fake_jira import SITE, TOKEN
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from test_admin import root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_jira import cloud, enter, own, ticket  # noqa: F401
from test_repositories import GITHUB, listed, repository, server  # noqa: F401
from test_workspaces import me, person

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import AccessToken, Base, User, utcnow
from app.services import access_tokens, git, repositories
from app.services.cleanup import cleanup
from app.services.errors import ServiceError

URL = f"{API}/tokens"
READS = "github_pat_made_up_only_reads"
KEY = "a-made-up-key-with-more-than-32-characters"


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(get_settings(), "token_key", SecretStr(KEY))


@pytest.fixture
def rights(monkeypatch):
    """What each token may do. Returns what was asked: (address, what)"""
    there = {READS: ("read",), "github_pat_writes": ("read", "write"), "bitbucket_reads": ("read",)}
    asked = []

    def may(address, user, token, what):
        asked.append((address, what))
        return what in there.get(token, ())

    monkeypatch.setattr(repositories, "may", may)
    return asked


def save(b, status=200, host="github.com", repository=GITHUB, token=READS, **body):  # noqa: F811
    body = {"service": "git", "address": host, "repository": repository, "token": token, **body}
    r = b.put(URL, json=body)
    assert r.status_code == status, r.text
    return r.json()


def of(b, host="github.com"):
    return next(x for x in b.get(URL).json()["servers"] if x["address"] == host)


KEEP = {"keep": True, "agreed": True}
ANN = "0b7a4a52-6a3e-4a0c-9f0a-2f4c1f6f0a11"  # the same account in each browser


def ann_again():
    return sign_in("Ann", oid=ANN)


@pytest.fixture(autouse=True)
def nothing_stays(request):
    yield
    if not {"root", "client"} & set(request.fixturenames):
        return  # there is perhaps no database yet
    with session_scope() as s:
        s.execute(delete(AccessToken))


def test_settings():
    Settings(token_key="", _env_file=None).check_tokens()
    Settings(token_key="x" * 32, _env_file=None).check_tokens()
    with pytest.raises(RuntimeError, match="TOKEN_KEY"):
        Settings(token_key="short", _env_file=None).check_tokens()


def test_nothing_is_kept_without_the_key_or_the_agreement(root, rights, monkeypatch):  # noqa: F811
    ann = person("Ann")[0]
    assert of(ann)["can_keep"] is False
    save(ann, 403, **KEEP)
    monkeypatch.setattr(get_settings(), "token_key", SecretStr(KEY))
    assert of(ann)["can_keep"] is True
    assert "Agree" in save(ann, 400, keep=True)["detail"]
    assert rights == [] and of(ann)["own"] is None


def test_one_token_for_all_browsers_until_it_is_deleted(entra, root, key, rights, server):  # noqa: F811
    ann, bob = ann_again(), person("Bob")[0]
    save(ann, **KEEP)
    ann.post(f"{API}/auth/logout")
    again = ann_again()
    x = of(again)["own"]
    assert (x["kept"], x["until"], x["works"], x["ending"]) == (True, None, True, "eads")
    listed(again, GITHUB)
    assert server[0][2] == READS
    assert of(bob)["own"] is None
    listed(bob, GITHUB)
    assert server[-1][2] == "", "nobody else can use it"
    listed(again, GITHUB, token="typed")
    assert server[-1][2] in ("typed", READS) and ("typed" in {x[2] for x in server})
    other = ann_again()
    r = other.delete(URL, params={"service": "git", "address": "github.com"})
    assert r.status_code == 204 and of(again)["own"] is None


def test_until_the_sign_out_only_in_this_browser(root, rights, server):  # noqa: F811
    ann, elsewhere = ann_again(), ann_again()
    save(ann)
    assert of(ann)["own"]["kept"] is False and of(ann)["own"]["until"]
    assert of(elsewhere)["own"] is None
    listed(ann, GITHUB)
    assert server[0][2] == READS
    ann.post(f"{API}/auth/logout")
    with session_scope() as s:
        assert s.scalars(select(AccessToken)).all() == []


def test_only_tokens_that_can_only_read(root, key, rights):  # noqa: F811
    ann = person("Ann")[0]
    for more in ({}, KEEP):
        assert "can also write" in save(ann, 400, token="github_pat_writes", **more)["detail"]
        assert "fine-grained" in save(ann, 400, token="ghp_classic", **more)["detail"]
        assert "may not read it" in save(ann, 400, token="github_pat_other", **more)["detail"]
        save(ann, 400, repository="", **more)
        assert "not on github.com" in save(
            ann, 400, repository="https://bitbucket.org/owner/name", **more)["detail"]  # fmt: skip
    assert of(ann)["own"] is None
    save(ann, 404, host="evil.example.com", repository="https://evil.example.com/a/b")
    there = "https://bitbucket.org/owner/name"
    save(ann, host="bitbucket.org", repository=there, token="bitbucket_reads", **KEEP)
    assert of(ann, "bitbucket.org")["own"]["kept"]


def test_a_saved_token_is_not_used_when_it_can_write_there(
    root, key, rights, server, monkeypatch  # noqa: F811
):  # fmt: skip
    ann = person("Ann")[0]
    save(ann, **KEEP)
    monkeypatch.setattr(repositories, "may", lambda *_: True)
    assert "can also write" in listed(ann, GITHUB, status=400)["detail"]
    assert server == []
    # One that may not read this repository is left out. Everybody can perhaps read it.
    monkeypatch.setattr(repositories, "may", lambda *_: False)
    listed(ann, GITHUB)
    assert server[0][2] == ""


def test_the_database_opens_nothing(root, key, rights, monkeypatch, caplog):  # noqa: F811
    ann, bob = person("Ann")[0], person("Bob")[0]
    save(ann, **KEEP)
    with session_scope() as s:
        rows = [str(dict(r._mapping)) for t in Base.metadata.sorted_tables
                for r in s.execute(select(t))]  # fmt: skip
        assert not any(READS in x or KEY in x for x in rows) and READS not in caplog.text
        row = s.scalars(select(AccessToken)).one()
        about = {c.key: getattr(row, c.key) for c in AccessToken.__table__.columns}
        mine = me(bob)
        # Somebody who can write into the database gives the line to Bob, or to another server.
        x = access_tokens.Server("git", "github.com")
        s.add(AccessToken(**about | {"id": access_tokens._id(mine, None, x), "user_id": mine}))
        x = access_tokens.Server("git", "bitbucket.org")
        new = {"id": access_tokens._id(row.user_id, None, x), "address": "bitbucket.org"}
        s.add(AccessToken(**about | new))
    assert of(bob)["own"]["works"] is False
    assert of(ann, "bitbucket.org")["own"]["works"] is False
    assert of(ann)["own"]["works"] is True
    monkeypatch.setattr(get_settings(), "token_key", SecretStr("another key" * 5))
    assert of(ann)["own"]["works"] is False


def test_another_agreement_asks_again(root, key, rights, monkeypatch):  # noqa: F811
    ann = person("Ann")[0]
    save(ann, **KEEP)
    monkeypatch.setattr(access_tokens, "TERMS", 2)
    assert of(ann)["own"]["works"] is False
    save(ann, **KEEP)
    assert of(ann)["own"]["works"] is True


def test_what_nobody_uses_is_deleted(root, key, rights):  # noqa: F811
    people = {name: person(name)[0] for name in ("Ann", "Bob", "Carla")}
    for b in people.values():
        save(b, **KEEP)
    with session_scope() as s:
        ids = {name: me(b) for name, b in people.items()}
        old = utcnow() - timedelta(days=91)
        s.execute(update(AccessToken).where(AccessToken.user_id == ids["Ann"]).values(used_at=old))
        s.execute(update(User).where(User.id == ids["Bob"]).values(active=False))
    cleanup()
    with session_scope() as s:
        assert s.scalars(select(AccessToken.user_id)).all() == [ids["Carla"]]
        s.execute(update(User).where(User.id == ids["Bob"]).values(active=True))


# ---------------------------------------------------------------- Jira


def test_a_jira_that_has_no_read_only_tokens(client, endpoint, jira, key):
    enter(client, 403, **KEEP)
    assert jira.asked == [] and list(own(client).values()) == [None]
    enter(client)
    assert next(iter(own(client).values()))["kept"] is False


def test_it_is_kept_if_the_settings_allow_it(entra, client, endpoint, jira, key, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "jira_keep_tokens", True)
    address = get_settings().jira_url.rstrip("/")
    assert of(client, address)["can_keep"] is True
    assert "can also write" in enter(client, 400, keep=True)["detail"]
    assert jira.asked == []
    enter(client, **KEEP)
    x = own(client)[address]
    assert (x["kept"], x["until"], x["works"]) == (True, None, True)
    ticket(client)
    # When it is not allowed any more, those of before are not used either.
    monkeypatch.setattr(get_settings(), "jira_keep_tokens", False)
    asked = len(jira.asked)
    assert own(client)[address]["works"] is False
    ticket(client, status=409)
    assert len(jira.asked) == asked
    # Without the key, the setting alone keeps nothing.
    monkeypatch.setattr(get_settings(), "jira_keep_tokens", True)
    monkeypatch.setattr(get_settings(), "token_key", SecretStr(""))
    assert of(client, address)["can_keep"] is False
    enter(client, 403, **KEEP)


def test_only_scoped_tokens_of_the_cloud_are_kept(client, endpoint, jira, key, cloud, monkeypatch):  # noqa: F811
    gateway = get_settings().jira_url.replace("/jira/", "/ex/jira")
    monkeypatch.setattr(access_tokens, "_CLOUD", gateway)
    email = {"email": "ann@example.com"}
    assert "read:jira-work" in enter(client, 400, **KEEP, **email)["detail"]
    assert list(own(client).values()) == [None]
    enter(client, **email)
    jira.scoped = True
    enter(client, **KEEP, **email)
    assert next(iter(own(client).values()))["kept"] is True
    t = ticket(client)
    assert f"/ex/jira/{SITE}/rest/api/2/" in jira.asked[-1] and "/ex/" not in t["url"]
    tenant = next(i for i, x in enumerate(jira.asked) if x.endswith("tenant_info"))
    assert "Authorization" not in jira.headers[tenant]
    jira.status = 401
    assert "refused" in enter(client, 502, **KEEP, **email)["detail"]
    client.delete(URL, params={"service": "jira", "address": get_settings().jira_url.rstrip("/")})


# ---------------------------------------------------------------- what a git server is asked


@pytest.fixture
def web(monkeypatch):
    """A server that answers with (code, type), and what it was asked"""
    answers, asked = {}, []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers["Authorization"]))
            service = self.path.partition("service=")[2]
            code, kind = answers.get(service, (200, f"application/x-{service}-advertisement"))
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Location", "https://evil.example.com/")
            self.end_headers()

        def log_message(self, *_args):
            pass

    it = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=it.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield f"http://127.0.0.1:{it.server_port}/a/b.git", answers, asked
    it.shutdown()
    it.server_close()


def test_the_server_says_what_a_token_may_do(web):
    address, answers, asked = web
    assert git.may(address, "x-access-token", TOKEN, "read")
    assert git.may(address, "", TOKEN, "write")
    assert asked[0][0] == "/a/b.git/info/refs?service=git-upload-pack"
    assert asked[0][1].startswith("Basic ") and asked[1][1] == f"Bearer {TOKEN}"
    for code in (401, 403, 404):
        answers["git-receive-pack"] = code, "text/plain"
        assert not git.may(address, "", TOKEN, "write")
    # It is not clear, so the token is not taken.
    for answer in (
        (500, "text/plain"),
        (302, "text/html"),
        (429, "text/plain"),
        (200, "text/html"),
    ):
        answers["git-receive-pack"] = answer
        with pytest.raises(ServiceError) as e:
            git.may(address, "", TOKEN, "write")
        assert TOKEN not in e.value.message
    asked.clear()
