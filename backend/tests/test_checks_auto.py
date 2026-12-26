"""Automatic checks of every new recording."""

import json
from pathlib import Path

import pytest
from conftest import API, wait_for
from test_auth import entra  # noqa: F401
from test_events import FAULTS, write_faults
from test_workspaces import add, create, dbc, person, share

from app.core.db import session_scope
from app.domain.models import CheckResult, Job, JobState
from app.processing import findings
from app.services import auto_checks, jobs

pytestmark = pytest.mark.usefixtures("entra")

CHECKS = f"{API}/checks"
FIXTURE = Path(__file__).parents[2] / "frontend/src/features/analysis/findings.fixture.json"
SPEED = {"name": "VehicleSpeed", "group": "VehicleMotion", "source": "CAN 1"}


def search(name="Too fast", signal=SPEED, value=10.0, **more):
    condition = {"signal": signal, "operator": ">", "value": value}
    return {"name": name, "conditions": [condition], **more}


def save(b, workspace, body):
    r = b.put(CHECKS, json=body, params={"workspace": workspace})
    assert r.status_code == 200, r.text
    return r.json()


def bus(b, workspace, **rule):
    body = {"on": True, "kinds": ["checksum"], "limit": 2, **rule}
    return b.put(f"{CHECKS}/bus", json=body, params={"workspace": workspace})


def result(b, m):
    def done():
        checks = b.get(m).json()["checks"]
        return checks if checks and checks["state"] != "PENDING" else None

    return wait_for(done)


def items(b, m):
    return {x["name"]: x for x in result(b, m)["items"]}


def test_findings_are_counted_as_in_the_browser():
    data = json.loads(FIXTURE.read_text())
    for limit, counts in data["counts"].items():
        assert findings.count(data["bus"], int(limit)) == counts


def test_the_bus_health_is_checked_by_itself(samples):
    ann, _ = person("Ann")
    project = create(ann)
    assert bus(ann, project, kinds=["dbc", "counter"]).status_code == 200
    m = add(ann, samples, project)
    first = result(ann, m)
    (item,) = first["items"]
    assert first["state"] == "DONE" and not first["stale"]
    assert item["counts"] == {}, "there is no DBC yet"

    # With a DBC there is more to check, so it runs again.
    database = dbc(ann, samples, project)
    ann.post(f"{m}/databases", json={"database_id": database, "can_channel": 1})
    wait_for(lambda: result(ann, m)["items"][0]["counts"])
    # What the list says is what the bus health shows.
    health = wait_for(lambda: (r := ann.get(f"{m}/bus-health").json())["status"] == "ready" and r)
    counts = findings.count(health, 2)
    assert counts["dbc"]
    assert items(ann, m)["Bus health"]["counts"] == {"dbc": counts["dbc"]}


def test_searches_find_signals_by_name(samples):
    ann, _ = person("Ann")
    project = create(ann)
    bus(ann, project, on=False)
    other_group = {**SPEED, "group": "Renamed", "source": ""}
    save(ann, project, search())
    save(ann, project, search("Very fast", value=1e6))
    save(ann, project, search("Drives", signal=other_group))
    save(ann, project, search("Unknown", signal={**SPEED, "name": "Altitude"}))
    save(ann, project, search("For long", min_duration_ns=int(1e15)))
    double = [{"name": "Twice", "formula": "2 * v", "inputs": {"v": SPEED}}]
    twice = {"name": "Twice", "group": "Twice", "source": ""}
    save(ann, project, search("Computed", signal=twice, value=1e6, computed=double))

    m = add(ann, samples, project)
    assert items(ann, m)["Too fast"]["problem"] == "This recording has no signal VehicleSpeed."
    database = dbc(ann, samples, project)
    ann.post(f"{m}/databases", json={"database_id": database, "can_channel": 1})
    wait_for(lambda: "total" in items(ann, m)["Too fast"])

    found = items(ann, m)
    happens = {name: x["total"] > 0 for name, x in found.items() if "problem" not in x}
    assert happens == {
        "Computed": False,
        "Drives": True,
        "For long": False,
        "Too fast": True,
        "Very fast": False,
    }
    assert "Altitude" in found["Unknown"]["problem"]
    groups = {g["name"]: g for g in ann.get(f"{m}/channels").json()}
    assert "Twice" in groups, "it was created for the check"
    # The same search by hand gives the same.
    ids = {x["name"]: x["id"] for g in groups.values() for x in g["signals"]}
    condition = {"signal_id": ids["VehicleSpeed"], "operator": ">", "value": 10}
    r = ann.post(f"{m}/events", json={"conditions": [condition]}).json()
    assert r["total"] == found["Too fast"]["total"] > 0
    assert r["events"][0]["start_ns"] == found["Too fast"]["first_ns"]


