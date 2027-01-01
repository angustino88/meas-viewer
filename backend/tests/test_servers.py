"""What more than one PC needs: whether this one can answer, files of its own, and jobs that got
lost. See docs/design/load-balancer.md."""

import asyncio
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import timedelta

import pytest
from celery.signals import worker_init
from conftest import API, query, signals_by_name, upload, wait_for
from sqlalchemy import select
from test_unpacked import converted

from app.agent import runner
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import Job, JobState, utcnow
from app.main import app, lifespan
from app.query import export, unpacked
from app.services import jobs, maintenance, ready, uploads
from app.storage.check import check_mounted
from app.storage.local import LocalStorage, get_storage
from app.workers import celery_app


@pytest.fixture(autouse=True)
def new_answers(monkeypatch):
    checks = [ready._Check(x.name, x.ask) for x in ready._checks]
    monkeypatch.setattr(ready, "_checks", checks)
    monkeypatch.setattr(ready, "FRESH", -1)
    return {x.name: x for x in checks}


def test_ready(client):
    r = client.get("/api/ready")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_not_ready_without_the_database(client, new_answers, caplog):
    def broken():
        raise OSError("connection refused by 10.0.0.1")

    good, new_answers["database"].ask = new_answers["database"].ask, broken
    for _ in range(3):
        r = client.get("/api/ready")
        assert r.status_code == 503 and r.json()["problems"] == ["database"]
        assert "10.0.0.1" not in r.text, "everybody can read it"
    assert client.get("/api/health").status_code == 200, "Docker must not start it again"
    assert caplog.text.count("refused") == 1, "not every few seconds"
    new_answers["database"].ask = good
    assert client.get("/api/ready").status_code == 200


def test_not_ready_without_the_folder(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "gone")
    assert client.get("/api/ready").json()["problems"] == ["files"]
    assert not (tmp_path / "gone").exists(), "looking does not create it"


def test_a_storage_that_hangs(client, monkeypatch, new_answers):
    monkeypatch.setattr(ready, "SECONDS", 0.2)
    back, asked = threading.Event(), []
    new_answers["files"].ask = lambda: asked.append(1) or back.wait(20)
    begin = time.monotonic()
    for _ in range(3):
        assert client.get("/api/ready").json()["problems"] == ["files"]
    assert time.monotonic() - begin < 5 and len(asked) == 1, "threads do not pile up"
    back.set()
    wait_for(lambda: client.get("/api/ready").status_code == 200)


def test_an_answer_counts_for_a_moment(client, monkeypatch, new_answers):
    monkeypatch.setattr(ready, "FRESH", 60)
    asked = []
    new_answers["database"].ask = lambda: asked.append(1)
    for _ in range(5):
        assert client.get("/api/ready").status_code == 200
    assert len(asked) == 1


