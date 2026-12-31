"""What a case keeps of the conversation behind it, and what the AI proposes to write"""

import pytest
from conftest import API
from test_assistant import (  # noqa: F401
    FINISH,
    QUESTION,
    action,
    ask,
    brake,
    clean,
    report,
    run,
    signals_by_name,
    url,
)
from test_auth import entra  # noqa: F401
from test_checks_auto import bus  # noqa: F401
from test_kept_analyses import KEPT, answered, removed, write
from test_known_problems import with_dbc
from test_workspaces import create, person, share

from app.core.db import session_scope
from app.domain.models import Knowledge, SystemRole, User, Workspace
from app.services import hybrid, knowledge

KNOWLEDGE = f"{API}/knowledge"
CAUSE = {"title": "Red light", "likelihood": "high", "why": "It was red.", "evidence": ["E2"]}
CASE = {"kind": "case", "title": "Stops at a light", "symptom": "It stops", "cause": "Red light"}
DRAFT = {
    "title": "The car stops because of a red light", "symptom": "S1 is Pressed and S2 falls",
    "cause": "The light was red (E2, E3).", "proof": "S1 BrakeActive is Pressed first [E2]",
    "not_it": "", "fix": "", "lesson": "Look at S1 first", "evidence": ["E2 and E3", "E99"],
    "more": [
        {"kind": "rule", "title": "Brake first", "text": "S2 falls after S1.", "evidence": ["E3"]},
        {"kind": "strange", "title": "Pressed", "text": "The foot is on it", "evidence": []},
        {"kind": "rule", "title": "", "text": "Without a title", "evidence": []},
    ],
}  # fmt: skip


@pytest.fixture
def talk(client, blf, endpoint):
    """A conversation of two questions. The last answer relies only on a step of the first one."""
    m = blf["id"]
    endpoint.says(
        action("find_signals", text="brems speed"),
        action("find_events", conditions=[brake()], signals=["S2"]),
        *(FINISH, report(causes=[CAUSE])),
    )
    first = run(client, m, ask(client, m))
    endpoint.says(action("statistics", signals=["S2"]), FINISH, report(causes=[CAUSE]))
    return first, run(client, m, ask(client, m, question="continue", after=first["id"]))


def save(client, status=201, **body):
    r = client.post(KNOWLEDGE, json=CASE | body)
    assert r.status_code == status, r.text
    return r.json()


def read(client, x):
    r = client.get(f"{KNOWLEDGE}/{x['id']}")
    assert r.status_code == 200, r.text
    return r.json()


def ids(proof):
    return [x["id"] for x in proof["steps"]]


def test_a_case_keeps_the_steps_and_signals_of_its_cause(client, blf, talk):
    _, last = talk
    x = read(client, save(client, analysis_id=last["id"], cause_number=0))
    (step,) = x["evidence"]["steps"]
    assert (step["id"], step["title"]) == ("E2", "Search events")
    assert step["signals"] == ["BrakeActive", "VehicleSpeed"]
    assert "BrakeActive" in step["text"] and "S1" not in step["text"]
    signals = {s["name"]: s for s in x["evidence"]["signals"]}
    assert set(signals) == {"BrakeActive", "VehicleSpeed"}
    assert signals["VehicleSpeed"]["unit"] == "km/h" and signals["VehicleSpeed"]["group"]
    # The number of letters counts for the limit, and the names of the signals for the search.
    assert x["size"] > sum(map(len, (CASE["symptom"], CASE["cause"]))) + len(step["text"]) - 1
    (hit,) = client.get(f"{KNOWLEDGE}/search", params={"text": "BrakeActive"}).json()
    assert hit["entry"]["id"] == x["id"] and "BrakeActive" not in hit["text"]


