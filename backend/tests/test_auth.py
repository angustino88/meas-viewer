import time
import uuid
from types import SimpleNamespace

import jwt
import pytest
from conftest import API, give_team, upload, wait_for
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import SystemRole, User, UserSession, utcnow
from app.main import app
from app.services import auth

TENANT, CLIENT = str(uuid.uuid4()), str(uuid.uuid4())
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SECRET = "s" * 43


@pytest.fixture
def entra(client, monkeypatch):
    """Only the download of Microsoft's signing keys is replaced."""
    settings = get_settings()
    for name, value in {"aad_tenant_id": TENANT, "aad_client_id": CLIENT}.items():
        monkeypatch.setattr(settings, name, value)
    keys = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=KEY.public_key())
    )
    monkeypatch.setattr(auth, "_keys", lambda _url: keys)
    return settings


def id_token(secret=SECRET, key=KEY, **changes):
    now = int(time.time())
    claims = {
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0", "aud": CLIENT, "tid": TENANT,
        "oid": str(uuid.uuid4()), "iat": now, "exp": now + 3600, "nonce": auth.nonce_for(secret),
        "preferred_username": "ann@example.com", "name": "Ann", **changes,
    }  # fmt: skip
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, "RS256")


def browser():
    return TestClient(app, base_url="https://testserver")


def sign_in(name="Ann", secret=None, role=SystemRole.MEMBER, **claims):
    """The managers of an own team, unless a test is about visitors or other teams. With None, this
    stays as it is."""
    b, secret = browser(), secret or uuid.uuid4().hex * 2
    token = id_token(secret, name=name, **claims)
    r = b.post(f"{API}/auth/login", json={"id_token": token, "nonce_secret": secret})
    assert r.status_code == 200, r.text
    if role:
        with session_scope() as s:
            user = s.get(User, r.json()["user"]["id"])
            user.admin = role == SystemRole.ADMIN
            if role != SystemRole.VISITOR and user.in_team is None:
                give_team(s, user)
    return b


def test_the_start_page_gets_the_authors(entra, monkeypatch):
    def authors(setting):
        monkeypatch.setattr(entra, "tool_author", Settings(tool_author=setting).tool_author)
        return browser().get(f"{API}/auth/config").json()["authors"]

    assert authors("") == authors(" ; ") == []  # nothing is shown
    assert authors("  Ann Example ") == ["Ann Example"]
    # A comma belongs to the person
    assert authors("Ann Example, Testing;Bob Example ;") == ["Ann Example, Testing", "Bob Example"]
    for wrong in ("x" * 1001, "Ann\nExample"):
        with pytest.raises(ValidationError):
            Settings(tool_author=wrong)


def test_every_endpoint_needs_a_login(entra):
    public = {"/api/health", "/api/ready"}
    public |= {f"{API}/auth/{x}" for x in ("config", "login", "logout")}
    paths = app.openapi()["paths"]
    checked = 0
    for path, methods in paths.items():
        if path in public:
            continue
        for method in methods:
            url = path.replace("{index}", "0").replace("{frame}", "0")
            r = browser().request(method, url, json={})
            assert r.status_code == 401, f"{method} {path} answered {r.status_code}"
            checked += 1
    assert checked > 25 and any(isinstance(r, APIRoute) for r in app.routes)


def test_login_session_and_logout(entra):
    b = sign_in("Ann Example")
    assert b.get(f"{API}/auth/me").json()["user"]["name"] == "Ann Example"
    cookie = next(c for c in b.cookies.jar if c.name == auth.COOKIE)
    assert cookie.secure and cookie.has_nonstandard_attr("HttpOnly")
    with session_scope() as s:
        assert s.get(UserSession, cookie.value) is None, "the database must only hold a hash"
    assert b.post(f"{API}/auth/logout").status_code == 204
    b.cookies.set(auth.COOKIE, cookie.value)  # an old copy of the cookie is useless
    assert b.get(f"{API}/auth/me").status_code == 401


