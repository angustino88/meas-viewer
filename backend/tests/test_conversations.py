"""Several questions one after the other, as in a chat. The AI answers what the test tells it to."""

import pytest
from conftest import API
from test_assistant import FINISH, QUESTION, action, ask, brake, clean, report, run, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_workspaces import add, create, person, share

from app.core.config import get_settings

FOUND = (action("find_signals", text="brems speed"),
         action("find_events", conditions=[brake()], signals=["S2"]))  # fmt: skip
CAUSE = {"title": "Red light", "likelihood": "high", "why": "It was red.", "evidence": ["E2"]}
WHOLE = {"conversation": True}


@pytest.fixture
def first(client, blf, endpoint):
    """An answered question with two steps. Other tests have left theirs at this recording."""
    for x in rows(client, blf["id"]):
        client.delete(url(blf["id"], x["id"]))
    endpoint.says(*FOUND, FINISH, report(causes=[CAUSE]))
    return run(client, blf["id"], ask(client, blf["id"]))


def rows(client, mid):
    return client.get(url(mid)).json()


def test_a_question_goes_on_with_the_conversation(client, blf, first, endpoint):
    m, asked = blf["id"], len(endpoint.asked)
    endpoint.says(
        action("statistics", signals=["S2"]),
        FINISH,
        report(
            summary="Because of the light.",
            causes=[{"title": "The light", "likelihood": "high", "evidence": ["E2", "E3", "E7"]}],
        ),
    )
    a = ask(client, m, question="Are you sure?", after=first["id"])
    assert (a["thread"], a["begins"]) == (first["id"], QUESTION)
    assert (first["thread"], first["begins"]) == (first["id"], "")
    a = run(client, m, a)
    told = endpoint.question(asked)
    assert told.startswith("Question of the user:\nAre you sure?")
    assert f"Question 1: {QUESTION}\nAnswer 1: The driver brakes." in told
    assert "Cause 1, high: Red light. It was red. (E2)" in told
    assert "E1: Find signals (brems speed)" in told
    assert "S1|BrakeActive" in told, "the short names stay"
    assert "Steps so far:\n\nNone." in told
    # Its own steps are counted on, and what it relies on is kept with it.
    assert [(x["id"], x["earlier"]) for x in a["steps"]] == [("E2", True), ("E3", False)]
    assert a["steps"][1]["detail"] == "VehicleSpeed", "S2 is still the same signal"
    assert a["result"]["causes"][0]["evidence"] == ["E2", "E3"]
    assert a["result"]["causes"][0]["likelihood"] == "high"

    # The next one knows both. It can also answer without a step.
    asked = len(endpoint.asked)
    endpoint.says(FINISH, report(summary="Yes."))
    b = run(client, m, ask(client, m, question="Really?", after=a["id"]))
    told = endpoint.question(asked)
    assert "Question 2: Are you sure?\nAnswer 2: Because of the light." in told
    assert told.count("\nE2: ") == 1 and "\nE3: " in told
    assert b["thread"] == first["id"] and b["steps"] == [] and b["outcome"] == "settled"

    # Without the first question, the others are still one conversation.
    assert client.delete(url(m, first["id"])).status_code == 204
    assert {x["thread"] for x in rows(client, m)} == {first["id"]}
    a = client.get(url(m, a["id"])).json()
    assert a["steps"][0]["text"] and a["begins"] == QUESTION
    endpoint.says(action("statistics", signals=["S1"]), FINISH, report())
    c = run(client, m, ask(client, m, question="And now?", after=b["id"]))
    assert c["steps"][0]["id"] == "E4", "no number twice"
    assert client.delete(url(m, c["id"]), params=WHOLE).status_code == 204
    assert rows(client, m) == []


