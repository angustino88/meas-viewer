"""Restoring what was deleted, changing several recordings at once, and who has uploaded them."""

import uuid
from datetime import timedelta
from threading import Event

import pytest
from conftest import API, wait_for
from test_auth import entra  # noqa: F401
from test_workspaces import WS, add, create, dbc, listed, me, person, share

from app.core.db import session_scope
from app.domain.models import CheckResult, Job, Measurement, Workspace, utcnow
from app.services import auto_checks, maintenance, uploads
from app.storage.local import get_storage

pytestmark = pytest.mark.usefixtures("entra")

TRASH = f"{API}/trash"


def bulk(b, action, *recordings, **more):
    ids = [m.rsplit("/", 1)[-1] for m in recordings]
    r = b.post(f"{API}/measurements/bulk", json={"ids": ids, "action": action, **more})
    assert r.status_code == 200, r.text
    return r.json()


def names(b):
    return [m["filename"] for m in b.get(TRASH).json()["recordings"]]


def files_exist(m):
    return (get_storage().root / "originals" / m.rsplit("/", 1)[-1]).exists()


def test_a_deleted_recording_can_be_restored(samples):
    (ann, _), (vic, vic_name), (ed, ed_name) = person("Ann"), person("Vic"), person("Ed")
    project = create(ann)
    m = add(ann, samples, project)
    ann.post(f"{m}/bookmarks", json={"start_ns": 5, "end_ns": 5, "text": "here"})
    ann.patch(m, json={"shared": True})
    share(ann, project, vic_name)
    share(ann, project, ed_name, True)
    assert ed.delete(m).status_code == 202
    for b in (ann, vic, ed):
        assert b.get(m).status_code == b.get(f"{m}/channels").status_code == 404
        assert m.rsplit("/", 1)[-1] not in [x["id"] for x in b.get(f"{API}/measurements").json()]
    assert ann.get(f"{API}/storage/usage").json()["own_bytes"] == 0
    assert listed(ann)["Project"]["recordings"] == 0

    (row,) = ann.get(TRASH).json()["recordings"]
    assert (row["workspace"], row["trashed_by"]) == ("Project", "Ed")
    assert names(ed) == ["sample.asc"] and names(vic) == []
    assert bulk(vic, "restore", m)["problems"][0]["filename"] is None
    assert bulk(ann, "restore", m)["done"]
    assert [x["text"] for x in ann.get(f"{m}/bookmarks").json()] == ["here"]
    assert vic.get(m).json()["status"] == "READY" and names(ann) == []
    assert bulk(ann, "restore", m)["problems"], "it is not deleted any more"

    ann.delete(m)
    assert bulk(ann, "remove", m)["done"] and names(ann) == []
    wait_for(lambda: not files_exist(m))


def test_a_restored_recording_is_checked_when_it_was_not(samples):
    ann, _ = person("Ann")
    m = add(ann, samples)
    wait_for(lambda: (ann.get(m).json()["checks"] or {}).get("state") == "DONE")
    ann.delete(m)
    with session_scope() as s:  # as if the check had started only now
        s.delete(s.get(CheckResult, m.rsplit("/", 1)[-1]))
    assert bulk(ann, "restore", m)["done"]
    wait_for(lambda: (ann.get(m).json()["checks"] or {}).get("state") == "DONE")


def test_deleting_does_not_wait_long_for_a_running_check(samples, monkeypatch):
    ann, _ = person("Ann")
    started, go_on = Event(), Event()

    def slow(measurement_id, storage, report):
        started.set()
        go_on.wait(20)
        report(None)  # stops here, because the recording is deleted

    monkeypatch.setattr(auto_checks, "run", slow)
    m = add(ann, samples)
    assert started.wait(20)
    ann.delete(m)
    assert bulk(ann, "remove", m)["done"]
    mid = m.rsplit("/", 1)[-1]

    def returned():
        with session_scope() as s:
            job = s.query(Job).filter_by(measurement_id=mid, kind="delete").one()
            return job.state == "QUEUED" and job.heartbeat_at

    wait_for(returned)
    assert files_exist(m)
    go_on.set()
    wait_for(lambda: not files_exist(m), timeout=5)


def test_unfinished_uploads_are_deleted_for_good(samples):
    ann, _ = person("Ann")
    r = ann.post(f"{API}/measurements/uploads", json={"filename": "b.asc", "size_bytes": 10})
    assert ann.delete(f"{API}/measurements/{r.json()['id']}").status_code == 202
    assert names(ann) == []


def test_restoring_needs_room(entra, monkeypatch, samples):  # noqa: F811
    ann, _ = person("Ann")
    project = create(ann)
    m, other = add(ann, samples), add(ann, samples, project)
    ann.delete(m)
    ann.delete(f"{WS}/{project}")
    monkeypatch.setattr(entra, "person_quota_bytes", 10)
    with session_scope() as s:
        s.get_one(Workspace, project).team.quota_bytes = 10
    assert "your limit" in bulk(ann, "restore", m)["problems"][0]["detail"]
    r = ann.post(f"{TRASH}/workspaces/{project}/restore")
    assert r.status_code == 413 and ann.get(other).status_code == 404