@pytest.mark.parametrize(
    "bad",
    [
        {"aud": str(uuid.uuid4())},
        {"iss": f"https://login.microsoftonline.com/{uuid.uuid4()}/v2.0"},
        {"tid": str(uuid.uuid4())},
        {"exp": int(time.time()) - 600},
        {"iat": int(time.time()) - 3600},
        {"nonce": auth.nonce_for("x" * 43)},
        {"nonce": SECRET},
        {"nonce": "é"},
        {"nonce": None},
        {"oid": None},
        {"oid": "not-an-id"},
        {"acct": 1},
        {"preferred_username": "guest_other.com#EXT#@example.com"},
        {"key": OTHER_KEY},
    ],
)
def test_bad_tokens_are_refused(entra, bad):
    body = {"id_token": id_token(**bad), "nonce_secret": SECRET}
    r = browser().post(f"{API}/auth/login", json=body)
    assert r.status_code == 401 and auth.COOKIE not in r.cookies


def test_unsigned_and_symmetric_tokens_are_refused(entra):
    claims = jwt.decode(id_token(), options={"verify_signature": False})
    for token in (jwt.encode(claims, None, "none"), jwt.encode(claims, "k" * 32, "HS256"), "x.y.z"):
        r = browser().post(f"{API}/auth/login", json={"id_token": token, "nonce_secret": SECRET})
        assert r.status_code == 401


def test_a_token_works_once(entra):
    body = {"id_token": id_token("o" * 43), "nonce_secret": "o" * 43}
    assert browser().post(f"{API}/auth/login", json=body).status_code == 200
    r = browser().post(f"{API}/auth/login", json=body)
    assert r.status_code == 401 and "already been used" in r.json()["detail"]


def test_same_person_keeps_the_account_after_a_rename(entra):
    oid = str(uuid.uuid4())
    first = sign_in("Old Name", oid=oid).get(f"{API}/auth/me").json()["user"]
    second = sign_in("New Name", oid=oid.upper(), preferred_username="new@example.com")
    second = second.get(f"{API}/auth/me").json()["user"]
    assert first["id"] == second["id"] and second["name"] == "New Name"


def test_domain_list_disabled_user_and_expired_session(entra, monkeypatch):
    monkeypatch.setattr(entra, "aad_allowed_domains", ["example.com"])
    b = sign_in()
    body = {"id_token": id_token(preferred_username="x@other.com"), "nonce_secret": SECRET}
    r = browser().post(f"{API}/auth/login", json=body)
    assert r.status_code == 401 and "not allowed" in r.json()["detail"]

    user_id = b.get(f"{API}/auth/me").json()["user"]["id"]
    with session_scope() as s:
        s.get(User, user_id).active = False
    assert b.get(f"{API}/auth/me").status_code == 401
    b = sign_in()
    user_id = b.get(f"{API}/auth/me").json()["user"]["id"]
    with session_scope() as s:
        s.query(UserSession).filter_by(user_id=user_id).one().expires_at = utcnow()
    assert b.get(f"{API}/auth/me").status_code == 401


def test_files_are_private_until_shared(entra, samples):
    def listed(b):
        return [m["id"] for m in b.get(f"{API}/measurements").json()]

    ann, bob = sign_in("Ann"), sign_in("Bob")
    before, of_bob = listed(ann), listed(bob)
    mid, r = upload(ann, samples / "sample.asc")
    assert r.status_code == 202
    url = f"{API}/measurements/{mid}"
    wait_for(lambda: ann.get(url).json()["status"] == "READY")
    assert set(listed(ann)) == {mid, *before} and listed(bob) == of_bob
    for path in ("", "/channels", "/frames", "/frames/count", "/frames/0/signals", "/databases"):
        assert bob.get(url + path).status_code == 404, path
    assert bob.patch(url, json={"shared": True}).status_code == 404

    assert ann.patch(url, json={"shared": True}).json()["shared"]
    assert set(listed(bob)) == {mid, *of_bob}
    m = bob.get(url).json()
    assert m["owner"] == "Ann" and not m["mine"]
    assert len(bob.get(f"{url}/frames").json()) == 200
    # Shared means read-only for everybody else.
    assert bob.delete(url).status_code == 403
    assert bob.patch(url, json={"keep": True}).status_code == 403
    r = bob.post(f"{url}/databases", json={"database_id": "x", "can_channel": 1})
    assert r.status_code == 403
    ann.patch(url, json={"shared": False})
    assert bob.get(url).status_code == 404


