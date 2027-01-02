"""What people give with one click: a case, rules and terms, and the answer to “Actual cause”"""

from datetime import timedelta

import pytest
from sqlalchemy import update
from test_assistant import FINISH, QUESTION, action, ask, clean, report, run, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_checks_auto import bus  # noqa: F401
from test_evidence import DRAFT, KNOWLEDGE, ids, read, talk  # noqa: F401
from test_kept_analyses import FAST, KEPT, answered, id_of, overview, removed
from test_known_problems import found, with_dbc
from test_workspaces import create, person, share

from app.agent import collecting
from app.core.db import session_scope
from app.domain.models import Analysis, KeptAnalysis, utcnow

LESSONS = [
    {"kind": "rule", "title": "Brake first", "text": "S1 VehicleSpeed is in R1 too (E2).",
     "evidence": ["E2"]},
    {"kind": "term", "title": "BRK", "text": "The brake", "evidence": ["E99"]},
    {"kind": "rule", "title": "brake First", "text": "The same", "evidence": ["E1"]},
    {"kind": "strange", "title": "Pressed", "text": "The foot is on it", "evidence": ["E1"]},
]  # fmt: skip


@pytest.fixture
def bare(monkeypatch):
    """The AI does not complete the case, as when it cannot be reached"""
    monkeypatch.setattr(collecting, "complete", lambda *_: None)


def confirm(b, a, status=201, project=None, **body):
    params = {"workspace": project} if project else {}
    r = b.post(f"{KNOWLEDGE}/answers/{a['id']}/confirm", json=body, params=params)
    assert r.status_code == status, r.text
    return r.json()


def lesson(b, a, number, keep, status=200, project=None):
    where = f"{KNOWLEDGE}/answers/{a['id']}/lessons/{number}"
    r = b.put(where, json={"keep": keep}, params={"workspace": project} if project else {})
    assert r.status_code == status, r.text
    return r.json()


def later(b, a, project, never=False, status=204):
    where = f"{KNOWLEDGE}/answers/{a['id']}/later"
    r = b.post(where, json={"never": never}, params={"workspace": project})
    assert r.status_code == status, r.text


def asked_back(b):
    r = b.get(f"{KNOWLEDGE}/ask-back")
    assert r.status_code == 200, r.text
    return r.json()


def days_ago(days, table=Analysis):
    """All answers so far were given then."""
    at = utcnow() - timedelta(days=days)
    values = {"created_at": at} | ({"updated_at": at} if table is Analysis else {})
    with session_scope() as s:
        s.execute(update(table).values(**values))
        s.commit()


def test_one_click_makes_a_whole_case(client, blf, talk, bare):  # noqa: F811
    _, last = talk
    x = read(client, confirm(client, last, cause_number=0))
    assert (x["title"], x["details"]["cause"]) == ("Red light", "It was red.")
    assert x["details"]["symptom"] == QUESTION and "unread" not in x["details"]
    proof = x["details"]["proof"]
    assert proof.startswith("Search events: ") and "(found " in proof
    assert x["details"]["recording"]["id"] == blf["id"]
    assert ids(x["evidence"]) == ["E2"] and x["unread"]
    assert (x["answer"], x["cause"]) == (last["id"], 0)
    assert client.get(url(blf["id"], last["id"])).json()["outcome"] == "confirmed"
    # Somebody else has clicked meanwhile.
    assert "already" in confirm(client, last, 409, cause_number=0)["detail"]


def test_names_of_files_are_not_in_the_case(client, blf, talk, bare):  # noqa: F811
    _, last = talk
    other = {"name": "R1", "id": "x", "filename": "Customer 7.blf"}
    with session_scope() as s:
        a = s.get(Analysis, last["id"])
        a.steps = [{**y, "recordings": [other]} for y in a.steps]
        why = "It is in Customer 7.blf too"
        advice = [{"kind": "fix", "text": "As in Customer 7.blf", "why": "", "evidence": []}]
        a.result = {**a.result, "causes": [{**a.result["causes"][0], "why": why}], "advice": advice}
        s.commit()
    x = read(client, confirm(client, last, cause_number=0))
    assert x["details"]["cause"] == "It is in another recording too"
    assert x["details"]["fix"].endswith("not confirmed:\nAs in another recording")
    assert "Customer" not in str(x)


def test_the_ai_writes_the_texts_afterwards(client, blf, talk, endpoint):  # noqa: F811
    endpoint.says(DRAFT | {"evidence": ["E3"]})
    x = read(client, confirm(client, talk[1], cause_number=0))
    assert x["title"] == DRAFT["title"] and x["details"]["cause"] == "The light was red."
    assert x["details"]["lesson"] and ids(x["evidence"]) == ["E2", "E3"]
    assert x["unread"]  # still nobody has read it
    client.post(f"{KNOWLEDGE}/marks", json={"ids": [x["id"]], "read": True})
    x = read(client, x)
    assert not x["unread"] and x["details"]["cause"] == "The light was red."


