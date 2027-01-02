"""Whether each part of the server works, and who is told when one does not."""

import os
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import API, upload_ready
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_notifications import bell, empty, smtp, unread  # noqa: F401
from test_workspaces import person

from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.domain.models import Job, JobState, Measurement, ServerProblem, ServerSign, utcnow
from app.services import jobs, server_state
from app.services.server_state import Part, State
from app.workers import celery_app

pytestmark = pytest.mark.usefixtures("entra")


@pytest.fixture(autouse=True)
def nothing_known(client):
    def clear():
        with session_scope() as s:
            s.query(ServerSign).delete()
            s.query(ServerProblem).delete()
            s.query(Job).filter(Job.state.in_([JobState.QUEUED, JobState.RUNNING])).delete()

    clear()
    yield
    clear()


@pytest.fixture
def celery(monkeypatch):
    """As on a server, with a Redis that answers"""
    monkeypatch.setattr(get_settings(), "job_backend", "celery")
    good = server_state.Look(Part.REDIS, State.GOOD, "Answers.")
    monkeypatch.setattr(server_state, "_redis", lambda: good)


def states():
    with session_scope() as s:
        return {x.part: x for x in server_state.look(s)}


def signed(part, minutes=0, error="", next_in=None):
    """The last sign of life of this part, so many minutes ago"""
    now = utcnow()
    with session_scope() as s:
        s.query(ServerSign).filter(ServerSign.part == part).delete()
        at, next_at = now - timedelta(minutes=minutes), next_in and now + next_in
        s.add(ServerSign(part=part, at=at, error=error, next_at=next_at))


def waiting(measurement_id, kind, minutes, state=JobState.QUEUED, alive=True):
    now = utcnow()
    beat = now if alive else now - jobs.LOST_AFTER - timedelta(minutes=1)
    with session_scope() as s:
        created = now - timedelta(minutes=minutes)
        job = Job(measurement_id=measurement_id, kind=kind, state=state, created_at=created)
        job.heartbeat_at = beat if state == JobState.RUNNING else None
        s.add(job)


@pytest.fixture(scope="module")
def recording(client, samples):
    return upload_ready(client, samples / "sample.asc")["id"]


def test_all_is_good_during_development():
    found = states()
    assert list(found) == list(Part)[1:3] + [
        Part.CLOCK, Part.REDIS, Part.DATABASE, Part.DISK, Part.BACKUP, Part.ASSISTANT, Part.MODELS
    ]  # fmt: skip
    off = {Part.BACKUP, Part.ASSISTANT}
    assert {x for x in found if found[x].state == State.OFF} == off
    assert all(x.state == State.GOOD for x in found.values() if x.part not in off)


def test_a_job_that_nobody_begins(recording):
    waiting(recording, "ingest", 10)
    assert states()[Part.HEAVY].state == State.GOOD, "a few minutes are normal"
    waiting(recording, "ingest", 20)
    x = states()[Part.HEAVY]
    assert x.state == State.BAD and "20 minutes" in x.text and "worker-heavy" in x.text
    waiting(recording, "ingest", 60, JobState.RUNNING, alive=False)
    assert states()[Part.HEAVY].state == State.BAD, "its worker has disappeared"
    waiting(recording, "ingest", 60, JobState.RUNNING)
    x = states()[Part.HEAVY]
    assert x.state == State.WARNING and "1 running, 2 waiting" in x.text
    assert states()[Part.LIGHT].state == State.GOOD


def test_what_may_wait_long(recording):
    waiting(recording, "delete", 60)  # for the jobs of its recording
    waiting(recording, "check", 60)  # until nothing else is to do
    assert states()[Part.LIGHT].state == states()[Part.HEAVY].state == State.GOOD


def test_the_clock(celery, recording):
    assert states()[Part.CLOCK].state == State.BAD
    celery_app.reconcile_task()
    assert states()[Part.CLOCK].state == State.GOOD
    signed(Part.CLOCK, 6)
    assert "6 minutes" in states()[Part.CLOCK].text and states()[Part.CLOCK].state == State.BAD
    # Its sign waits behind long jobs
    waiting(recording, "bus", 10, JobState.RUNNING)
    assert states()[Part.CLOCK].state == State.GOOD
    signed(Part.CLOCK, 31)
    assert states()[Part.CLOCK].state == State.BAD


def test_parts_that_do_not_answer(monkeypatch):
    monkeypatch.setattr(get_settings(), "job_backend", "celery")
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(get_settings(), "models_url", "http://127.0.0.1:1")
    found = states()
    for part in (Part.REDIS, Part.MODELS):
        assert found[part].state == State.BAD and "127.0.0.1" not in found[part].text


def test_the_disk(monkeypatch):
    monkeypatch.setattr(get_settings(), "disk_warn_percent", 80)
    monkeypatch.setattr(get_settings(), "disk_block_percent", 90)
    for used, state in ((70, State.GOOD), (85, State.WARNING), (91, State.BAD)):
        monkeypatch.setattr(server_state, "used_percent", lambda used=used: used)
        assert states()[Part.DISK].state == state


def test_the_connections_of_the_database(monkeypatch):
    for used, state in ((100, State.GOOD), (160, State.WARNING), (195, State.BAD)):
        monkeypatch.setattr(server_state, "connections", lambda s, used=used: (used, 200))
        assert states()[Part.DATABASE].state == state


