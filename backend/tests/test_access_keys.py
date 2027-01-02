"""Keys with which programs upload, and the program for it that people can download"""

import os
import re
import subprocess
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
import uvicorn
from conftest import API, give_team, upload
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from test_admin import root  # noqa: F401
from test_auth import browser, entra, sign_in  # noqa: F401
from test_workspaces import WS, add, create, me, person, share

from app.core.db import session_scope
from app.domain.models import (
    AccessKey,
    Measurement,
    SystemRole,
    TeamMember,
    User,
    Workspace,
    utcnow,
)
from app.main import app
from app.services import access_keys, maintenance, workspaces
from app.services.workspaces import Access

pytestmark = pytest.mark.usefixtures("entra")
PROGRAM = Path(__file__).parents[2] / "frontend/public/meadas_upload.py"


def make(b, space, status=201, **body):
    r = b.post(f"{WS}/{space}/keys", json={"name": "Bench 3", "days": 90, **body})
    assert r.status_code == status, r.text
    return r.json()


def program(key):
    """Something that has the key, and no cookie"""
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {key}"
    return c


def refused(key, status=401):
    r = program(key).post(
        f"{API}/measurements/uploads", json={"filename": "a.asc", "size_bytes": 9}
    )
    assert r.status_code == status, r.text
    return r.json().get("detail")


def change(key, **values):
    with session_scope() as s:
        s.execute(update(AccessKey).where(AccessKey.id == key["id"]).values(**values))


def titles(b):
    return [x["title"] for x in b.get(f"{API}/notifications").json()["items"]]


def set_team(b, there):
    with session_scope() as s:
        if there:
            give_team(s, s.get_one(User, me(b)))
        else:
            s.query(TeamMember).filter_by(user_id=me(b)).update({"until": utcnow()})


@pytest.fixture
def ann():
    return person("Ann")[0]


def test_a_program_uploads_to_the_workspace_of_its_key(ann, samples):
    space = create(ann, "Brakes")
    key = make(ann, space, name="  Bench   3 ")
    assert key["name"] == "Bench 3" and key["used_at"] is None and key["works"]
    assert key["key"].startswith("meadas_") and key["key"].endswith(key["ending"])

    url = add(program(key["key"]), samples)  # the key knows where to
    m = ann.get(url).json()
    assert m["workspace_id"] == space and m["uploaded_by"] == "Ann"
    (row,) = ann.get(f"{WS}/{space}/keys").json()
    assert row["used_at"] and "key" not in row


def test_the_key_is_not_in_the_database(ann):
    key = make(ann, create(ann))["key"]
    with session_scope() as s:
        for x in s.scalars(select(AccessKey)):
            assert key not in str({c.name: getattr(x, c.name) for c in AccessKey.__table__.c})


def test_a_key_can_only_upload(ann, samples):
    """Every endpoint, so that a new one is not open for keys by accident."""
    key = make(ann, create(ann))["key"]
    there = {
        ("post", "/measurements/uploads"),
        ("get", "/measurements/uploads/{measurement_id}"),
        ("put", "/measurements/uploads/{measurement_id}/chunks/{index}"),
        ("post", "/measurements/uploads/{measurement_id}/complete"),
        ("get", "/measurements/{measurement_id}"),
    }
    public = {"/api/health", "/api/ready"} | {
        f"{API}/auth/{x}" for x in ("config", "login", "logout")
    }
    c, accepted, closed = program(key), set(), 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods if path not in public else ():
            url = path.replace("{index}", "0").replace("{frame}", "0")
            if c.request(method, url, json={}).status_code == 403:
                closed += 1
            else:
                accepted.add((method, path.removeprefix(API)))
    assert accepted == there and closed > 100
    assert c.get("/api/docs").status_code == c.get("/api/openapi.json").status_code == 403


def test_a_key_sees_no_other_workspace(ann, samples):
    """Not even what its person can open, or what is shared with everyone."""
    bob, _ = person("Bob")
    own, other = create(ann, "A"), create(ann, "B")
    in_other, of_bob = add(ann, samples, other), add(bob, samples)
    assert bob.patch(of_bob, json={"shared": True}).status_code == 200
    assert ann.get(of_bob).status_code == 200

    c = program(make(ann, own)["key"])
    assert c.get(in_other).status_code == c.get(of_bob).status_code == 404
    body = {"filename": "a.asc", "size_bytes": 9}
    for more in ({"workspace_id": other}, {"workspace_id": me(ann)}):
        assert c.post(f"{API}/measurements/uploads", json={**body, **more}).status_code == 404
    video = {"filename": "a.mp4", "size_bytes": 9, "video_of": in_other.rsplit("/", 1)[-1]}
    assert c.post(f"{API}/measurements/uploads", json=video).status_code == 404
    bob.patch(of_bob, json={"shared": False})  # or the next tests see it in their lists