def test_a_search_with_a_pattern_names_the_signals(samples, tmp_path):
    ann, _ = person("Ann")
    project = create(ann)
    bus(ann, project, on=False)
    failed = {"pattern": "*_Status", "operator": "=", "text": "Failed"}
    save(ann, project, {"name": "Faults", "conditions": [failed]})
    save(ann, project, {"name": "Lost", "conditions": [{**failed, "pattern": "*_Lost"}]})
    write_faults(tmp_path / "sample.asc")
    m = add(ann, tmp_path, project)
    assert "no signal that matches" in items(ann, m)["Faults"]["problem"], "there is no DBC yet"
    (tmp_path / "sample.dbc").write_text(FAULTS)
    database = dbc(ann, tmp_path, project)
    ann.post(f"{m}/databases", json={"database_id": database, "can_channel": 1})
    wait_for(lambda: "total" in items(ann, m)["Faults"])
    found = items(ann, m)
    assert found["Faults"]["total"] == 2 and found["Faults"]["first_ns"] == 2_000_000_000
    assert found["Faults"]["signals"] == ["ABS_Status", "EPS_Status"]
    assert (found["Faults"]["checked"], found["Faults"]["unchecked"]) == (4, 1)
    assert "problem" in found["Lost"]


def test_mf4_files_are_checked_when_there_are_searches(samples):
    ann, _ = person("Ann")
    project = create(ann)
    data = (samples / "sample.mf4").read_bytes()

    def send():
        body = {"filename": "a.mf4", "size_bytes": len(data), "workspace_id": project}
        state = ann.post(f"{API}/measurements/uploads", json=body).json()
        url, size = f"{API}/measurements/uploads/{state['id']}", state["chunk_bytes"]
        for i in range(state["total_chunks"]):
            ann.put(f"{url}/chunks/{i}", content=data[i * size : (i + 1) * size])
        ann.post(f"{url}/complete")
        m = f"{API}/measurements/{state['id']}"
        wait_for(lambda: ann.get(m).json()["status"] == "READY")
        return m

    m = send()
    assert ann.get(m).json()["checks"] is None
    group = next(g for g in ann.get(f"{m}/channels").json() if g["sample_count"])
    name = next(x["name"] for x in group["signals"] if x["kind"] == "numeric")
    ref = {"name": name, "group": group["name"], "source": group["source"]}
    save(ann, project, search("Any", signal=ref, value=-1e30))
    assert items(ann, send())["Any"]["total"] > 0


def test_a_change_makes_results_outdated(samples):
    ann, _ = person("Ann")
    project = create(ann)
    m = add(ann, samples, project)
    result(ann, m)
    where = {"workspace": project}
    now = ann.get(CHECKS, params=where).json()
    assert (now["recordings"], now["outdated"]) == (1, 0)
    assert now["bus"] == auto_checks.USUAL and now["searches"] == []

    assert bus(ann, project).json()["outdated"] == 1
    assert result(ann, m)["stale"]
    assert ann.post(f"{CHECKS}/run", params=where).status_code == 202
    again = result(ann, m)
    assert again["items"][0]["counts"] == {} and not again["stale"], "only checksums count now"

    names = {"counters": ["Beat"], "checksums": [], "algorithms": [], "uses": []}
    ann.put(f"{API}/check-names", json=names, params=where)
    assert result(ann, m)["stale"]
    bus(ann, project, on=False)
    ann.post(f"{CHECKS}/run", params=where)
    assert ann.get(m).json()["checks"] is None, "nothing is checked any more"