def test_dbc_files_are_private(entra, samples):
    ann, bob = sign_in("Ann"), sign_in("Bob")
    file = {"file": ("a.dbc", (samples / "sample.dbc").read_bytes())}
    a = ann.post(f"{API}/databases", files=file).json()
    assert ann.post(f"{API}/databases", files=file).json()["id"] == a["id"]
    assert bob.get(f"{API}/databases").json() == []
    assert bob.delete(f"{API}/databases/{a['id']}").status_code == 404
    assert bob.post(f"{API}/databases", files=file).json()["id"] != a["id"]


def test_nobody_gets_the_dbc_files_of_others_by_itself(entra, samples):
    ann, bob = sign_in("Ann"), sign_in("Bob")

    def add(browser):
        mid, _ = upload(browser, samples / "sample.asc")
        url = f"{API}/measurements/{mid}"
        wait_for(lambda: browser.get(url).json()["status"] == "READY")
        return url

    first, waiting = add(ann), add(ann)
    file = {"file": ("a.dbc", (samples / "sample.dbc").read_bytes())}
    a = ann.post(f"{API}/databases", files=file).json()
    ann.post(f"{first}/databases", json={"database_id": a["id"], "can_channel": 1})
    assert bob.get(f"{add(bob)}/databases").json() == []

    # Shared means read-only, also for this.
    ann.patch(waiting, json={"shared": True})
    assert bob.post(f"{waiting}/open").status_code == 200
    assert ann.get(f"{waiting}/databases").json() == []
    assert ann.post(f"{waiting}/open").status_code == 200
    assert len(ann.get(f"{waiting}/databases").json()) == 1


def test_quota(entra, monkeypatch, samples):
    ann = sign_in()
    size = (samples / "sample.asc").stat().st_size
    monkeypatch.setattr(entra, "person_quota_bytes", int(size * 1.5))
    upload(ann, samples / "sample.asc")
    body = {"filename": "b.asc", "size_bytes": size}
    r = ann.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 413 and "your limit" in r.json()["detail"]
    usage = ann.get(f"{API}/storage/usage").json()
    assert usage["own_bytes"] >= size and usage["quota_bytes"] == int(size * 1.5)
    assert sign_in("Bob").post(f"{API}/measurements/uploads", json=body).status_code == 201


def test_other_websites_cannot_send_requests(entra):
    ann = sign_in()
    body = {"filename": "b.asc", "size_bytes": 10}
    url = f"{API}/measurements/uploads"
    evil, null = {"Origin": "https://evil.example"}, {"Origin": "null"}
    assert ann.post(url, json=body, headers=evil).status_code == 403
    assert ann.post(url, json=body, headers=null).status_code == 403
    assert ann.post(url, json=body, headers={"Origin": "https://testserver"}).status_code == 201


def test_incomplete_configuration_stops_the_server():
    with pytest.raises(RuntimeError, match="AAD_TENANT_ID"):
        Settings(aad_tenant_id="", aad_client_id="x", _env_file=None).check_auth()


def test_the_login_cannot_be_turned_off(entra, monkeypatch):
    monkeypatch.setenv("AUTH", "none")
    with pytest.raises(RuntimeError, match="sign in"):
        Settings(aad_tenant_id="", aad_client_id="", _env_file=None).check_auth()
    assert browser().get(f"{API}/measurements").status_code == 401
