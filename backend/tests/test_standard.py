"""Standard questions, and tests of the assistant with them"""

import json

import pytest
from conftest import API, wait_for
from test_admin import ADMIN, root  # noqa: F401
from test_assistant import CAUSES, FINISH, action, ask, clean, report, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_workspaces import add, create, me, person, share

BASE = f"{API}/ai/standard"
SEARCH = action("search_knowledge", text="tire")


def question(client, mid, expected="The tire was worn", status=201, where=None, **more):
    body = {"measurement_id": mid, "question": "Why does it lock?", "expected": expected, **more}
    r = client.post(f"{BASE}/questions", json=body, params=where)
    assert r.status_code == status, r.text
    return r.json()


def start(client, status=201, where=None, **body):
    r = client.post(f"{BASE}/tests", json=body, params=where)
    assert r.status_code == status, r.text
    return r.json()


def run(client, test, where=None):
    """Until all have a verdict or there is a problem, as the browser does it"""

    def done():
        r = client.post(f"{BASE}/tests/{test['id']}/next", params=where)
        assert r.status_code == 200, r.text
        now = r.json()
        return now if now["problem"] or all(a["verdict"] for a in now["answers"]) else None

    return wait_for(done)


def judged(cause=0, summary=False, why="It is the same."):
    return {"why": why, "cause": cause, "summary": summary}


@pytest.fixture(autouse=True)
def tidy(client):
    yield
    now = client.get(BASE).json()
    for kind in ("questions", "tests"):
        for x in now[kind]:
            assert client.delete(f"{BASE}/{kind}/{x['id']}").status_code == 204
    assert client.get(BASE).json() == {"questions": [], "tests": []}


def test_a_test_from_the_questions_to_the_verdicts(client, blf, endpoint):
    mid = blf["id"]
    before = client.get(url(mid)).json()  # other tests use this recording too
    assert "Add a standard question" in start(client, 400)["detail"]
    first = question(client, mid, tags=["Release 4", "release 4"])
    assert first["tags"] == ["Release 4"] and first["filename"] and first["by"] == "Test"
    question(client, mid, "Wet road")
    question(client, mid, "A sensor")
    question(client, mid, "The driver brakes")
    test = start(client, note=" New documents ", where="CAN 1")
    assert (test["note"], test["questions"], test["entries"]) == ("New documents", 4, 0)
    assert test["model"] and [a["verdict"] for a in test["answers"]] == [None] * 4
    said = report(causes=CAUSES)
    endpoint.says(
        FINISH, said, judged(1),
        FINISH, said, judged(2),
        FINISH, said, judged(9),  # there is no such cause
        FINISH, report(), judged(1, summary=True),
    )  # fmt: skip
    done = run(client, test)
    assert [a["verdict"] for a in done["answers"]] == ["right", "named", "wrong", "right"]
    assert done["verdicts"] == {"right": 2, "named": 1, "wrong": 1, "none": 0}
    assert done["answers"][0]["why"] == "It is the same."
    assert done["answers"][0]["result"]["causes"][0]["title"] == "Worn tire"
    compared = endpoint.asked[2]["messages"][1]["content"]
    assert "Confirmed answer:\nThe tire was worn" in compared and "1. Worn tire" in compared
    # The assistant itself never gets the confirmed answer.
    assert "was worn" not in json.dumps(endpoint.asked[:2])
    # The answers are not questions of people.
    assert client.get(url(mid)).json() == before

    # A person knows better, and the next test is compared with this.
    third = done["answers"][2]["id"]
    body = {"verdict": "named"}
    fixed = client.put(f"{BASE}/tests/{test['id']}/answers/{third}", json=body).json()
    assert (fixed["answers"][2]["verdict"], fixed["answers"][2]["by"]) == ("named", "Test")
    client.delete(f"{BASE}/questions/{first['id']}")
    again = start(client)
    assert [a["before"] for a in again["answers"]] == ["named", "named", "right"]
    # What was asked before stays as it was.
    assert client.get(f"{BASE}/tests/{test['id']}").json()["questions"] == 4
    assert [x["id"] for x in client.get(BASE).json()["tests"]] == [again["id"], test["id"]]


def test_nothing_tells_the_answer(client, blf, endpoint):
    mid = blf["id"]
    case = {"kind": "case", "title": "Tire", "symptom": "It locks", "cause": "Worn tire"}
    client.post(f"{API}/knowledge", json={**case, "title": "Own tire", "measurement_id": mid})
    client.post(f"{API}/knowledge", json={**case, "title": "Other tire"})
    mark = {"start_ns": 0, "end_ns": 0, "text": "Here is the secret"}
    kept = client.post(f"{API}/measurements/{mid}/bookmarks", json=mark)
    assert kept.status_code == 201, kept.text
    question(client, mid)
    rule = {"kind": "rule", "title": "Grip", "text": "It is less when wet", "evidence": ["E1"]}
    endpoint.asked.clear()  # to which domain the cases belong
    endpoint.says(SEARCH, FINISH, report(learned=[rule]), judged())
    done = run(client, start(client))
    assert [a["verdict"] for a in done["answers"]] == ["wrong"]
    assert done["answers"][0]["result"]["learned"] == []  # nobody has to decide on it
    told = json.dumps(endpoint.asked)
    assert "Other tire" in told and "Own tire" not in told and "secret" not in told
    # It is not an open question either.
    assert client.get(f"{API}/knowledge/questions").json() == []
    # But a person who asks gets all of it.
    endpoint.says(SEARCH, FINISH, report())
    a = ask(client, mid)
    for _ in range(2):
        client.post(url(mid, a["id"], "next"))
    assert "Own tire" in endpoint.question() and "secret" in endpoint.question()
    client.delete(f"{API}/measurements/{mid}/bookmarks/{kept.json()['id']}")