def test_a_person_chooses_the_steps(client, blf, talk):
    _, last = talk
    offered = client.get(f"{KNOWLEDGE}/answers/{last['id']}/steps").json()
    assert ids(offered) == ["E1", "E2", "E3"], "of the whole conversation"
    assert offered["steps"][0]["signals"] == [], "a search also lists what does not matter"
    x = save(client, analysis_id=last["id"], cause_number=0, evidence=["E2", "E3", "E77"])
    assert ids(read(client, x)["evidence"]) == ["E2", "E3"]

    # Later, only fewer: without a word about them, they stay.
    r = client.put(f"{KNOWLEDGE}/{x['id']}", json=CASE | {"title": "Better"})
    assert r.status_code == 200 and ids(read(client, x)["evidence"]) == ["E2", "E3"]
    client.put(f"{KNOWLEDGE}/{x['id']}", json=CASE | {"evidence": ["E3"]})
    left = read(client, x)["evidence"]
    assert ids(left) == ["E3"] and [s["name"] for s in left["signals"]] == ["VehicleSpeed"]
    assert client.get(f"{KNOWLEDGE}/search", params={"text": "BrakeActive"}).json() == []
    # Another cause than those of the answer has no steps by itself.
    assert read(client, save(client, analysis_id=last["id"]))["evidence"]["steps"] == []
    assert read(client, save(client))["evidence"] is None
    rule = {"kind": "rule", "title": "R", "text": "T", "analysis_id": last["id"]}
    assert read(client, client.post(KNOWLEDGE, json=rule).json())["evidence"] is None


def test_the_assistant_reads_a_whole_case(client, blf, talk, endpoint):
    _, last = talk
    save(client, analysis_id=last["id"], cause_number=0, proof="The brake comes first")
    m = blf["id"]
    endpoint.says(
        action("read_case", text="“Stops at a light”"), FINISH, report(),
        action("read_case", text="Why does the car stop at the light?"), FINISH, report(),
        action("read_case", text="xylophone"), FINISH, report(),
        action("read_case", text="Stops at a light"), FINISH, report(),
    )  # fmt: skip
    a = run(client, m, ask(client, m))
    (step,) = a["steps"]
    assert (step["title"], step["detail"]) == ("Read a solved case", "“Stops at a light”")
    told = step["text"]
    assert "How it was proved: The brake comes first" in told
    assert "- BrakeActive of " in told and ": S1 BrakeActive" in told
    assert "1. Search events (" in told and "E2" not in told, "numbers are of this question"
    there = {x["id"] for (_, n), x in signals_by_name(client, m).items()
             if n in ("BrakeActive", "VehicleSpeed")}  # fmt: skip
    assert set(step["signals"]) <= there and len(step["signals"]) == 2
    assert step["sources"][0]["title"] == "Stops at a light"
    # The words of a search are enough.
    assert run(client, m, ask(client, m))["steps"][0]["text"] == told
    hybrid.fill()  # its vector is a bit similar to anything
    assert "There is no solved case" in run(client, m, ask(client, m))["steps"][0]["text"]
    # What the user hides is hidden here too.
    told = run(client, m, ask(client, m, where="Engine*"))["steps"][0]["text"]
    assert "BrakeActive" not in told and "Some steps are left out" in told


def test_a_case_of_another_team_is_read_by_its_id(client, blf, endpoint):
    """The people see its title in the step, and not its ID."""
    with session_scope() as s:
        other = User(tenant_id="t", object_id="other", username="o@example.com", display_name="O",
                     role=SystemRole.MEMBER)  # fmt: skip
        s.add(other)
        s.flush()
        space = Workspace(owner_id=other.id, name="Other team")
        s.add(space)
        s.flush()
        texts = {k: x for k, x in CASE.items() if k not in ("kind", "title")}
        x = knowledge.save(s, space.id, other.id, "case", "Quiet gateway", texts)
        x.sharing, entry, there = "auto", x.id, space.id
    m = blf["id"]
    endpoint.says(
        action("read_case", text=f"hub-{entry}"), FINISH, report(),
        action("read_case", text=f"hub-{entry}"), FINISH, report(),
    )  # fmt: skip
    (step,) = run(client, m, ask(client, m))["steps"]
    assert step["detail"] == "Quiet gateway" and "Cause: Red light" in step["text"]
    assert step["sources"][0]["id"] == f"hub-{entry}"
    with session_scope() as s:
        s.delete(s.get_one(Knowledge, entry))
        s.delete(s.get_one(Workspace, there))
    (step,) = run(client, m, ask(client, m))["steps"]
    assert step["detail"] == "A case of another team" and "Red light" not in step["text"]


