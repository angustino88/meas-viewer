"""Several workspaces for each user, and sharing them with chosen people."""

import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from conftest import API, upload, wait_for
from sqlalchemy import event
from test_auth import entra, sign_in  # noqa: F401

from app.core.db import get_engine, session_scope
from app.domain.models import Measurement, Status, Workspace, utcnow
from app.storage.local import get_storage

pytestmark = pytest.mark.usefixtures("entra")

WS = f"{API}/workspaces"


def person(name):
    """A browser, and the user name that others enter to share with this person"""
    username = f"{name}-{uuid.uuid4().hex[:8]}@example.com"
    return sign_in(name, preferred_username=username), username


def me(b):
    return b.get(f"{API}/auth/me").json()["user"]["id"]


def create(b, name="Project"):
    r = b.post(WS, json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def share(b, workspace, username, can_edit=False):
    r = b.put(f"{WS}/{workspace}/members", json={"username": username, "can_edit": can_edit})
    assert r.status_code == 200, r.text
    return r.json()


def add(b, samples, workspace=None):
    """sample.asc, ready to be opened"""
    data = (samples / "sample.asc").read_bytes()
    body = {"filename": "sample.asc", "size_bytes": len(data), "workspace_id": workspace}
    r = b.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 201, r.text
    state, url = r.json(), f"{API}/measurements/uploads"
    size = state["chunk_bytes"]
    for i in range(state["total_chunks"]):
        part = data[i * size : (i + 1) * size]
        assert b.put(f"{url}/{state['id']}/chunks/{i}", content=part).status_code == 204
    assert b.post(f"{url}/{state['id']}/complete").status_code == 202
    m = f"{API}/measurements/{state['id']}"
    wait_for(lambda: b.get(m).json()["status"] == "READY")
    return m


def dbc(b, samples, workspace=None):
    file = {"file": ("a.dbc", (samples / "sample.dbc").read_bytes())}
    r = b.post(f"{API}/databases", files=file, params={"workspace": workspace} if workspace else {})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def listed(b):
    return {w["name"]: w for w in b.get(WS).json()}


def test_every_user_has_a_first_one_and_can_add_others(entra):  # noqa: F811
    ann, _ = person("Ann")
    (first,) = ann.get(WS).json()
    assert first["id"] == me(ann) and first["name"] == "My workspace"
    assert first["role"] == "owner" and first["first"] and first["owner"] == "Ann"

    b = create(ann, "  Brake   tests ")
    a = create(ann, "Axle")
    assert [w["name"] for w in ann.get(WS).json()] == ["My workspace", "Axle", "Brake tests"]
    assert ann.post(WS, json={"name": "brake TESTS"}).status_code == 409
    assert ann.post(WS, json={"name": "  "}).status_code == 400
    assert ann.patch(f"{WS}/{b}", json={"name": "Brakes"}).json()["name"] == "Brakes"
    assert ann.patch(f"{WS}/{b}", json={"name": "BRAKES"}).status_code == 200  # the same one
    assert ann.patch(f"{WS}/{a}", json={"name": "Brakes"}).status_code == 409
    assert ann.delete(f"{WS}/{first['id']}").status_code == 409


def test_each_has_its_own_things_and_size(samples):
    ann, _ = person("Ann")
    project = create(ann)
    m = add(ann, samples, project)
    dbc(ann, samples, project)
    where = {"workspace": project}
    ann.put(f"{API}/displays", json={"name": "D", "content": {}}, params=where)
    names = {"counters": ["HeartBeat"], "checksums": [], "algorithms": [], "uses": []}
    assert ann.put(f"{API}/check-names", json=names, params=where).status_code == 200

    for path in ("databases", "displays"):
        assert len(ann.get(f"{API}/{path}", params=where).json()) == 1
        assert ann.get(f"{API}/{path}").json() == [], "the first workspace is separate"
    assert ann.get(f"{API}/check-names").json()["counters"] == []
    assert ann.get(m).json()["workspace_id"] == project

    # The automatic check adds its result to the size.
    wait_for(lambda: ann.get(m).json()["checks"]["state"] != "PENDING")
    spaces = listed(ann)
    assert spaces["My workspace"]["recordings"] == spaces["My workspace"]["size_bytes"] == 0
    assert spaces["Project"]["recordings"] == 1
    # The limit is for all workspaces of a user together.
    own = ann.get(f"{API}/storage/usage").json()["own_bytes"]
    assert own == spaces["Project"]["size_bytes"] > (samples / "sample.asc").stat().st_size


def test_the_same_file_can_be_in_two_workspaces(samples):
    ann, _ = person("Ann")
    project = create(ann)
    body = {"filename": "a.asc", "size_bytes": 10, "fingerprint": uuid.uuid4().hex * 2}
    url = f"{API}/measurements/uploads"
    first = ann.post(url, json=body).json()["id"]
    second = ann.post(url, json={**body, "workspace_id": project})
    assert second.status_code == 201 and second.json()["id"] != first
    again = ann.post(url, json={**body, "workspace_id": project})
    assert again.status_code == 200 and again.json()["id"] == second.json()["id"]


def test_a_new_one_starts_with_the_known_counters():
    ann, _ = person("Ann")
    names = {"counters": ["HeartBeat"], "checksums": [], "algorithms": [], "uses": []}
    ann.put(f"{API}/check-names", json=names)
    where = {"workspace": create(ann)}
    assert ann.get(f"{API}/check-names", params=where).json()["counters"] == ["HeartBeat"]
    ann.put(f"{API}/check-names", json={**names, "counters": []}, params=where)
    assert ann.get(f"{API}/check-names").json()["counters"] == ["HeartBeat"]


def test_what_each_role_can_do(samples):
    (ann, _), (vic, vic_name), (ed, ed_name), (eve, _) = map(person, ("Ann", "Vic", "Ed", "Eve"))
    project = create(ann)
    m, database = add(ann, samples, project), dbc(ann, samples, project)
    where = {"workspace": project}
    display = {"name": "D", "content": {"x": 1}}
    display_id = ann.put(f"{API}/displays", json=display, params=where).json()["id"]
    share(ann, project, vic_name.upper())
    assert [x["can_edit"] for x in share(ann, project, ed_name, True)] == [True, False]

    upload_body = {"filename": "b.asc", "size_bytes": 10, "workspace_id": project}
    names = {"counters": ["Beat"], "checksums": [], "algorithms": [], "uses": []}
    bookmark = {"start_ns": 0, "end_ns": 0, "text": "x"}
    both = {"before": database, "after": database, "signals": [{"message": "M", "signal": "S"}]}
    changes = [
        ("POST", f"{API}/measurements/uploads", {"json": upload_body}),
        ("POST", f"{API}/databases/compare/usage", {"json": both}),
        (
            "PUT",
            f"{API}/databases/compare/review",
            {"json": both | {"key": "0-0", "reviewed": True}},
        ),
        (
            "POST",
            f"{API}/databases/compare/review/comments",
            {"json": both | {"key": "0-0", "text": "x"}},
        ),
        ("POST", f"{m}/bookmarks", {"json": bookmark}),
        ("POST", f"{m}/databases", {"json": {"database_id": database, "can_channel": 1}}),
        ("PATCH", m, {"json": {"keep": True}}),
        ("PUT", f"{API}/displays", {"json": display, "params": where}),
        ("PUT", f"{API}/check-names", {"json": names, "params": where}),
        ("DELETE", f"{API}/displays/{display_id}", {}),
        ("DELETE", m, {}),
    ]
    for_owner = [
        ("PATCH", m, {"json": {"shared": True}}),
        ("PATCH", f"{WS}/{project}", {"json": {"name": "X"}}),
        ("PUT", f"{WS}/{project}/members", {"json": {"username": vic_name, "can_edit": True}}),
        ("DELETE", f"{WS}/{project}/members/{me(vic)}", {}),
        ("DELETE", f"{WS}/{project}", {}),
    ]
    reads = [
        (m, {}), (f"{m}/original", {}), (f"{m}/frames", {}), (f"{API}/databases", where),
        (f"{API}/displays", where), (f"{API}/check-names", where), (f"{WS}/{project}/members", {}),
        (f"{API}/databases/{database}/messages", {}),
        (f"{API}/databases/{database}/messages/0", {}),
        (f"{API}/databases/compare", {"before": database, "after": database}),
        (f"{API}/databases/compare/buses", {"before": database, "after": database}),
        (f"{API}/databases/compare/usage", {"before": database, "after": database}),
        (f"{API}/databases/compare/review", {"before": database, "after": database}),
        (
            f"{API}/databases/compare/similar",
            {"before": database, "after": database, "side": "after", "number": 0},
        ),
        (
            f"{API}/databases/compare/recording/{m.rsplit('/', 1)[-1]}",
            {"before": database, "after": database},
        ),
        (
            f"{API}/databases/compare/recording/{m.rsplit('/', 1)[-1]}/values",
            {"before": database, "after": database, "before_number": 0, "after_number": 0},
        ),
    ]  # fmt: skip

    # Eve knows the addresses, but nothing was shared with her.
    for url, params in reads:
        assert eve.get(url, params=params).status_code == 404, url
        for b in (vic, ed):
            assert b.get(url, params=params).status_code == 200, url
    for method, url, options in [*for_owner, *changes]:
        assert eve.request(method, url, **options).status_code == 404, (method, url)
    # One of the two files is hers.
    pair = {"before": dbc(eve, samples), "after": database}
    for what in ("", "/buses", "/usage", "/review"):
        assert eve.get(f"{API}/databases/compare{what}", params=pair).status_code == 404
    one = pair | {"side": "before", "number": 0}
    assert eve.get(f"{API}/databases/compare/similar", params=one).status_code == 404
    # Both files are hers, but the recording is not.
    own = {"before": pair["before"], "after": pair["before"]}
    url = f"{API}/databases/compare/recording/{m.rsplit('/', 1)[-1]}"
    assert eve.get(url, params=own).status_code == 404
    numbers = {"before_number": 0, "after_number": 0}
    assert eve.get(f"{url}/values", params=own | numbers).status_code == 404
    ids = {x["id"] for x in eve.get(f"{API}/measurements").json()}
    assert "Project" not in listed(eve) and m.rsplit("/", 1)[-1] not in ids

    for method, url, options in changes:
        assert vic.request(method, url, **options).status_code == 403, (method, url)
    for method, url, options in for_owner:
        if not url.endswith(me(vic)):  # one can leave, see below
            assert vic.request(method, url, **options).status_code == 403, (method, url)
        assert ed.request(method, url, **options).status_code == 403, (method, url)
    assert (listed(vic)["Project"]["role"], listed(ed)["Project"]["role"]) == ("view", "edit")
    assert listed(ed)["Project"]["owner"] == "Ann" and listed(ann)["Project"]["members"] == 2
    assert not vic.get(m).json()["mine"] and ed.get(m).json()["mine"]

    for method, url, options in changes:
        r = ed.request(method, url, **options)
        assert r.status_code < 300, (method, url, r.text)


def test_sharing_ends_at_once(samples):
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    m = add(ann, samples, project)
    share(ann, project, bob_name)
    assert bob.get(m).status_code == 200
    assert bob.delete(f"{WS}/{project}/members/{me(bob)}").status_code == 204  # leaves
    assert bob.get(m).status_code == 404 and "Project" not in listed(bob)

    share(ann, project, bob_name, True)
    share(ann, project, bob_name)
    assert listed(bob)["Project"]["role"] == "view"
    assert ann.delete(f"{WS}/{project}/members/{me(bob)}").status_code == 204
    assert ann.delete(f"{WS}/{project}/members/{me(bob)}").status_code == 404
    assert bob.get(m).status_code == 404


def test_sharing_needs_somebody_who_was_here():
    ann, ann_name = person("Ann")
    url = f"{WS}/{create(ann)}/members"
    r = ann.put(url, json={"username": "nobody@example.com"})
    assert r.status_code == 404 and "has not signed in" in r.json()["detail"]
    assert ann.put(url, json={"username": ann_name}).status_code == 409


def test_a_recording_for_everyone_does_not_open_its_workspace(samples):
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    project = create(ann)
    m = add(ann, samples, project)
    ann.patch(m, json={"shared": True})
    seen = bob.get(m).json()
    assert seen["workspace_id"] is None and seen["owner"] == "Ann" and not seen["mine"]
    assert bob.get(f"{m}/original").content == (samples / "sample.asc").read_bytes()
    assert bob.get(f"{API}/displays", params={"workspace": project}).status_code == 404


def test_uploads_count_for_the_owner(entra, monkeypatch, samples):  # noqa: F811
    (ann, _), (ed, ed_name) = person("Ann"), person("Ed")
    project = create(ann)
    share(ann, project, ed_name, True)
    m = add(ed, samples, project)
    assert ed.get(f"{API}/storage/usage").json()["own_bytes"] == 0
    used = ann.get(f"{API}/storage/usage").json()["own_bytes"]
    assert used > 0
    monkeypatch.setattr(entra, "quota_bytes", used + 5)
    body = {"filename": "b.asc", "size_bytes": 10, "workspace_id": project}
    r = ed.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 413 and "for Ann, who owns this workspace" in r.json()["detail"]
    # Moving it to another workspace of Ann needs no room, but one of Ed does.
    assert ann.patch(m, json={"workspace_id": me(ann)}).status_code == 200
    ann.patch(m, json={"workspace_id": project})
    monkeypatch.setattr(entra, "quota_bytes", used - 1)
    r = ed.patch(m, json={"workspace_id": me(ed)})
    assert r.status_code == 413 and "your limit" in r.json()["detail"]
    assert ann.get(m).json()["workspace_id"] == project


def test_a_moved_recording_takes_its_dbc_along(samples):
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project, m, database = create(ann), add(ann, samples), dbc(ann, samples)
    ann.post(f"{m}/databases", json={"database_id": database, "can_channel": 1})
    ann.post(f"{m}/bookmarks", json={"start_ns": 5, "end_ns": 5, "text": "here"})
    before = ann.get(f"{m}/channels").json()
    assert before

    share(ann, project, bob_name)
    assert bob.patch(m, json={"workspace_id": project}).status_code == 404
    assert ann.patch(m, json={"workspace_id": create(bob)}).status_code == 404
    assert ann.patch(m, json={"workspace_id": project}).json()["workspace_id"] == project
    assert ann.get(f"{m}/channels").json() == before == bob.get(f"{m}/channels").json()
    assert [b["text"] for b in bob.get(f"{m}/bookmarks").json()] == ["here"]
    (copy,) = ann.get(f"{API}/databases", params={"workspace": project}).json()
    (used,) = ann.get(f"{m}/databases").json()
    assert used["database_id"] == copy["id"] != database
    # The DBC of the first workspace is free, and both workspaces know it for later recordings.
    assert ann.delete(f"{API}/databases/{database}").status_code == 204
    later = add(ann, samples, project)
    assert [a["filename"] for a in ann.get(f"{later}/databases").json()] == ["a.dbc"]


def test_both_workspaces_remember_the_dbc(samples):
    ann, _ = person("Ann")
    project, m = create(ann), add(ann, samples)
    ann.post(f"{m}/databases", json={"database_id": dbc(ann, samples), "can_channel": 1})
    ann.patch(m, json={"workspace_id": project})
    (a,) = ann.get(f"{m}/databases").json()
    for workspace in (None, project):
        new = add(ann, samples, workspace)
        assert len(ann.get(f"{new}/databases").json()) == 1
    # Removing it in one of them changes nothing in the other one.
    ann.delete(f"{m}/databases/{a['id']}")
    assert ann.get(f"{add(ann, samples, project)}/databases").json() == []
    assert len(ann.get(f"{add(ann, samples)}/databases").json()) == 1


def test_only_ready_recordings_move(samples):
    ann, _ = person("Ann")
    body = {"filename": "b.asc", "size_bytes": 10}
    mid = ann.post(f"{API}/measurements/uploads", json=body).json()["id"]
    r = ann.patch(f"{API}/measurements/{mid}", json={"workspace_id": create(ann)})
    assert r.status_code == 409


def test_a_recording_can_be_gone_while_its_workspace_is_deleted():
    """The job that removes an unfinished upload can end at the very same moment."""
    ann, _ = person("Ann")
    project = create(ann)
    waiting = {"filename": "b.asc", "size_bytes": 10, "workspace_id": project}
    mid = ann.post(f"{API}/measurements/uploads", json=waiting).json()["id"]
    with session_scope() as s:
        s.get_one(Measurement, mid).status = Status.DELETING
        s.get_one(Workspace, project).trashed_at = utcnow()

    def gone(connection, _cursor, statement, *_):
        if statement.startswith("UPDATE measurements SET workspace_id"):
            connection.exec_driver_sql(f"DELETE FROM measurements WHERE id = '{mid}'")

    event.listen(get_engine(), "before_cursor_execute", gone)
    try:
        assert ann.delete(f"{API}/trash/workspaces/{project}").status_code == 202
    finally:
        event.remove(get_engine(), "before_cursor_execute", gone)
    with session_scope() as s:
        assert s.get(Workspace, project) is None and s.get(Measurement, mid) is None


def test_deleting_removes_everything_in_it(samples):
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    m, database, kept = add(ann, samples, project), dbc(ann, samples, project), add(ann, samples)
    ann.post(f"{m}/databases", json={"database_id": database, "can_channel": 1})
    where = {"workspace": project}
    ann.put(f"{API}/displays", json={"name": "D", "content": {}}, params=where)
    waiting = {"filename": "b.asc", "size_bytes": 10, "workspace_id": project}
    ann.post(f"{API}/measurements/uploads", json=waiting)
    share(ann, project, bob_name)
    storage, mid = get_storage(), m.rsplit("/", 1)[-1]
    assert storage.database_path(database).exists()

    assert ann.delete(f"{WS}/{project}").status_code == 202
    assert ann.get(m).status_code == bob.get(m).status_code == 404
    assert set(listed(ann)) == {"My workspace"} == set(listed(bob))
    assert storage.database_path(database).exists(), "it can still be restored"
    assert bob.delete(f"{API}/trash/workspaces/{project}").status_code == 404
    assert ann.delete(f"{API}/trash/workspaces/{project}").status_code == 202
    assert not storage.database_path(database).exists()
    wait_for(lambda: not storage.processed_dir(mid).exists())
    wait_for(lambda: not (storage.root / "originals" / mid).exists())
    assert ann.get(kept).status_code == 200


def test_uploads_without_a_workspace_go_to_the_first_one(samples):
    ann, _ = person("Ann")
    mid, _ = upload(ann, samples / "sample.asc")
    assert ann.get(f"{API}/measurements/{mid}").json()["workspace_id"] == me(ann)


def test_an_older_database_is_taken_over(tmp_path):
    path = tmp_path / "old.db"
    env = {**os.environ, "MV_DATABASE_URL": f"sqlite:///{path}", "MV_DATA_DIR": str(tmp_path)}

    def alembic(*args):
        command = [sys.executable, "-m", "alembic", *args]
        folder = Path(__file__).parent.parent
        r = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr

    alembic("upgrade", "0005")
    db = sqlite3.connect(path)
    now = "2026-12-01 08:00:00.000000"
    db.execute("INSERT INTO users VALUES ('ann', 't', 'o', 'ann@x', 'Ann', 1, ?, ?)", (now, now))
    for mid, owner in (("m1", "ann"), ("old", None)):
        db.execute(
            "INSERT INTO measurements (id, owner_id, shared, filename, format, size_bytes,"
            " processed_bytes, chunk_bytes, status, progress, warnings, keep, created_at,"
            " last_opened_at) VALUES (?, ?, 0, 'a.blf', 'blf', 1, 0, 1, 'READY', 1, '[]', 0, ?, ?)",
            (mid, owner, now, now),
        )
    db.execute("INSERT INTO bus_databases VALUES ('d', 'ann', 'a.dbc', 'x', 5, 0, ?)", (now,))
    db.execute(
        "INSERT INTO database_attachments (id, measurement_id, database_id, can_channel, j1939,"
        " matched_messages, warnings, created_at) VALUES ('a', 'm1', 'd', 1, 0, 4, '[]', ?)",
        (now,),
    )
    db.execute(
        "INSERT INTO database_choices VALUES ('c', 'ann', 'm1', 'a.blf', 'd', 1, 0, 4, ?)", (now,)
    )
    db.execute("INSERT INTO bookmarks VALUES ('b', 'm1', 1, 1, 'text', ?)", (now,))
    db.execute("INSERT INTO displays VALUES ('s', 'ann', 'D', '{}', ?)", (now,))
    db.execute(
        "INSERT INTO check_names (owner, counters, checksums) VALUES ('ann', '[\"X\"]', '[]')"
    )
    db.commit()

    def counts():
        tables = ("measurements", "bus_databases", "database_attachments", "database_choices",
                  "bookmarks", "displays", "check_names")  # fmt: skip
        return [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables]

    before = counts()
    alembic("upgrade", "head")
    alembic("check")  # the tables are those of the models
    assert counts() == before == [2, 1, 1, 1, 1, 1, 1]
    assert db.execute("SELECT id, owner_id, name FROM workspaces").fetchall() == [
        ("ann", "ann", "My workspace")
    ]
    rows = db.execute("SELECT id, workspace_id, uploaded_by_id FROM measurements ORDER BY id")
    assert rows.fetchall() == [("m1", "ann", "ann"), ("old", None, None)]
    assert db.execute("SELECT role FROM users").fetchone() == ("user",)
    assert db.execute("SELECT last_used_at FROM workspaces").fetchone() == (now,)
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []

    # Back again, with the same DBC in a second workspace
    db.execute(
        "INSERT INTO workspaces (id, owner_id, name, created_at) VALUES ('w2', 'ann', 'Two', ?)",
        (now,),
    )
    db.execute("UPDATE measurements SET status = 'TRASHED', trashed_at = ? WHERE id = 'm1'", (now,))
    db.execute("INSERT INTO bus_databases VALUES ('e', 'w2', 'a.dbc', 'x', 5, 0, ?, '[]')", (now,))
    db.execute("UPDATE database_attachments SET database_id = 'e'")
    db.execute("UPDATE measurements SET workspace_id = 'w2' WHERE id = 'm1'")
    db.commit()
    alembic("downgrade", "0005")
    assert counts() == before
    row = db.execute("SELECT owner_id, status FROM measurements WHERE id = 'm1'").fetchone()
    assert row == ("ann", "READY"), "what was deleted is back, because it cannot be hidden"
    assert db.execute("SELECT database_id FROM database_attachments").fetchone() == ("d",)
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    db.close()
