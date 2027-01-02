"""From the request to a new recording that can be opened, see services/changes.py"""

import math

import pytest
from conftest import API, query, signals_by_name, wait_for
from sqlalchemy import select

from app.agent import told
from app.core.db import session_scope
from app.domain.models import Job, Measurement, User
from app.services import workspaces
from app.storage.local import get_storage

ENGINE = {"channel": 1, "can_id": 256, "extended": False, "message": "EngineStatus"}
S = 1_000_000_000


def ask(client, mid, *changes, name="test", fmt="blf", **more):
    body = {"name": name, "format": fmt, "changes": [ENGINE | x for x in changes], **more}
    return client.post(f"{API}/measurements/{mid}/changes", json=body)


def refused(client, mid, *changes, **more):
    r = ask(client, mid, *changes, **more)
    assert r.status_code >= 400, r.text
    return r.json()["detail"]


def ready(client, r):
    assert r.status_code == 201, r.text

    def done():
        m = client.get(f"{API}/measurements/{r.json()['id']}").json()
        assert m["status"] != "FAILED", m["error"]
        return m if m["status"] == "READY" else None

    return wait_for(done)


SET = {"kind": "set", "signal": "EngineSpeed", "value": 1234.5, "start_ns": 5 * S, "end_ns": 6 * S}


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_a_changed_recording_is_a_new_one(client, blf, fmt):
    before = client.get(f"{API}/measurements/{blf['id']}/original").content
    m = ready(client, ask(client, blf["id"], SET, name="fast engine", fmt=fmt))
    assert m["filename"] == f"fast engine.{fmt}" and m["format"] == fmt
    about = {"source_id": blf["id"], "source_name": blf["filename"], "count": 1, "notes": []}
    assert m["changed"] == about and blf["changed"] is None
    for name in ("start_time_ns", "frame_count", "folder_id", "workspace_id"):
        assert m[name] == blf[name], name
    assert abs(m["duration_ns"] - blf["duration_ns"]) < 1000

    # The same DBC files on the same channels, so the same signals
    assert signals_by_name(client, m["id"]).keys() == {
        key for key in signals_by_name(client, blf["id"])
    }

    def files(mid):
        rows = client.get(f"{API}/measurements/{mid}/databases").json()
        return [(x["can_channel"], x["database_id"]) for x in rows]

    assert files(m["id"]) == files(blf["id"]) and [x for x, _ in files(m["id"])] == [1, 2]

    # The original is untouched, and the new one can be downloaded.
    assert client.get(f"{API}/measurements/{blf['id']}/original").content == before
    new = client.get(f"{API}/measurements/{m['id']}/original")
    assert len(new.content) == m["size_bytes"]
    assert new.content.startswith(b"LOGG" if fmt == "blf" else b"date")

    how = client.get(f"{API}/measurements/{m['id']}/changes").json()
    assert how["source_id"] == blf["id"] and how["repair"]
    assert how["counts"][0] > 50
    assert {**ENGINE, **SET}.items() <= how["changes"][0].items()
    # Its list can be sent again as it is.
    assert ask(client, blf["id"], *how["changes"], name="again").status_code == 201
    assert client.get(f"{API}/measurements/{blf['id']}/changes").status_code == 404
    client.delete(f"{API}/measurements/{m['id']}")


def test_the_new_values_are_in_the_signals(client, blf):
    m = ready(client, ask(client, blf["id"], SET))
    signal = signals_by_name(client, m["id"])["EngineStatus", "EngineSpeed"]
    query(client, m["id"], [signal["id"]])  # which decodes it
    body = {"signal_ids": [signal["id"]], "start_ns": 5 * S, "end_ns": 6 * S}
    r = client.post(f"{API}/measurements/{m['id']}/statistics", json=body)
    stats = r.json()["signals"][0]
    assert stats["min"] == stats["max"] == pytest.approx(1234.5)