def test_the_key_of_an_administrator_is_not_one(root, samples):  # noqa: F811
    ann, _ = person("Ann")
    space, elsewhere = create(ann), add(ann, samples)
    c = program(make(root, space)["key"])
    assert root.get(elsewhere).status_code == 200 and c.get(elsewhere).status_code == 404
    add(c, samples)
    with session_scope() as s:
        user = s.get_one(User, me(root))
        user.only_in = space
        access = Access(s, user)
        assert access.role(space) == "edit" and access.workspaces() == {space}
        assert access.role(me(ann)) is None
        found = s.scalars(select(Measurement.workspace_id).where(access.visible())).all()
        assert set(found) == {space}


def test_the_key_decides_and_not_the_cookie(ann):
    key = make(ann, create(ann))["key"]
    for sent in (f"Bearer {key}", f"bearer  {key} "):
        r = ann.get(WS, headers={"Authorization": sent})
        assert r.status_code == 403
    r = ann.get(WS, headers={"Authorization": "Bearer meadas_wrong"})
    assert r.status_code == 401
    # For example from a proxy
    assert ann.get(WS, headers={"Authorization": "Basic YTpi"}).status_code == 200
    assert browser().get(WS, headers={"Authorization": "Bearer something"}).status_code == 401


def test_a_key_ends(ann):
    key = make(ann, create(ann), days=30)
    days = (utcnow() + timedelta(days=30)).strftime("%Y-%m-%d")
    assert key["expires_at"].startswith(days)
    change(key, expires_at=utcnow() - timedelta(seconds=1))
    assert "expired" in refused(key["key"])


def test_deleting_a_key_stops_an_upload(ann, samples):
    space = create(ann)
    key = make(ann, space)
    c, data = program(key["key"]), (samples / "sample.asc").read_bytes()
    body = {"filename": "sample.asc", "size_bytes": len(data)}
    state = c.post(f"{API}/measurements/uploads", json=body).json()
    part = f"{API}/measurements/uploads/{state['id']}/chunks/0"
    assert c.put(part, content=data[: state["chunk_bytes"]]).status_code == 204
    assert ann.delete(f"{WS}/{space}/keys/{key['id']}").status_code == 204
    assert c.put(part, content=data[: state["chunk_bytes"]]).status_code == 401
    assert ann.delete(f"{WS}/{space}/keys/{key['id']}").status_code == 404
    assert ann.get(f"{WS}/{space}/keys").json() == []


def test_a_key_can_do_no_more_than_its_person_now(ann):
    bob, name = person("Bob")
    space = create(ann, "Brakes")
    share(ann, space, name, can_edit=True)
    key = make(bob, space)
    refused(key["key"], 201)
    share(ann, space, name, can_edit=False)
    assert "can no longer edit it" in refused(key["key"])
    (row,) = ann.get(f"{WS}/{space}/keys").json()
    assert row["works"] is False

    share(ann, space, name, can_edit=True)
    set_team(bob, False)
    assert "no longer in a team" in refused(key["key"])
    set_team(bob, True)
    who = me(bob)
    for active in (False, True):
        with session_scope() as s:
            s.get_one(User, who).active = active
        assert active or "no longer in a team" in refused(key["key"])

    assert ann.delete(f"{WS}/{space}").status_code == 202
    assert "deleted" in refused(key["key"])


def test_who_can_make_see_and_delete_keys(ann):
    (bob, b), (eve, e), (zoe, _) = person("Bob"), person("Eve"), person("Zoe")
    space = create(ann, "Brakes")
    share(ann, space, b, can_edit=True)
    share(ann, space, e, can_edit=False)
    of_ann, of_bob = make(ann, space, name="A"), make(bob, space, name="B")
    assert make(eve, space, 403) and make(zoe, space, 404)
    assert eve.get(f"{WS}/{space}/keys").status_code == 403
    assert {(x["name"], x["mine"]) for x in ann.get(f"{WS}/{space}/keys").json()} == {
        ("A", True), ("B", False),
    }  # fmt: skip
    assert [x["name"] for x in bob.get(f"{WS}/{space}/keys").json()] == ["B"]

    assert bob.delete(f"{WS}/{space}/keys/{of_ann['id']}").status_code == 404
    elsewhere = create(ann, "Other")
    assert ann.delete(f"{WS}/{elsewhere}/keys/{of_bob['id']}").status_code == 404
    assert ann.delete(f"{WS}/{space}/keys/{of_bob['id']}").status_code == 204
    assert "Ann deleted your access key “B”" in titles(bob)
    refused(of_ann["key"], 201)


def test_what_is_not_possible(ann, monkeypatch):
    space = create(ann)
    make(ann, space, 400, name="   ")
    for wrong in ({"days": 31}, {"days": 3650}, {"name": ""}, {"name": "x" * 81}):
        make(ann, space, 422, **wrong)
    monkeypatch.setattr(access_keys, "MOST", 1)
    make(ann, space)
    assert "1 access keys" in make(ann, space, 409)["detail"]
    visitor = sign_in("Vic", role=SystemRole.VISITOR)
    assert "Join a team first" in make(visitor, me(visitor), 403)["detail"]