def test_a_case_that_is_not_for_this_question(client, blf, endpoint):
    m = blf["id"]
    save(client, tags=["Model B"])
    endpoint.says(action("read_case", text=CASE["title"]), FINISH, report())
    assert "no solved case" in run(client, m, ask(client, m, tags=["Model A"]))["steps"][0]["text"]
    for x in client.get(KNOWLEDGE).json():
        client.put(f"{KNOWLEDGE}/{x['id']}", json=CASE | {"outdated": True})
    endpoint.says(action("read_case", text=CASE["title"]), FINISH, report())
    assert "no solved case" in run(client, m, ask(client, m))["steps"][0]["text"]


@pytest.mark.usefixtures("entra")
def test_the_steps_stay_when_the_recording_is_deleted(samples, endpoint):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    project = create(ann)
    share(ann, project, bobs)
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    kept = write(ann, project, analysis_id=a["id"], cause_number=0)
    before = ann.get(f"{KNOWLEDGE}/{kept['id']}").json()["evidence"]
    removed(ann, m)
    assert ann.get(f"{KNOWLEDGE}/{kept['id']}").json()["evidence"] == before
    # And another one can still be written from the archive.
    where = {"params": {"workspace": project}}
    steps = f"{KNOWLEDGE}/answers/{a['id']}/steps"
    assert ids(ann.get(steps, **where).json()) == ["E1", "E2"]
    assert bob.get(steps, **where).status_code == 403
    assert ann.get(steps).status_code == 404, "it is in another workspace"
    late = write(ann, project, analysis_id=a["id"], cause_number=0, evidence=["E2"])
    (step,) = ann.get(f"{KNOWLEDGE}/{late['id']}").json()["evidence"]["steps"]
    assert step["signals"] == ["VehicleSpeed"] and ann.get(f"{KEPT}/{a['id']}").json()["case"]


# ---------------------------------------------------------------- what the AI proposes


def test_a_draft_from_the_whole_conversation(client, blf, talk, endpoint):
    first, last = talk
    rule = {"kind": "rule", "title": "Red light", "text": "Everybody stops at a red light."}
    client.post(KNOWLEDGE, json=rule)
    client.put(url(blf["id"], first["id"], "causes", "0"),
               json={"ruled_out": True, "note": "It was green"})  # fmt: skip
    endpoint.says(DRAFT)
    r = client.post(f"{KNOWLEDGE}/answers/{last['id']}/draft",
                    json={"cause_number": 0, "fix": "Wait for green"})  # fmt: skip
    assert r.status_code == 200, r.text
    told = endpoint.question()
    assert QUESTION in told and "Question 2: continue" in told
    assert "E3: Statistics" in told and "E2: Search events" in told
    assert "- Red light: It was green" in told
    assert "this was the real cause: Red light" in told
    assert "fix: Wait for green" in told and "Everybody stops at a red light." in told
    case, more = r.json()["case"], r.json()["more"]
    assert case["symptom"] == "BrakeActive is Pressed and VehicleSpeed falls"
    assert case["cause"] == "The light was red." and case["proof"] == "BrakeActive is Pressed first"
    assert case["evidence"] == ["E2", "E3"]
    assert [(x["kind"], x["title"], x["evidence"]) for x in more] == [
        ("rule", "Brake first", ["E3"]), ("rule", "Pressed", [])
    ]  # fmt: skip
    assert more[0]["text"] == "VehicleSpeed falls after BrakeActive."
    # Nothing is saved.
    assert [x["title"] for x in client.get(KNOWLEDGE).json()] == ["Red light"]


def test_only_rules_and_terms(client, blf, talk, endpoint):
    _, last = talk
    endpoint.says({"more": DRAFT["more"][:1]}, {"more": []})
    where = f"{KNOWLEDGE}/answers/{last['id']}/draft"
    r = client.post(where, json={"case": False}).json()
    assert r["case"] is None and [x["title"] for x in r["more"]] == ["Brake first"]
    assert "real cause" not in endpoint.question()
    assert client.post(where, json={"case": False}).json() == {"case": None, "more": []}
    assert client.post(f"{KNOWLEDGE}/answers/nothing/draft", json={}).status_code == 404


def test_another_cause_is_not_invented(client, blf, talk, endpoint):
    endpoint.says(DRAFT)
    client.post(f"{KNOWLEDGE}/answers/{talk[1]['id']}/draft", json={})
    assert "it was another cause" in endpoint.question()


def test_a_draft_needs_an_ai(client, blf, talk, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    r = client.post(f"{KNOWLEDGE}/answers/{talk[1]['id']}/draft", json={})
    assert r.status_code == 404