def test_a_case_stays_as_it_is_when_the_ai_fails(client, blf, talk, endpoint):  # noqa: F811
    endpoint.says("no JSON", "again none")
    assert read(client, confirm(client, talk[1], cause_number=0))["title"] == "Red light"


def test_what_somebody_has_changed_is_not_written_over(client, blf, talk, endpoint, monkeypatch):  # noqa: F811
    write = collecting.case_draft.write

    def slow(s, user, a, *rest):
        found = write(s, user, a, *rest)
        body = {"kind": "case", "title": "Mine", "symptom": "It stops", "cause": "I know it"}
        assert client.put(f"{KNOWLEDGE}/{a.case_id}", json=body).status_code == 200
        return found

    monkeypatch.setattr(collecting.case_draft, "write", slow)
    endpoint.says(DRAFT)
    x = read(client, confirm(client, talk[1], cause_number=0))
    assert x["title"] == "Mine" and not x["unread"]


def test_something_else_in_a_few_words(client, blf, talk, endpoint, bare):  # noqa: F811
    _, last = talk
    assert "Enter the actual cause" in confirm(client, last, 400)["detail"]
    assert "does not exist" in confirm(client, last, 404, cause_number=7)["detail"]
    x = read(client, confirm(client, last, said="The tire was worn. A new one is fine."))
    assert x["title"] == "The tire was worn"
    assert x["details"]["cause"] == "The tire was worn. A new one is fine."
    assert x["details"]["not_it"] == "Red light"  # what the assistant has thought
    assert x["pattern"] is None and x["cause"] is None and x["unread"]


def test_the_words_of_a_person_count_more_for_the_ai(client, blf, talk, endpoint):  # noqa: F811
    endpoint.says(DRAFT)
    confirm(client, talk[1], said="The tire was worn")
    told = endpoint.asked[-1]["messages"][1]["content"]
    assert "counts more" in told and "cause: The tire was worn" in told


@pytest.mark.usefixtures("entra", "bare")
def test_the_pattern_of_a_click_finds_the_problem_again(samples, endpoint):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    project = create(ann)
    share(ann, project, bobs)
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint)
    confirm(bob, a, 403, project, cause_number=0)
    before = with_dbc(ann, samples, project)  # it is searched too, without another click
    assert found(ann, before) == {}
    x = confirm(ann, a, project=project, cause_number=0)
    (condition,) = x["pattern"]["conditions"]
    assert (condition["signal"]["name"], condition["value"]) == ("VehicleSpeed", 10)
    assert [hit["entry"]["id"] for hit in found(ann, before).values()] == [x["id"]]
    second = with_dbc(ann, samples, project)
    (hit,) = found(ann, second).values()
    assert hit["entry"]["id"] == x["id"] and hit["entry"]["unread"]
    # The assistant is told that nobody has read it.
    endpoint.says(action("search_knowledge", text=x["title"]), FINISH, report())
    b = run(ann, id_of(second), ask(ann, id_of(second)))
    assert "nobody has read" in b["steps"][0]["text"]
    assert overview(ann, project)["unread_total"] == 1


@pytest.mark.usefixtures("entra", "bare")
def test_searches_that_can_be_the_pattern(samples, endpoint):
    ann, _ = person("Ann")
    project = create(ann)
    m = with_dbc(ann, samples, project)
    slow = {"signal": "S1", "operator": "<", "value": 1}
    offers = [{"kind": "events", "title": "Look", "conditions": [c]} for c in (slow, FAST)]
    a = answered(ann, m, endpoint, offers=offers)
    where = f"{KNOWLEDGE}/answers/{a['id']}/steps"

    def choices():
        got = ann.get(where, params={"workspace": project, "cause": 0}).json()["patterns"]
        return [(x["pattern"]["conditions"][0]["operator"], x["proved"]) for x in got]

    assert choices() == [(">", True), ("<", False)]
    removed(ann, m)
    assert choices() == [(">", True), ("<", False)]
    assert confirm(ann, a, project=project, cause_number=0)["pattern"]