def test_searches_are_replaced_and_deleted(samples):
    ann, _ = person("Ann")
    project = create(ann)
    save(ann, project, search())
    (one,) = save(ann, project, search(" Too  fast ", value=50.0))["searches"]
    assert one["conditions"][0]["value"] == 50 and one["name"] == "Too fast"
    assert ann.delete(f"{CHECKS}/{one['id']}").status_code == 204
    assert ann.delete(f"{CHECKS}/{one['id']}").status_code == 404
    where = {"workspace": project}
    assert ann.put(CHECKS, json=search("  "), params=where).status_code == 400
    assert bus(ann, project, limit=4).status_code == bus(ann, project, kinds=[]).status_code == 400
    assert bus(ann, project, kinds=["x"]).status_code == 422


def test_only_editors_change_checks(samples):
    (ann, _), (vic, vic_name), (eve, _) = person("Ann"), person("Vic"), person("Eve")
    project = create(ann)
    m = add(ann, samples, project)
    share(ann, project, vic_name)
    check = save(ann, project, search())["searches"][0]["id"]
    where = {"params": {"workspace": project}}
    assert vic.get(CHECKS, **where).status_code == 200
    assert eve.get(CHECKS, **where).status_code == 404
    assert result(vic, m) == result(ann, m)
    for b, status in ((vic, 403), (eve, 404)):
        assert b.put(CHECKS, json=search(), **where).status_code == status
        assert bus(b, project).status_code == status
        assert b.post(f"{CHECKS}/run", **where).status_code == status
        assert b.delete(f"{CHECKS}/{check}").status_code == status
    ann.patch(m, json={"shared": True})
    assert eve.get(m).json()["checks"] is None, "she cannot open the workspace"


def test_a_check_that_breaks_says_so(samples, monkeypatch):
    ann, _ = person("Ann")

    def broken(*_):
        raise RuntimeError("Out of paper")

    monkeypatch.setattr(auto_checks, "run", broken)
    m = add(ann, samples)
    found = result(ann, m)
    assert found["items"][0]["problem"] == "Out of paper"
    assert ann.get(m).json()["status"] == "READY"


def test_a_waiting_check_is_not_queued_twice(samples, monkeypatch):
    ann, _ = person("Ann")
    m = add(ann, samples)
    result(ann, m)
    monkeypatch.setattr(jobs, "dispatch", lambda job: None)
    mid = m.rsplit("/", 1)[-1]
    body = {"ids": [mid], "action": "check"}
    for _ in range(3):
        assert ann.post(f"{API}/measurements/bulk", json=body).json()["done"] == [mid]
    with session_scope() as s:
        waiting = s.query(Job).filter_by(measurement_id=mid, kind="check", state="QUEUED").all()
        assert len(waiting) == 1 and s.get(CheckResult, mid).state == "PENDING"
    monkeypatch.undo()
    jobs.dispatch(waiting[0])
    assert result(ann, m)["state"] == "DONE"


def test_a_job_that_returned_to_the_queue_is_sent_again(samples):
    """A late note that it was sent must not hide that it has to be sent again."""
    ann, _ = person("Ann")
    mid = add(ann, samples).rsplit("/", 1)[-1]
    with session_scope() as s:
        job = jobs.add_job(s, mid, "check")
    with session_scope() as s:  # it runs and returns before dispatch() is done
        jobs.claim(s, job.id)
        s.get(Job, job.id).state = "RUNNING"
    jobs.dispatch(job)
    with session_scope() as s:
        assert s.get(Job, job.id).dispatched_at is None
        s.delete(s.get(Job, job.id))


def test_every_waiting_check_goes_on(samples):
    """A second check is asked for while the first one runs, and the first one has to wait for a
    signal. Both are in the queue then. One that is left there would block all later checks."""
    ann, _ = person("Ann")
    m = add(ann, samples, create(ann))
    result(ann, m)
    recording = m.rsplit("/", 1)[-1]
    with session_scope() as s:
        waiting = [jobs.add_job(s, recording, "check").id for _ in range(2)]
    auto_checks.wake(recording)

    def done():
        with session_scope() as s:
            return all(s.get_one(Job, x).state == JobState.DONE for x in waiting)

    wait_for(done, timeout=10)
