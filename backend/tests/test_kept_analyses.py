"""What stays of the answers of the assistant when their recording is deleted, and the overview"""

from datetime import timedelta

import pytest
from conftest import API, wait_for
from sqlalchemy import select
from test_assistant import CAUSES, FINISH, action, ask, clean, report, run, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_checks_auto import bus
from test_known_problems import case, found, with_dbc
from test_workspaces import WS, create, person, share

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Analysis, CaseSighting, KeptAnalysis, Measurement, utcnow
from app.services import maintenance

KEPT = f"{API}/kept-analyses"
FAST = {"signal": "S1", "operator": ">", "value": 10}
pytestmark = pytest.mark.usefixtures("entra")


def id_of(m):
    return m.rsplit("/", 1)[-1]


def answered(b, m, endpoint, causes=CAUSES, question="Why does it stop?", **more):
    """A question with a search for events as its evidence"""
    endpoint.says(
        action("find_signals", text="vehicle speed"),
        action("find_events", conditions=[FAST]),
        FINISH,
        report(causes=[{**x, "evidence": ["E2"]} for x in causes], **more),
    )
    a = run(b, id_of(m), ask(b, id_of(m), question=question, tags=["Model A"]))
    assert a["state"] == "done", a["error"]
    return a


def removed(b, m):
    """For good, with everything that belongs to it"""
    body = {"ids": [id_of(m)], "action": "delete"}
    assert b.post(f"{API}/measurements/bulk", json=body).json()["done"]
    assert b.post(f"{API}/measurements/bulk", json=body | {"action": "remove"}).json()["done"]
    trash = f"{API}/trash"
    wait_for(lambda: id_of(m) not in [x["id"] for x in b.get(trash).json()["recordings"]])

    def gone():
        with session_scope() as s:
            return not s.scalars(select(Analysis).where(Analysis.measurement_id == id_of(m))).all()

    wait_for(gone)


def archive(b, project, **params):
    r = b.get(KEPT, params={"workspace": project, **params})
    assert r.status_code == 200, r.text
    return r.json()


def overview(b, project):
    r = b.get(f"{API}/knowledge/overview", params={"workspace": project})
    assert r.status_code == 200, r.text
    return r.json()


def write(b, project, status=201, **body):
    body = {"kind": "case", "title": "Tire", "symptom": "It stops", "cause": "Worn"} | body
    r = b.post(f"{API}/knowledge", json=body, params={"workspace": project})
    assert r.status_code == status, r.text
    return r.json()


def test_an_answer_stays_when_its_recording_is_deleted(samples, endpoint):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    eve, _ = person("Eve")
    project = create(ann)
    share(ann, project, bobs)
    m = with_dbc(ann, samples, project)
    offer = {"kind": "events", "title": "Look", "conditions": [FAST], "match": "all"}
    a = answered(ann, m, endpoint, offers=[offer])
    assert (a["outcome"], a["case"]) == ("open", None)
    other = answered(ann, m, endpoint, question="Forget this")
    ann.delete(url(id_of(m), other["id"]))
    ann.put(url(id_of(m), a["id"], "causes", "1"), json={"ruled_out": True, "note": "It was dry"})
    ann.post(url(id_of(m)), json={"question": "Never finished"})
    assert archive(ann, project)["rows"] == []

    # In the trash it is not in the archive yet, because it can come back.
    ann.delete(m)
    assert archive(ann, project)["total"] == 0
    ann.post(f"{API}/measurements/bulk", json={"ids": [id_of(m)], "action": "restore"})
    removed(ann, m)
    (row,) = archive(bob, project)["rows"]
    assert (row["id"], row["filename"], row["by"]) == (a["id"], "sample.asc", "Ann")
    assert row["tags"] == ["Model A"] and row["outcome"] == "open" and row["summary"]
    assert archive(bob, project)["counts"] == {"open": 1} and archive(bob, project)["days"] == 0

    x = bob.get(f"{KEPT}/{a['id']}").json()
    assert [s["text"] for s in x["steps"]] == [s["text"] for s in a["steps"]]
    assert [s["action"] for s in x["steps"]] == [s["action"] for s in a["steps"]]
    assert x["result"] == a["result"] and x["ruled_out"]["1"]["note"] == "It was dry"
    names = {s["id"]: s for s in x["signals"]}
    searched = x["steps"][1]["search"]["conditions"][0]["signal"]
    assert names[searched]["name"] == "VehicleSpeed" and names[searched]["short"] == "S1"
    assert names[searched]["group"] and names[searched]["source"] == "CAN 1"
    assert x["recording"]["format"] == "asc" and x["recording"]["duration_ns"] > 0
    assert x["again"] is None and "notes" not in str(x["steps"])

    # Everybody in the workspace reads it, and only who asked or can edit deletes it.
    assert eve.get(f"{KEPT}/{a['id']}").status_code == 404
    assert eve.get(KEPT, params={"workspace": project}).status_code == 404
    assert bob.patch(f"{KEPT}/{a['id']}", json={"outdated": True}).status_code == 403
    assert bob.delete(f"{KEPT}/{a['id']}").status_code == 403
    # The same file again
    second = with_dbc(ann, samples, project)
    assert ann.get(f"{KEPT}/{a['id']}").json()["again"]["id"] == id_of(second)
    assert ann.delete(f"{KEPT}/{a['id']}").status_code == 204
    assert archive(ann, project)["total"] == 0