def test_does_not_start_with_a_folder_that_is_not_mounted(mf4, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    with pytest.raises(SystemExit, match="mounted"):
        check_mounted()
    assert not list(tmp_path.iterdir())
    (tmp_path / "originals").mkdir()  # the way out that the message names
    check_mounted()


def test_no_process_makes_the_folders_of_a_disk_that_is_not_mounted(mf4, monkeypatch, tmp_path):
    """With these folders, all others would start. Docker starts them in any order."""
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    monkeypatch.setattr(runner, "run", lambda stop: get_storage())
    with pytest.raises(SystemExit, match="mounted"):
        worker_init.send(None)
    with pytest.raises(SystemExit, match="mounted"):
        runner.main()
    with pytest.raises(SystemExit, match="mounted"):
        asyncio.run(anext(lifespan(app).gen))
    assert not list(tmp_path.iterdir())


def test_a_new_server_starts_with_an_empty_folder(tmp_path):
    env = {**os.environ, "DATA_DIR": str(tmp_path), "DATABASE_URL": f"sqlite:///{tmp_path}/a.db"}
    # A worker starts its processes as copies of itself. They must not share a connection.
    code = """
from celery.signals import worker_init
from app.core.db import get_engine
from app.domain.models import Base
import app.workers.celery_app
for make in (lambda _: None, Base.metadata.create_all):
    make(get_engine())
    worker_init.send(None)
    assert not get_engine().pool.checkedin()
"""
    subprocess.run([sys.executable, "-c", code], env=env, check=True)


def test_an_empty_setting_is_none(monkeypatch):
    for text, found in (("", None), ("/local", "/local")):
        monkeypatch.setenv("LOCAL_DIR", text)
        assert Settings().local_dir == (found and type(Settings().data_dir)(found))


def test_without_the_setting_all_is_in_one_folder(tmp_path):
    storage = LocalStorage(tmp_path)
    assert storage.unpacked == tmp_path / "unpacked" and storage.local_tmp == storage.tmp
    assert storage.is_one_disk() and storage.local_disk_usage() == storage.disk_usage()


@pytest.fixture
def own(client, monkeypatch, tmp_path):
    """LOCAL_DIR of this PC"""
    monkeypatch.setattr(get_settings(), "local_dir", tmp_path / "own")
    return get_storage()


def test_only_copies_are_in_the_own_folder(own, client, mf4, monkeypatch):
    assert own.unpacked == own.local / "unpacked" != own.root / "unpacked"
    assert own.tmp == own.root / "tmp", "files are moved from there"
    monkeypatch.setattr(unpacked, "FEW", 1)
    names = signals_by_name(client, mf4["id"]).values()
    signals = [x["id"] for x in names if x["kind"] == "numeric"][:1]
    span = {"start_ns": 0, "end_ns": 9_000_000_000}
    first = query(client, mf4["id"], signals, **span)

    def is_unpacked():  # another range each time, or the answer is known already
        span["end_ns"] += 1
        query(client, mf4["id"], signals, **span)
        return list((own.unpacked / mf4["id"]).rglob("t_ns.i8"))

    wait_for(is_unpacked)
    assert not list((own.root / "unpacked").glob(mf4["id"]))
    again = query(client, mf4["id"], signals, **span)
    assert again["signals"] == first["signals"]

    written, write = [], export.write_csv
    monkeypatch.setattr(export, "write_csv", lambda x, *y: written.append(x) or write(x, *y))
    body = {"signal_ids": signals, "format": "csv", **span}
    r = client.post(f"{API}/measurements/{mf4['id']}/export", json=body)
    assert r.status_code == 200 and r.content
    assert [x.parent for x in written] == [own.local / "tmp"] and not written[0].exists()


def test_each_pc_removes_what_others_have_deleted(own):
    other = LocalStorage(own.root, own.local.parent / "other")
    path, _ = converted(own)
    again, _ = converted(own, "again")
    for storage in (own, other):
        for x in (path, again):
            unpacked.unpack(storage, x, ["f4"])
    again.unlink()  # converted again, under another name
    maintenance.clean_local()
    assert own.unpacked_dir(path).exists() and not own.unpacked_dir(again).exists()
    assert other.unpacked_dir(again).exists(), "only that PC can remove it"

    other.delete_measurement("m")
    assert not (other.unpacked / "m").exists() and (own.unpacked / "m").exists()
    maintenance.clean_local()
    assert not list(own.unpacked.iterdir())


def test_old_files_go_but_not_the_folder_of_duckdb(own):
    duck = own.local_tmp / "duckdb"
    (own.local_tmp / "assistant-x").mkdir()
    duck.mkdir()
    files = [duck / "old", duck / "new", own.local_tmp / "a.csv", own.local_tmp / "new.csv"]
    for x in files:
        x.touch()
    long_ago = (time.time() - 25 * 3600,) * 2
    for x in (files[0], files[2], own.local_tmp / "assistant-x", duck):
        os.utime(x, long_ago)
    assert maintenance.clean_local() == 3
    assert sorted(x.name for x in own.local_tmp.iterdir()) == ["duckdb", "new.csv"]
    assert [x.name for x in duck.iterdir()] == ["new"]


def test_the_own_disk_is_full(own, monkeypatch):
    path, _ = converted(own)
    try:
        unpacked.unpack(own, path, ["f4"])
        monkeypatch.setattr(get_settings(), "disk_warn_percent", 80)
        monkeypatch.setattr(LocalStorage, "local_disk_usage", lambda _: (100, 10))
        maintenance.clean_local()
        assert not any(own.unpacked.rglob("*.f4")) and path.exists()
        unpacked.unpack(own, path, ["f4"])
        assert not any(own.unpacked.rglob("*.f4")), "nothing new on a full disk"
    finally:
        own.delete_measurement("m")


def test_other_disks_get_no_room_from_the_own_one(own, monkeypatch):
    path, _ = converted(own)
    try:
        unpacked.unpack(own, path, ["f4"])
        monkeypatch.setattr(LocalStorage, "is_one_disk", lambda _: False)
        monkeypatch.setattr(LocalStorage, "disk_usage", lambda _: (100, 0))
        assert not maintenance._clear_unpacked()
        with session_scope() as s:
            with pytest.raises(uploads.ServiceError, match="space"):
                monkeypatch.setattr(uploads, "check_quota", lambda *_: None)
                uploads.check_room(s, None, None, 10, own)
        assert any(own.unpacked.rglob("*.f4"))
        monkeypatch.setattr(LocalStorage, "is_one_disk", lambda _: True)
        assert maintenance._clear_unpacked() and not any(own.unpacked.rglob("*.f4"))
    finally:
        own.delete_measurement("m")


def test_what_is_left_from_before_the_setting(own):
    before = own.root / "unpacked" / "m"
    before.mkdir(parents=True, exist_ok=True)
    try:
        maintenance._remove_orphans()
        assert not before.parent.exists()
    finally:
        shutil.rmtree(before.parent, ignore_errors=True)


@pytest.fixture
def lost(client, samples, monkeypatch):
    """A job whose message is gone. The worker is not running."""
    monkeypatch.setattr(jobs, "dispatch", lambda job: None)
    mid, _ = upload(client, samples / "sample.asc")
    with session_scope() as s:
        job = s.scalar(select(Job).where(Job.measurement_id == mid))
        job.created_at = utcnow() - timedelta(hours=7)
        job_id = job.id
    sent = []
    monkeypatch.setattr(jobs, "dispatch", lambda job: sent.append(job.id))

    def ask(minutes, **waiting):
        with session_scope() as s:
            s.get(Job, job_id).dispatched_at = utcnow() - timedelta(minutes=minutes)
        monkeypatch.setattr(jobs, "_is_empty", lambda queue: not waiting.get(queue))
        sent.clear()
        jobs.reconcile()
        return sent.count(job_id)

    yield ask
    with session_scope() as s:
        s.get(Job, job_id).state = JobState.CANCELED


def test_a_lost_message_is_sent_again(lost):
    assert lost(9) == 0, "a worker can be about to start it"
    assert lost(11) == 1
    assert lost(11, heavy=3) == 0, "it is perhaps one of those that wait"
    assert lost(11, light=3) == 1, "another queue"
    assert lost(6 * 60 + 1, heavy=3) == 1


def test_a_queue_that_cannot_be_read_is_not_empty(monkeypatch):
    monkeypatch.setattr(get_settings(), "job_backend", "celery")
    monkeypatch.setattr(celery_app, "waiting", lambda queue: {"light": 0, "heavy": 2}[queue])
    assert jobs._is_empty("light") and not jobs._is_empty("heavy")
    assert not jobs._is_empty("checks")  # KeyError, such as when Redis is away