def test_what_can_be_changed_in_a_message(client, blf):
    url = f"{API}/measurements/{blf['id']}/changes/message"
    x = client.get(url, params=ENGINE).json()
    assert x["name"] == "EngineStatus" and x["frames"] > 100
    assert math.isclose(x["cycle_ns"], 10_000_000, rel_tol=0.1)
    signals = {y["name"]: y for y in x["signals"]}
    speed = signals["EngineSpeed"]
    assert (speed["min"], speed["max"], speed["unit"]) == (0, 16383.75, "rpm")
    assert signals["EngineState"]["values"][0]["value"] == 0
    assert client.get(url, params=ENGINE | {"can_id": 5}).status_code == 404


def test_wrong_changes_are_refused(client, blf, mf4):
    mid = blf["id"]
    assert "Only recordings with frames" in refused(client, mf4["id"], SET)
    assert "Add a change" in refused(client, mid)
    assert "16383.75 rpm" in refused(client, mid, SET | {"value": 1e5})
    assert "no signal Speed" in refused(client, mid, SET | {"signal": "Speed"})
    assert "Change 2: This recording has no message" in refused(
        client, mid, SET, SET | {"can_id": 5, "message": ""}
    )
    assert "before its start" in refused(client, mid, SET | {"end_ns": 1})
    assert "after the end" in refused(client, mid, SET | {"start_ns": 10**12, "end_ns": 10**13})
    assert "Enter a value" in refused(client, mid, SET | {"value": None})
    assert "Enter a value" in refused(client, mid, SET | {"kind": "ramp"})
    assert "Enter a delay" in refused(client, mid, {"kind": "delay"})
    assert "Only messages of CAN" in refused(client, mid, {"kind": "remove", "channel": 1001})
    add = {"kind": "insert", "can_id": 0x123, "data": "01 02"}
    assert "hex bytes" in refused(client, mid, add | {"data": "xyz"})
    assert "cannot have 9 bytes" in refused(client, mid, add | {"data": "00" * 9})
    assert "too high" in refused(client, mid, add | {"can_id": 0x800})
    assert "cycle" in refused(client, mid, add | {"cycle_ns": 10})
    many = [add | {"cycle_ns": 100_000}] * 6
    assert "would add" in refused(client, mid, *many)
    assert "cannot have these characters" in refused(client, mid, SET, name="a/b")


def test_examples_are_changed_in_the_own_workspace(client, blf):
    """A recording that a user can only view gives a new one in their first workspace."""
    with session_scope() as s:
        user = s.scalar(select(User).where(User.username == "test@example.com"))
        other = User(tenant_id="t", object_id="x", username="x@example.com", display_name="X")
        s.add(other)
        s.flush()
        workspaces.add_first(s, other)
        m, first, before = s.get_one(Measurement, blf["id"]), user.id, blf["workspace_id"]
        m.workspace_id, m.shared = other.id, True
    try:
        new = ready(client, ask(client, blf["id"], SET, name="of another"))
        assert new["workspace_id"] == first and new["mine"] and new["folder_id"] is None
        assert ("EngineStatus", "EngineSpeed") in signals_by_name(client, new["id"])
    finally:
        with session_scope() as s:
            m = s.get_one(Measurement, blf["id"])
            m.workspace_id, m.shared = before, False


def test_it_can_be_tried_again(client, blf):
    m = ready(client, ask(client, blf["id"], SET))
    with session_scope() as s:
        x = s.get_one(Measurement, m["id"])
        x.status, x.error = "FAILED", "It was stopped"
    get_storage().original_path(m["id"], "blf").unlink()
    url = f"{API}/measurements/{m['id']}/retry"  # its check can still be running
    wait_for(lambda: client.post(url).status_code == 202)

    def done():
        now = client.get(f"{API}/measurements/{m['id']}").json()
        return now if now["status"] == "READY" else None

    assert wait_for(done)["frame_count"] == m["frame_count"]
    with session_scope() as s:
        kinds = s.scalars(select(Job.kind).where(Job.measurement_id == m["id"])).all()
        assert kinds.count("change") == 2
        # The assistant knows that it is not real.
        text = "\n".join(told.changes_of(s.get_one(Measurement, m["id"]), True))
        assert "EngineStatus.EngineSpeed is always 1234.5, from 5 s to 6 s" in text
        assert "EngineSpeed" not in str(told.changes_of(s.get_one(Measurement, m["id"]), False))