def test_it_keeps_the_settings(client, blf, endpoint):
    m = blf["id"]
    endpoint.says(FINISH, report())
    a = run(client, m, ask(client, m, where="VehicleMotion", tags=["Model A"]))
    b = ask(client, m, after=a["id"], where="", tags=[], start_ns=0, end_ns=10**9)
    assert (b["where"], b["tags"]) == ("VehicleMotion", ["Model A"]), "it could tell too much"
    endpoint.says(FINISH, report())
    run(client, m, b)
    assert "The user looks at the time from 0" in endpoint.question(-1)


def test_one_question_at_a_time(client, blf, first, endpoint):
    m = blf["id"]
    a = ask(client, m, after=first["id"])
    assert "still works" in ask(client, m, 409, after=first["id"])["detail"]
    client.post(url(m, a["id"], "stop"))
    b = ask(client, m, after=first["id"])
    client.post(url(m, b["id"], "stop"))
    r = client.post(url(m, a["id"], "continue"))
    assert r.status_code == 409 and "has continued" in r.json()["detail"]
    assert client.post(url(m, b["id"], "continue")).json()["state"] == "running"
    asked = len(endpoint.asked)
    endpoint.says(FINISH, report())
    run(client, m, b)
    assert "Answer 2: None, because it was stopped" in endpoint.question(asked)
    ask(client, m, 404, after="0" * 32)


def test_a_long_conversation_has_room(client, blf, first, endpoint, monkeypatch):
    m, last = blf["id"], first
    for n in range(4):
        endpoint.says(FINISH, report(summary=f"Answer {n} " + "x" * 1500))
        last = run(client, m, ask(client, m, question=f"Question {n}", after=last["id"]))
    monkeypatch.setattr(get_settings(), "ai_list_chars", 10_000)
    asked = len(endpoint.asked)
    endpoint.says(FINISH, report())
    run(client, m, ask(client, m, after=last["id"]))
    told = endpoint.question(asked).split("The conversation so far:")[1]
    assert len(told) < 6000 and "x" * 1500 in told and "Older questions are left out." in told


def test_what_people_say_counts_for_the_conversation(client, blf, first, endpoint):
    m, where = blf["id"], {"workspace": blf["workspace_id"]}
    endpoint.says(FINISH, report(causes=[CAUSE]))
    a = run(client, m, ask(client, m, question="And the second time?", after=first["id"]))
    waiting = client.get(f"{API}/knowledge/overview", params=where).json()["waiting"]
    assert {x["question"] for x in waiting if x["measurement_id"] == m} == {
        QUESTION, f"{QUESTION} › And the second time?"}  # fmt: skip
    case = {
        "kind": "case",
        "title": "Light",
        "symptom": "It brakes",
        "cause": "Red",
        "analysis_id": a["id"],
    }
    r = client.post(f"{API}/knowledge", json=case | {"cause_number": 0}, params=where)
    assert r.status_code == 201, r.text
    assert {x["id"]: x["outcome"] for x in rows(client, m)} == {
        first["id"]: "settled", a["id"]: "confirmed"}  # fmt: skip


@pytest.mark.usefixtures("entra")
def test_who_can_go_on_and_delete(samples, endpoint):
    (ann, _), (bob, bobs), (eve, eves) = person("Ann"), person("Bob"), person("Eve")
    space = create(ann, "Cars")
    m = add(ann, samples, space).rsplit("/", 1)[-1]
    share(ann, space, bobs)
    share(ann, space, eves, can_edit=True)
    endpoint.says(FINISH, report())
    a = run(ann, m, ask(ann, m))
    endpoint.says(FINISH, report())
    b = run(bob, m, ask(bob, m, after=a["id"]))
    assert b["thread"] == a["id"] and b["by"] != a["by"]
    assert bob.delete(url(m, a["id"])).status_code == 403
    assert bob.delete(url(m, a["id"]), params=WHOLE).status_code == 204
    assert [x["id"] for x in rows(eve, m)] == [a["id"]], "only the own one"
    assert bob.delete(url(m, a["id"]), params=WHOLE).status_code == 403
    assert eve.delete(url(m, a["id"]), params=WHOLE).status_code == 204