def test_searching_the_archive(samples, endpoint):
    ann, _ = person("Ann")
    project = create(ann)
    m = with_dbc(ann, samples, project)
    first = answered(ann, m, endpoint)
    second = answered(ann, m, endpoint, question="Is 100% of the BUS fine?", causes=[])
    assert second["outcome"] == "settled", "there is nothing to confirm"
    removed(ann, m)

    def ids(**params):
        return [x["id"] for x in archive(ann, project, **params)["rows"]]

    assert ids() == [second["id"], first["id"]]
    assert ids(text="worn TIRE") == ids(text="tire ann model") == [first["id"]]
    assert ids(text="100% bus") == [second["id"]] and ids(text="10_%") == ids(text="nothing") == []
    assert ids(text="vehiclespeed") == ids()
    assert ids(outcome="open") == [first["id"]] and ids(outcome="wrong") == []
    write(ann, project, analysis_id=first["id"], cause_number=0)
    assert ids() == [first["id"], second["id"]], "what was confirmed comes first"
    r = ann.patch(f"{KEPT}/{first['id']}", json={"outdated": True})
    assert r.json()["outdated"] and ids() == [second["id"], first["id"]]


def test_a_case_from_the_archive(samples, endpoint):
    ann, _ = person("Ann")
    project, elsewhere = create(ann), create(ann, "Other")
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    removed(ann, m)
    # Not from another workspace
    x = write(ann, elsewhere, analysis_id=a["id"], cause_number=0)
    assert "recording" not in x["details"]
    assert archive(ann, project)["rows"][0]["outcome"] == "open"

    more = {"proof": "The new one works", "not_it": "Wet road: it was dry", "lesson": "Look first"}
    x = write(ann, project, analysis_id=a["id"], cause_number=0, **more)
    assert x["details"]["recording"] == {"id": id_of(m), "filename": "sample.asc"}
    read = ann.get(f"{API}/knowledge/{x['id']}").json()
    assert read["kept_analysis"] == a["id"] and not read["recording_there"]
    assert "What it was not: Wet road" in read["parts"][0]["text"]
    kept = ann.get(f"{KEPT}/{a['id']}").json()
    assert (kept["outcome"], kept["cause"]) == ("confirmed", 0)
    assert kept["case"] == {"id": x["id"], "title": "Tire"}
    assert ann.patch(f"{KEPT}/{a['id']}", json={"settled": True}).status_code == 409
    # Without its case, nobody has confirmed it.
    ann.delete(f"{API}/knowledge/{x['id']}")
    kept = ann.get(f"{KEPT}/{a['id']}").json()
    assert (kept["outcome"], kept["case"], kept["cause"]) == ("open", None, None)


def test_what_people_say_about_an_answer(samples, endpoint):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    project = create(ann)
    share(ann, project, bobs)
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    one = url(id_of(m), a["id"])

    def waiting(b):
        (x,) = (x for x in b.get(f"{API}/measurements").json() if x["id"] == id_of(m))
        return x["unconfirmed"]

    assert waiting(ann) == 1 and waiting(bob) == 0, "only for people who can say it"
    (x,) = overview(ann, project)["waiting"]
    assert (x["id"], x["measurement_id"], x["filename"]) == (a["id"], id_of(m), "sample.asc")
    assert x["expires_at"]

    assert bob.put(f"{one}/settled", json={"settled": True}).status_code == 403
    assert ann.put(f"{one}/settled", json={"settled": True}).json()["outcome"] == "settled"
    assert waiting(ann) == 0
    ann.put(f"{one}/settled", json={"settled": False})
    for n in ("0", "1"):
        now = ann.put(f"{one}/causes/{n}", json={"ruled_out": True}).json()
    assert now["outcome"] == "wrong" and waiting(ann) == 0
    # Somebody finds out what it was: none of these causes.
    x = write(ann, project, analysis_id=a["id"], measurement_id=id_of(m))
    now = ann.get(one).json()
    assert (now["outcome"], now["case"]["id"], now["cause"]) == ("confirmed", x["id"], None)
    seen = overview(ann, project)
    assert (seen["solved"], seen["named"]) == (1, 0)
    ann.delete(f"{API}/knowledge/{x['id']}")
    assert ann.get(one).json()["outcome"] == "wrong"
    ann.put(f"{one}/causes/0", json={"ruled_out": False})
    write(ann, project, analysis_id=a["id"], measurement_id=id_of(m), cause_number=0)
    seen = overview(ann, project)
    assert (seen["solved"], seen["named"], seen["waiting_total"]) == (1, 1, 0)
    # A rule answers an open question, but does not say which cause it was.
    b = answered(ann, m, endpoint)
    write(ann, project, kind="rule", text="Above 9 V", analysis_id=b["id"])
    assert ann.get(url(id_of(m), b["id"])).json()["outcome"] == "open"