def test_the_backup():
    signed(Part.BACKUP, 60, next_in=timedelta(hours=23))
    assert states()[Part.BACKUP].state == State.GOOD
    signed(Part.BACKUP, 1500, next_in=-timedelta(hours=5))
    assert states()[Part.BACKUP].state == State.GOOD, "it can still be running"
    signed(Part.BACKUP, 1500, next_in=-timedelta(hours=7))
    x = states()[Part.BACKUP]
    assert x.state == State.BAD and "7 hours ago" in x.text
    signed(Part.BACKUP, 60, error="The bucket for the backups cannot be read.")
    x = states()[Part.BACKUP]
    assert x.state == State.BAD and "bucket" in x.text and x.at


def test_the_assistant(monkeypatch):
    monkeypatch.setattr(server_state.ai, "available", lambda: True)
    assert states()[Part.ASSISTANT].state == State.GOOD, "the API does it"
    monkeypatch.setattr(get_settings(), "assistant_containers", 2)
    monkeypatch.setattr(get_settings(), "ai_background", 4)
    assert states()[Part.ASSISTANT].state == State.BAD
    server_state.give_sign(Part.ASSISTANT)
    assert states()[Part.ASSISTANT].state == State.GOOD


# ---------------------------------------------------------------- telling


def pass_time(**time):
    with session_scope() as s:
        for x in s.query(ServerProblem):
            x.since -= timedelta(**time)
            x.told_at = x.told_at and x.told_at - timedelta(**time)
        if watch := s.get(ServerSign, "watch"):
            watch.at -= timedelta(**time)


def test_administrators_are_told_once_a_day(root):  # noqa: F811
    ann, _ = person("Ann")
    signed(Part.BACKUP, 60, error="The last backup is not complete.")
    server_state.watch()  # begins to count
    pass_time(minutes=1)
    server_state.watch()
    assert unread(root) == [], "a restart is not worth a message"
    for _ in range(3):
        pass_time(minutes=5)
        server_state.watch()
    assert unread(root) == ["The backup is not working"] and unread(ann) == []
    item = bell(root)["items"][0]
    assert (
        item["topic"] == "server" and item["link"] == "#/admin" and "not complete" in item["text"]
    )

    root.put(f"{API}/notifications/read", json={"ids": None})
    pass_time(hours=5)
    server_state.watch()
    assert unread(root) == [], "somebody has read it"
    pass_time(hours=20)
    server_state.watch()
    assert unread(root) == ["The backup is not working"], "but it still does not work"

    signed(Part.BACKUP)
    pass_time(minutes=1)
    server_state.watch()
    assert unread(root) == [], "nothing to do any more"
    with session_scope() as s:
        assert s.query(ServerProblem).count() == 0


def test_only_administrators_choose_these_e_mails(root, smtp):  # noqa: F811
    ann, _ = person("Ann")
    assert "server" in bell(root)["mail"]["topics"] and "server" not in bell(ann)["mail"]["topics"]


def test_only_one_process_looks(monkeypatch):
    looked = []
    monkeypatch.setattr(server_state, "look", lambda s: looked.append(1) or [])
    server_state.watch()
    pass_time(minutes=1)
    for _ in range(4):
        server_state.watch()
    assert len(looked) == 1


def test_e_mails_without_a_worker(root, smtp, celery, recording):  # noqa: F811
    """The clock sends e-mails, so nobody would hear that it has stopped."""
    signed(Part.CLOCK, 60)
    server_state.watch()
    for _ in range(3):
        pass_time(minutes=5)
        with session_scope() as s:
            for x in s.query(server_state.notifications.Notification):
                x.mail_at = utcnow()
        server_state.watch()
    assert len(smtp.mails) == 1, smtp.mails
    assert "clock" in str(smtp.mails[0])


def test_the_page(root, recording):  # noqa: F811
    with session_scope() as s:
        job = Job(measurement_id=recording, kind="decode", state=JobState.FAILED, error="Broken")
        job.finished_at = utcnow()
        old = Job(measurement_id=recording, kind="decode", state=JobState.FAILED, error="Old")
        old.finished_at = utcnow() - timedelta(days=8)
        s.add_all([job, old])
        name = s.get(Measurement, recording).filename
    signed(Part.BACKUP, 60, error="The last backup is not complete.")
    server_state.watch()
    pass_time(minutes=1)
    server_state.watch()
    r = root.get(f"{ADMIN}/server").json()
    backup = next(x for x in r["parts"] if x["part"] == "backup")
    assert backup["state"] == "bad" and backup["since"] and backup["at"]
    assert all(x["since"] is None for x in r["parts"] if x["state"] != "bad")
    mine = [x for x in r["failed"] if x["measurement_id"] == recording]
    assert [(x["error"], x["filename"]) for x in mine] == [("Broken", name)]


# ---------------------------------------------------------------- infra/backup.sh


@pytest.mark.skipif(
    not shutil.which("psql") or get_engine().dialect.name != "postgresql", reason="PostgreSQL"
)
def test_the_backup_gives_its_sign():
    """With the real script, because no other part of the tests runs its SQL."""
    url = get_engine().url
    script = (Path(__file__).parents[2] / "infra" / "backup.sh").read_text("utf-8")
    script = re.sub(r'\ncase "\$\{1:-\}" in\n.*', "\n", script, flags=re.DOTALL)
    env = {**os.environ, "PGHOST": url.host, "PGPORT": str(url.port or 5432)}
    env |= {"PGUSER": url.username, "PGPASSWORD": url.password, "PGDATABASE": url.database}

    def report(text):
        command = ["bash", "-c", f'{script}\nreport "$1"', "backup", text]
        subprocess.run(command, env=env, check=True, capture_output=True)
        with session_scope() as s:
            return s.get(ServerSign, "backup")

    good = report("")
    assert good.error == "" and timedelta(0) < good.next_at - utcnow() <= timedelta(days=1)
    bad = report("It's gone; DROP TABLE users")
    assert bad.error == "It's gone; DROP TABLE users" and bad.at == good.at and not bad.next_at