def test_problems_wait_for_a_person(client, blf, endpoint):
    mid = blf["id"]
    question(client, mid)
    question(client, mid)
    test = start(client)
    endpoint.says("?", "?")  # twice nothing that can be read
    now = run(client, test)
    assert "cannot be read" in now["problem"] and now["answers"][0]["verdict"] is None
    asked = len(endpoint.asked)
    run(client, test)
    assert len(endpoint.asked) == asked, "it does not go on by itself"
    path = f"{BASE}/tests/{test['id']}"
    assert client.post(f"{path}/again").json()["problem"] is None
    endpoint.says(FINISH, report(), "?", "?")  # now the comparison fails
    now = run(client, test)
    assert "cannot be read" in now["problem"] and now["answers"][0]["result"]
    skipped = client.post(f"{path}/skip").json()
    assert skipped["answers"][0]["verdict"] == "none" and skipped["problem"] is None
    endpoint.says(FINISH, report(causes=CAUSES), judged(1))
    done = run(client, test)
    assert done["verdicts"] == {"right": 1, "named": 0, "wrong": 0, "none": 1}
    # Without an answer, there is nothing to compare the next one with.
    assert [a["before"] for a in start(client)["answers"]] == [None, "right"]


def test_questions_that_are_refused(client, blf):
    assert "confirmed answer" in question(client, blf["id"], " ", 400)["detail"]
    question(client, "0" * 32, status=404)
    x = question(client, blf["id"])
    body = {"measurement_id": blf["id"], "question": "", "expected": "a"}
    assert client.put(f"{BASE}/questions/{x['id']}", json=body).status_code == 400
    body["question"] = "Why?"
    assert client.put(f"{BASE}/questions/{x['id']}", json=body).json()["question"] == "Why?"
    assert client.delete(f"{BASE}/questions/{'0' * 32}").status_code == 404


@pytest.mark.usefixtures("entra")
def test_who_can_test_and_what_goes_with_the_workspace(root, samples, endpoint):  # noqa: F811
    (ann, _), (bob, bobs) = person("Ann"), person("Bob")
    space = create(ann, "Cars")
    m = add(ann, samples, space)
    mid, where = m.rsplit("/", 1)[-1], {"workspace": space}
    x = question(ann, mid, where=where)
    assert "in this workspace" in question(ann, mid, status=400)["detail"]
    test = start(ann, where=where)
    assert bob.get(BASE, params=where).status_code == 404
    share(ann, space, bobs)
    assert len(bob.get(BASE, params=where).json()["tests"]) == 1
    assert bob.get(f"{BASE}/tests/{test['id']}", params=where).status_code == 200
    start(bob, 403, where)
    assert bob.post(f"{BASE}/tests/{test['id']}/next", params=where).status_code == 403
    assert bob.delete(f"{BASE}/questions/{x['id']}", params=where).status_code == 403
    # In an own workspace, those of another one are not there.
    assert bob.get(f"{BASE}/tests/{test['id']}").status_code == 404
    assert bob.delete(f"{BASE}/questions/{x['id']}").status_code == 404
    # Bob may edit now, but only Ann goes on with her test.
    share(ann, space, bobs, True)
    assert bob.post(f"{BASE}/tests/{test['id']}/next", params=where).status_code == 403

    ann.delete(m)
    now = ann.get(BASE, params=where).json()
    assert now["questions"] == [] and now["tests"][0]["questions"] == 0
    assert ann.delete(f"{API}/workspaces/{space}").status_code == 202

    # The first workspace of a person gives everything in it to a new one.
    first = me(ann)
    mid = add(ann, samples).rsplit("/", 1)[-1]
    question(ann, mid)
    start(ann)
    share(ann, first, bobs)
    new = root.put(f"{ADMIN}/workspaces/{first}/owner", json={"username": bobs}).json()["id"]
    assert ann.get(BASE).json() == {"questions": [], "tests": []}
    moved = bob.get(BASE, params={"workspace": new}).json()
    assert len(moved["questions"]) == 1 and moved["tests"][0]["questions"] == 1
    assert bob.delete(f"{API}/workspaces/{new}").status_code == 202
    assert bob.delete(f"{API}/trash/workspaces/{new}").status_code == 202