def test_people_hear_once_that_a_key_ends(ann):
    space = create(ann, "Brakes")
    soon, later = make(ann, space, name="Soon"), make(ann, space, name="Later")
    old, just = make(ann, space, name="Old"), make(ann, space, name="Just")
    change(soon, expires_at=utcnow() + timedelta(days=5))
    change(old, expires_at=utcnow() - timedelta(days=31))
    change(just, expires_at=utcnow() - timedelta(days=1))
    maintenance.run()
    (title,) = titles(ann)
    assert title.startswith("Your access key “Soon” ends on ")
    assert {x["name"] for x in ann.get(f"{WS}/{space}/keys").json()} == {"Soon", "Later", "Just"}

    ann.post(f"{API}/notifications/read", json={"ids": None})
    maintenance.run()
    assert len(titles(ann)) == 1
    assert ann.delete(f"{WS}/{space}/keys/{soon['id']}").status_code == 204
    assert titles(ann) == []
    assert later["works"]


def test_keys_go_with_what_is_in_my_workspace(ann):
    """Else programs would go on with the empty one, and nobody would see their recordings."""
    bob, _ = person("Bob")
    key = make(ann, me(ann))
    with session_scope() as s:
        by, team = s.get_one(User, me(ann)), s.get_one(User, me(bob)).in_team.team
        w = workspaces.give_to(s, s.get_one(Workspace, me(ann)), team, by)
        new = w.id
    (row,) = bob.get(f"{WS}/{new}/keys").json()
    assert row["id"] == key["id"] and row["works"]
    refused(key["key"], 201)
    with session_scope() as s:
        assert s.scalars(select(Measurement.workspace_id).filter_by(workspace_id=new)).all()


# ---------------------------------------------------------------- the program


@pytest.fixture(scope="module")
def address():
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(10)


def run(address, key, *args):
    env = {**os.environ, "MEADAS_KEY": key, "no_proxy": "*"}
    command = [sys.executable, str(PROGRAM), address, *map(str, args)]
    r = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    assert "Traceback" not in r.stderr, r.stderr
    return r


def test_the_program_uploads(ann, samples, address):
    space = create(ann)
    key = make(ann, space)["key"]
    r = run(address, key, samples / "sample.asc", samples / "sample.mf4", "--wait")
    assert r.returncode == 0, r.stderr
    ids = re.findall(rf"{address}/#/m/([0-9a-f]{{32}})", r.stdout)
    assert [ann.get(f"{API}/measurements/{x}").json()["status"] for x in ids] == ["READY"] * 2

    again = run(address, key, samples / "sample.asc")
    assert again.returncode == 0 and "in the workspace already" in again.stdout
    assert ids[0] in again.stdout


def test_the_program_goes_on_with_an_upload(ann, samples, address, tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("meadas_upload", PROGRAM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path, key = samples / "sample.mf4", make(ann, create(ann))["key"]
    size = path.stat().st_size
    body = {"filename": path.name, "size_bytes": size, "fingerprint": module.fingerprint(path)}
    c = program(key)
    state = c.post(f"{API}/measurements/uploads", json=body).json()
    url, n = f"{API}/measurements/uploads/{state['id']}", state["chunk_bytes"]
    assert state["total_chunks"] == 2
    data = path.read_bytes()
    assert c.put(f"{url}/chunks/0", content=data[:n]).status_code == 204
    # As from another file: it is sent again
    assert c.put(f"{url}/chunks/1", content=bytes(size - n)).status_code == 204

    sent = []
    server = module.Server(address, key)
    ask = server.ask
    server.ask = lambda method, path, *more: sent.append((method, path)) or ask(method, path, *more)
    m = module.upload(server, path, lambda *_, **__: None)
    assert m["id"] == state["id"]
    parts = [x.rsplit("/", 1)[-1] for method, x in sent if method == "PUT"]
    assert parts == ["1"]


def test_what_the_program_says_when_it_fails(ann, samples, address, tmp_path):
    key = make(ann, create(ann))["key"]
    (empty := tmp_path / "empty.asc").touch()
    (wrong := tmp_path / "wrong.mf4").write_bytes(b"no recording" * 99)
    (text := tmp_path / "a.txt").write_text("x")
    r = run(address, key, empty, wrong, text, tmp_path / "missing.asc", samples / "sample.asc")
    assert r.returncode == 1 and "sample.asc: uploaded" in r.stdout  # the others go on
    said = r.stderr.splitlines()
    for part in ("empty.asc: This file is empty", "wrong.mf4: This is not a valid MF4 file"):
        assert any(x.startswith(part) for x in said), said
    assert len(said) == 4

    bad = run(address, "meadas_wrong", samples / "sample.asc")
    assert bad.returncode == 1 and "not valid" in bad.stderr
    assert run(address, "", samples / "sample.asc").returncode == 2
    assert run("meadas.example.com", key, samples / "sample.asc").returncode == 2
    assert "meadas_wrong" not in bad.stderr + bad.stdout


def test_the_browser_goes_on_as_before(client, samples):
    _, r = upload(client, samples / "sample.asc")
    assert r.status_code == 202