def test_the_overview_counts_recordings_that_are_gone(samples):
    ann, _ = person("Ann")
    project = create(ann)
    bus(ann, project, on=False)
    x = case(ann, project, lesson="Measure the battery first")
    case(ann, project, title="Never", value=1e6)
    case(ann, project, title="Old", outdated=True, lesson="Wrong today")
    term = {"kind": "term", "title": "BMS", "text": "Battery management", "start_here": True}
    write(ann, project, **term)
    write(ann, project, kind="rule", title="A rule", text="Above 9 V", start_here=True)
    m = with_dbc(ann, samples, project)
    wait_for(lambda: found(ann, m))
    removed(ann, m)
    seen = overview(ann, project)
    assert seen["counts"] == {"case": 3, "term": 1, "rule": 1}
    assert [y["title"] for y in seen["start"]] == ["A rule", "BMS"]
    assert [y["title"] for y in seen["lessons"]] == ["Battery"]
    (y,) = seen["frequent"]
    assert (y["entry"]["title"], y["recordings"]) == ("Battery", 1)
    read = ann.get(f"{API}/knowledge/{x['id']}").json()
    assert read["seen_in"] == 1 and read["sightings"][0]["measurement_id"] is None
    assert read["sightings"][0]["filename"] == "sample.asc"

    # The same file again is not another recording, but now there is something to open.
    again = with_dbc(ann, samples, project)
    wait_for(lambda: found(ann, again))
    read = ann.get(f"{API}/knowledge/{x['id']}").json()
    assert [y["measurement_id"] for y in read["sightings"]] == [id_of(again)]
    # With another pattern, nothing is known.
    body = {k: x[k] for k in ("kind", "title", "pattern")} | x["details"]
    body["pattern"]["min_duration_ns"] = 1000
    ann.put(f"{API}/knowledge/{x['id']}", json=body)
    assert overview(ann, project)["frequent"] == []


def test_a_pattern_that_is_not_there_any_more(samples):
    ann, _ = person("Ann")
    project = create(ann)
    bus(ann, project, on=False)
    x = case(ann, project, title="Never", value=1e6)
    m = with_dbc(ann, samples, project)
    with session_scope() as s:
        key = {"knowledge_id": x["id"], "measurement_id": id_of(m), "filename": "a", "total": 1}
        file = s.get_one(Measurement, id_of(m)).fingerprint
        s.add(CaseSighting(file=file, **key))
    ann.post(f"{API}/measurements/bulk", json={"ids": [id_of(m)], "action": "check"})
    wait_for(lambda: overview(ann, project)["frequent"] == [])


def test_only_a_server_with_a_limit_forgets(samples, endpoint, monkeypatch):
    ann, _ = person("Ann")
    project = create(ann)
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    removed(ann, m)
    with session_scope() as s:
        s.get_one(KeptAnalysis, a["id"]).kept_at = utcnow() - timedelta(days=2000)
    maintenance.run()
    assert archive(ann, project)["total"] == 1
    monkeypatch.setattr(get_settings(), "archive_days", 3000)
    maintenance.run()
    assert archive(ann, project)["total"] == 1 and archive(ann, project)["days"] == 3000
    monkeypatch.setattr(get_settings(), "archive_days", 365)
    maintenance.run()
    assert archive(ann, project)["total"] == 0


def test_the_archive_goes_with_its_workspace(samples, endpoint):
    ann, _ = person("Ann")
    project = create(ann)
    m, second = with_dbc(ann, samples, project), with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    b = answered(ann, second, endpoint)
    removed(ann, m)
    assert ann.delete(f"{WS}/{project}").status_code in (200, 202, 204)
    assert ann.delete(f"{API}/trash/workspaces/{project}").status_code == 202

    def rows():
        with session_scope() as s:
            ids = [a["id"], b["id"]]
            return [
                *s.scalars(select(KeptAnalysis.id).where(KeptAnalysis.id.in_(ids))),
                *s.scalars(select(Analysis.id).where(Analysis.id.in_(ids))),
            ]

    wait_for(lambda: not rows())


def test_the_assistant_never_reads_the_archive(samples, endpoint):
    ann, _ = person("Ann")
    project = create(ann)
    m = with_dbc(ann, samples, project)
    strange = [{"title": "Zorblax in the gearbox", "likelihood": "high"}]
    answered(ann, m, endpoint, causes=strange)
    removed(ann, m)
    second = with_dbc(ann, samples, project)
    endpoint.asked.clear()
    endpoint.says(action("search_knowledge", text="Zorblax gearbox"), FINISH, report())
    run(ann, id_of(second), ask(ann, id_of(second), question="What is it?"))
    assert "Zorblax in" not in str(endpoint.asked)