def test_the_trash_is_emptied_after_some_days(samples):
    ann, _ = person("Ann")
    project = create(ann)
    old, new = add(ann, samples), add(ann, samples)
    inside, database = add(ann, samples, project), dbc(ann, samples, project)
    for m in (old, new):
        ann.patch(m, json={"keep": True})
        ann.delete(m)
    ann.delete(f"{WS}/{project}")
    maintenance.run()
    assert len(names(ann)) == 2 and files_exist(old) and files_exist(inside)

    with session_scope() as s:
        s.get(Measurement, old.rsplit("/", 1)[-1]).trashed_at = utcnow() - timedelta(days=8)
        # Its time would have come long ago, but it goes together with its workspace.
        s.get(Measurement, inside.rsplit("/", 1)[-1]).last_opened_at = utcnow() - timedelta(days=30)
    maintenance.run()
    assert len(names(ann)) == 1 and files_exist(inside)
    wait_for(lambda: not files_exist(old))
    with session_scope() as s:
        s.get(Workspace, project).trashed_at = utcnow() - timedelta(days=8)
    maintenance.run()
    assert ann.get(TRASH).json()["workspaces"] == []
    wait_for(lambda: not files_exist(inside))
    assert not get_storage().database_path(database).exists() and files_exist(new)


def test_the_trash_makes_room_on_a_full_disk(entra, monkeypatch, samples):  # noqa: F811
    ann, _ = person("Ann")
    m = add(ann, samples)
    body = {"filename": "b.asc", "size_bytes": 10}

    def start(free):
        storage = get_storage()
        monkeypatch.setattr(type(storage), "disk_usage", lambda _: (10**12, free))
        return ann.post(f"{API}/measurements/uploads", json=body)

    monkeypatch.setattr(entra, "disk_block_percent", 90)
    level = 10**11
    assert start(level - 1).status_code == 507 and files_exist(m)
    ann.delete(m)
    assert "Delete files" in start(level // 2).json()["detail"], "the trash would not be enough"
    assert names(ann) == ["sample.asc"]
    assert "Try again" in start(level - 1).json()["detail"]
    assert names(ann) == []
    wait_for(lambda: not files_exist(m))


def test_a_deleted_workspace_can_be_restored(samples):
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    m, deleted_before = add(ann, samples, project), add(ann, samples, project)
    ann.patch(m, json={"shared": True})
    ann.delete(deleted_before)
    share(ann, project, bob_name)
    waiting = {"filename": "b.asc", "size_bytes": 10, "workspace_id": project}
    ann.post(f"{API}/measurements/uploads", json=waiting)
    assert bob.delete(f"{WS}/{project}").status_code == 403
    assert ann.delete(f"{WS}/{project}").status_code == 202
    ids = [x["id"] for x in bob.get(f"{API}/measurements").json()]
    assert m.rsplit("/", 1)[-1] not in ids, "also what was shared with everyone is hidden"
    assert bob.get(m).status_code == ann.get(m).status_code == 404 and "Project" not in listed(bob)

    (row,) = ann.get(TRASH).json()["workspaces"]
    assert row["recordings"] == 1 and names(ann) == [], "its own trash comes back with it"
    assert bob.post(f"{TRASH}/workspaces/{project}/restore").status_code == 404
    create(ann)  # with the same name
    with session_scope() as s:
        s.get(Measurement, m.rsplit("/", 1)[-1]).last_opened_at = utcnow() - timedelta(days=20)
    assert ann.post(f"{TRASH}/workspaces/{project}/restore").status_code == 204
    maintenance.run()
    assert bob.get(m).json()["workspace_id"] == project
    assert "Project (2)" in listed(bob) and len(names(ann)) == 1
    assert ann.post(f"{TRASH}/workspaces/{project}/restore").status_code == 404


def test_several_at_once(samples):
    (ann, _), (vic, vic_name) = person("Ann"), person("Vic")
    a, b, project = add(ann, samples), add(ann, samples), create(ann)
    share(ann, project, vic_name)
    missing = f"/{uuid.uuid4().hex}"
    r = bulk(ann, "move", a, missing, b, workspace_id=project)
    assert len(r["done"]) == 2 and [x["id"] for x in r["problems"]] == [missing[1:]]
    assert {vic.get(m).json()["workspace_id"] for m in (a, b)} == {project}
    assert all(ann.get(m).json()["keep"] for m in (a, b) if bulk(ann, "keep", a, b))
    bulk(ann, "release", a)
    assert [ann.get(m).json()["keep"] for m in (a, b)] == [False, True]
    (problem, _) = bulk(vic, "delete", a, b)["problems"]
    assert problem["detail"] == "You can only view this file."
    assert problem["filename"] == "sample.asc"
    assert bulk(ann, "delete", a, b)["problems"] == [] and len(names(ann)) == 2
    r = ann.post(f"{API}/measurements/bulk", json={"ids": [], "action": "delete"})
    assert r.status_code == 422


def test_who_has_uploaded_it(samples):
    (ann, _), (ed, ed_name), (eve, _) = person("Ann"), person("Ed"), person("Eve")
    project = create(ann)
    share(ann, project, ed_name, True)
    m = add(ed, samples, project)
    assert ann.get(m).json()["uploaded_by"] == ed.get(m).json()["uploaded_by"] == "Ed"
    bulk(ann, "move", m, workspace_id=me(ann))
    assert ann.get(m).json()["uploaded_by"] == "Ed"
    ann.patch(m, json={"shared": True})
    assert eve.get(m).json()["uploaded_by"] is None


def test_the_same_file_again_after_it_was_deleted(samples):
    ann, _ = person("Ann")
    m = add(ann, samples)
    with session_scope() as s:
        row = s.get(Measurement, m.rsplit("/", 1)[-1])
        mark, size = row.fingerprint, row.size_bytes
        assert uploads.find_duplicate(s, row.workspace_id, mark, size)
    ann.delete(m)
    with session_scope() as s:
        assert not uploads.find_duplicate(s, me(ann), mark, size)
