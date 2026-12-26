"""DBC files that are attached by themselves, as in an earlier recording."""

import re
import threading
from concurrent.futures import ThreadPoolExecutor

import can
import pytest
from conftest import API, upload_ready
from sqlalchemy import delete, event, select

from app.core.db import get_engine, session_scope
from app.domain.models import DatabaseChoice, Measurement
from app.services import databases, jobs

CAR_A, CAR_B = range(0x100, 0x10A), [0x100, *range(0x300, 0x309)]  # 0x100 is in both


@pytest.fixture(autouse=True)
def nothing_known(client):
    with session_scope() as s:
        s.execute(delete(DatabaseChoice))


def record(client, tmp_path, name, *channels, open_it=False):
    """A recording with these identifiers on CAN 1, CAN 2 and so on"""
    path = tmp_path / name
    with can.Logger(path) as writer:
        for i in range(3):
            for channel, ids in enumerate(channels):
                for n, can_id in enumerate(ids):
                    t = 1 + i / 10 + n / 1000
                    x = can.Message(t, can_id, False, data=bytes(8), channel=channel)
                    writer(x)
    return upload_ready(client, path)["id"]


def dbc(client, name, ids, comment=""):
    text = f'VERSION "{name}{comment}"\n\nBU_: ECU\n\n'
    for x in ids:
        text += f'BO_ {x} M{x:X}: 8 ECU\n SG_ S{x:X} : 0|8@1+ (1,0) [0|255] "" ECU\n\n'
    r = client.post(f"{API}/databases", files={"file": (name, text.encode())})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def attach(client, mid, database, channel=1):
    body = {"database_id": database, "can_channel": channel}
    r = client.post(f"{API}/measurements/{mid}/databases", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def attached(client, mid):
    rows = client.get(f"{API}/measurements/{mid}/databases").json()
    return [(a["can_channel"], a["filename"], a["same_as"]) for a in rows]


def open_it(client, mid):
    assert client.post(f"{API}/measurements/{mid}/open").status_code == 200


def test_a_new_recording_gets_the_same_dbc_files(client, tmp_path):
    monday = record(client, tmp_path, "monday.blf", CAR_A, CAR_B)
    assert attached(client, monday) == []
    attach(client, monday, dbc(client, "a.dbc", CAR_A))
    attach(client, monday, dbc(client, "b.dbc", CAR_B), 2)
    assert attached(client, monday) == [(1, "a.dbc", None), (2, "b.dbc", None)]

    tuesday = record(client, tmp_path, "tuesday.blf", CAR_A, CAR_B)
    assert attached(client, tuesday) == [
        (1, "a.dbc", "monday.blf"),
        (2, "b.dbc", "monday.blf"),
    ]
    groups = client.get(f"{API}/measurements/{tuesday}/channels").json()
    assert len(groups) == 20 and groups[0]["signals"]

    # Only CAN 1, and a part of the messages
    short = record(client, tmp_path, "short.blf", list(CAR_A)[:3])
    assert attached(client, short) == [(1, "a.dbc", "monday.blf")]


def test_recordings_that_were_uploaded_before(client, tmp_path):
    first = record(client, tmp_path, "one.blf", CAR_A)
    second = record(client, tmp_path, "two.blf", CAR_A)
    open_it(client, second)
    assert attached(client, second) == []
    attach(client, first, dbc(client, "a.dbc", CAR_A))
    with ThreadPoolExecutor(4) as pool:  # some browsers at the same time
        list(pool.map(lambda _: open_it(client, second), range(4)))
    assert attached(client, second) == [(1, "a.dbc", "one.blf")]


def test_opening_locks_in_one_order(client, tmp_path):
    """The recording before the workspace, with and without a new DBC. Otherwise two browsers that
    open the same recording can wait for each other, and PostgreSQL stops one of them."""
    first, second = (record(client, tmp_path, x, CAR_A) for x in ("one.blf", "two.blf"))
    attach(client, first, dbc(client, "a.dbc", CAR_A))
    changed = []

    def note(_connection, _cursor, statement, *_):
        # A check that begins after the upload writes its progress at the same time.
        if threading.current_thread().name.split("_")[0] in jobs._pools():
            return
        if match := re.match(r"UPDATE (measurements|workspaces) ", statement):
            changed.append(match[1])

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", note)
    try:
        for _ in range(2):  # attaches it, and then there is nothing to do
            changed.clear()
            open_it(client, second)
            assert changed[0] == "measurements" and changed[-1] == "workspaces"
            assert changed.count("workspaces") == 1
    finally:
        event.remove(engine, "before_cursor_execute", note)


def test_another_car_keeps_its_own_dbc(client, tmp_path):
    a, b = dbc(client, "a.dbc", CAR_A), dbc(client, "b.dbc", CAR_B)
    attach(client, record(client, tmp_path, "a1.blf", CAR_A), a)
    car_b = record(client, tmp_path, "b1.blf", CAR_B)
    assert attached(client, car_b) == []  # one common identifier is not enough
    attach(client, car_b, b)
    assert attached(client, record(client, tmp_path, "a2.blf", CAR_A)) == [(1, "a.dbc", "a1.blf")]
    assert attached(client, record(client, tmp_path, "b2.blf", CAR_B)) == [(1, "b.dbc", "b1.blf")]


def test_the_newest_choice_wins(client, tmp_path):
    first = record(client, tmp_path, "one.blf", CAR_A)
    old = attach(client, first, dbc(client, "v1.dbc", CAR_A))
    second = record(client, tmp_path, "two.blf", CAR_A)
    for a in client.get(f"{API}/measurements/{second}/databases").json():
        client.delete(f"{API}/measurements/{second}/databases/{a['id']}")
    assert old and attached(client, first) == [(1, "v1.dbc", None)]  # stays where it is
    # The user has removed it, so it does not come back, here or in a new recording.
    open_it(client, second)
    assert attached(client, second) == []
    assert attached(client, record(client, tmp_path, "three.blf", CAR_A)) == []

    attach(client, second, dbc(client, "v2.dbc", CAR_A))
    assert attached(client, record(client, tmp_path, "four.blf", CAR_A)) == [
        (1, "v2.dbc", "two.blf")
    ]


def test_the_choice_outlives_the_recording(client, tmp_path):
    first = record(client, tmp_path, "one.blf", CAR_A)
    attach(client, first, dbc(client, "a.dbc", CAR_A))
    assert client.delete(f"{API}/measurements/{first}").status_code == 202
    assert attached(client, record(client, tmp_path, "two.blf", CAR_A)) == [(1, "a.dbc", "one.blf")]


def test_a_problem_does_not_stop_the_recording(client, tmp_path, monkeypatch):
    first = record(client, tmp_path, "one.blf", CAR_A)
    attach(client, first, dbc(client, "a.dbc", CAR_A))

    def broken(*_, **__):
        raise OSError("disk")

    with monkeypatch.context() as patch:
        patch.setattr(databases, "attach", broken)
        second = record(client, tmp_path, "two.blf", CAR_A)
        open_it(client, second)
        assert attached(client, second) == []
    open_it(client, second)  # and it is tried again
    assert attached(client, second) == [(1, "a.dbc", "one.blf")]


def test_only_some_recordings_are_remembered(client, tmp_path, monkeypatch):
    monkeypatch.setattr(databases, "RECORDINGS_KEPT", 2)
    for i in range(4):
        ids = range(0x100 * i, 0x100 * i + 5)
        mid = record(client, tmp_path, f"{i}.blf", ids)
        attach(client, mid, dbc(client, f"{i}.dbc", ids))
    with session_scope() as s:
        assert set(s.scalars(select(DatabaseChoice.recording))) == {"2.blf", "3.blf"}
        assert not s.get_one(Measurement, mid).auto_dbc