def test_an_answer_proposes_rules_that_one_click_keeps(client, blf, endpoint):
    m = blf["id"]
    endpoint.says(
        action("find_signals", text="vehicle speed"), action("statistics", signals=["S1"]),
        FINISH, report(learned=LESSONS, said="It was S1"),
    )  # fmt: skip
    a = run(client, m, ask(client, m))
    # Without a step that shows it, or with the same title, it is left out.
    assert [(x["kind"], x["title"]) for x in a["result"]["learned"]] == [
        ("rule", "Brake first"), ("rule", "Pressed"),
    ]  # fmt: skip
    assert "S1" not in a["result"]["learned"][0]["text"] + a["result"]["said"]
    assert "E2" not in a["result"]["learned"][0]["text"]
    seen = client.get(f"{KNOWLEDGE}/overview").json()
    assert seen["learned_total"] == 2 and seen["learned"][0]["question"] == a["question"]

    kept = lesson(client, a, 0, True)
    entry = read(client, {"id": kept["entry"]})
    assert (entry["title"], entry["kind"], entry["unread"]) == ("Brake first", "rule", False)
    assert "already" in lesson(client, a, 0, True, 409)["detail"]
    assert lesson(client, a, 1, False) == {"answer": "no", "entry": None}
    assert client.get(f"{KNOWLEDGE}/overview").json()["learned"] == []
    assert lesson(client, a, 1, None)["answer"] is None  # taken back
    assert client.get(f"{KNOWLEDGE}/overview").json()["learned_total"] == 1
    assert [x["answer"] for x in client.get(url(m, a["id"])).json()["result"]["learned"]] == [
        "kept", None,
    ]  # fmt: skip
    lesson(client, a, 9, True, 404)
    # What is in the knowledge is not proposed again.
    endpoint.says(action("find_signals", text="speed"), FINISH, report(learned=[
        LESSONS[0] | {"evidence": ["E1"]}]))  # fmt: skip
    assert run(client, m, ask(client, m))["result"]["learned"] == []


def test_a_rule_does_not_answer_an_open_question(client, blf, endpoint, bare):
    """But saying what it was does."""
    m = blf["id"]
    endpoint.says(action("search_knowledge", text="vibrates"), FINISH, report(learned=[
        LESSONS[0] | {"evidence": ["E1"]}]))  # fmt: skip
    a = run(client, m, ask(client, m))

    def questions():
        return [x["id"] for x in client.get(f"{KNOWLEDGE}/questions").json()]

    assert questions() == [a["id"]]
    lesson(client, a, 0, True)
    assert questions() == [a["id"]]
    confirm(client, a, said="A loose bolt")
    assert questions() == []


@pytest.mark.usefixtures("entra", "bare")
def test_who_has_asked_is_asked_back(samples, endpoint):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    project = create(ann)
    share(ann, project, bobs)
    m = with_dbc(ann, samples, project)
    a = answered(ann, m, endpoint, said="It was the tire")
    assert asked_back(ann) is None  # right after the answer, nobody knows it
    days_ago(1)
    x = asked_back(ann)
    assert (x["id"], x["workspace_id"], x["measurement_id"]) == (a["id"], project, id_of(m))
    assert x["filename"] == "sample.asc" and x["said"] == "It was the tire"
    assert [c["number"] for c in x["causes"]] == [0, 1]
    assert asked_back(bob) is None  # it was not their question
    ann.put(url(id_of(m), a["id"], "causes", "0"), json={"ruled_out": True, "note": ""})
    assert [c["number"] for c in asked_back(ann)["causes"]] == [1]

    later(bob, a, project, status=403)
    later(ann, a, project)
    assert asked_back(ann) is None
    with session_scope() as s:  # a week later
        row = s.get(Analysis, a["id"])
        row.context = {**row.context, "later": (utcnow() - timedelta(minutes=1)).isoformat()}
        s.commit()
    assert asked_back(ann)["id"] == a["id"]

    # Also when the recording was deleted meanwhile
    removed(ann, m)
    days_ago(20, KeptAnalysis)
    x = asked_back(ann)
    assert (x["id"], x["measurement_id"], x["filename"]) == (a["id"], None, "sample.asc")
    days_ago(200, KeptAnalysis)
    assert asked_back(ann) is None  # nobody remembers it
    days_ago(20, KeptAnalysis)
    confirm(ann, a, project=project, cause_number=1)
    assert asked_back(ann) is None
    assert ann.get(f"{KEPT}/{a['id']}").json()["outcome"] == "confirmed"


@pytest.mark.usefixtures("entra")
def test_nothing_to_confirm(samples, endpoint):
    ann, _ = person("Ann")
    project = create(ann)
    m = with_dbc(ann, samples, project)
    first = answered(ann, m, endpoint, question="First one")
    second = answered(ann, m, endpoint, question="Second one")
    days_ago(1)
    x = asked_back(ann)
    assert x["id"] in (first["id"], second["id"])
    later(ann, x, project, never=True)
    other = asked_back(ann)
    assert other and other["id"] != x["id"]
    assert ann.get(url(id_of(m), x["id"])).json()["outcome"] == "settled"
