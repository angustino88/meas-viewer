"""The same problem in the cases of several teams, see knowledge/issues.py"""

import numpy as np
import pytest
from sqlalchemy import select
from test_auth import entra  # noqa: F401
from test_hub import CASE, H, save, tools_of
from test_workspaces import me, person

from app.agent.tools.knowledge import read_case
from app.core.db import session_scope
from app.domain.models import HubCompared, HubPair, SystemRole
from app.knowledge import hybrid, issues
from app.processing import embedding, reranking

pytestmark = pytest.mark.usefixtures("entra")


@pytest.fixture
def model(monkeypatch):
    """All texts are alike. Two causes are the same if they begin with the same word."""

    def scores(pairs):
        return [5.0 if a.split()[0] == b.split()[0] else -5.0 for a, b in pairs]

    flat = np.full(384, 384**-0.5, dtype=np.float32)
    monkeypatch.setattr(embedding, "encode", lambda texts, **_: np.array([flat] * len(texts)))
    monkeypatch.setattr(reranking, "there", lambda: True)
    monkeypatch.setattr(reranking, "scores", scores)
    # The cases of other tests have the same symptoms.
    monkeypatch.setattr(issues, "NEAREST", 1000)
    monkeypatch.setattr(issues, "MOST_TOLD", 1000)
    with session_scope() as s:
        s.query(HubPair).delete()
        s.query(HubCompared).delete()

    def learn():
        hybrid.fill()
        issues.fill(60)

    return learn


def case(b, title, cause, **more):
    return save(b, title=title, **(CASE | {"cause": cause} | more))


def of(b, *entries):
    """The group with the first of these"""
    r = b.get(f"{H}/issues")
    assert r.status_code == 200, r.text
    return next(
        (x for x in r.json()["issues"] if entries[0] in {y["id"] for y in x["cases"]}), None
    )


def ids(group):
    return {x["id"] for x in group["cases"]}


def test_the_same_problem_of_two_teams(model):
    a, _ = person("Team one")
    b, _ = person("Team two")
    boss, _ = person("Decides", role=SystemRole.ADMIN)
    one = case(a, "Lamp while parking", "Zinc gap too large")
    two = case(b, "Leuchte beim Rangieren", "Zinc gap is large")
    private = case(b, "Not shared", "Zinc gap", sharing="local")
    other = case(b, "Lamp at speed", "Yttrium cable broken")
    model()
    group = of(a, one)
    assert ids(group) == {one, two}, "without the one that is not shared"
    assert (group["teams"], group["confirmed"]) == (2, False)
    assert other in {x["id"] for x in group["alike"]}
    assert ids(of(b, one)) == {one, two, private}, "its own team sees it"

    # Only what a person has said gets to the assistant as a fact.
    def told():
        with session_scope() as s:
            return read_case(tools_of(s, me(a)), "Lamp while parking").text

    assert "another cause" in told() and "Lamp at speed" in told()
    assert "about the same problem" not in told()
    body = {"entries": [one, two], "same": True}
    assert a.put(f"{H}/issues", json=body).status_code == 403
    assert boss.put(f"{H}/issues", json=body).status_code == 204
    assert of(a, one)["confirmed"]
    assert "about the same problem: “Leuchte beim Rangieren”" in told()
    assert "Not shared" not in told()

    # A withdrawn case is in no group any more, and nothing says that it was there.
    assert b.put(f"{H}/{two}/sharing", json={"mode": "local"}).status_code == 204
    assert of(a, one) is None and "Rangieren" not in told()
    assert boss.put(f"{H}/issues", json=body).status_code == 404


def test_a_person_takes_one_out(model):
    a, _ = person("Sorts")
    boss, _ = person("Sorts them", role=SystemRole.ADMIN)
    three = [case(a, f"Case {n}", "Xenon lamp") for n in range(3)]
    model()
    assert ids(of(a, three[0])) == set(three)
    body = {"entries": three, "same": False}
    assert boss.put(f"{H}/issues", json=body).status_code == 400
    assert boss.put(f"{H}/issues", json=body | {"one": three[2]}).status_code == 204
    assert ids(of(a, three[0])) == set(three[:2]) and of(a, three[2]) is None
    with session_scope() as s:
        s.query(HubCompared).delete()
    model()
    assert of(a, three[2]) is None, "it stays apart when they are compared again"


def test_only_what_has_changed_is_compared(model, monkeypatch):
    a, _ = person("Changes")
    entry = case(a, "One", "Wolfram")
    case(a, "Two", "Wolfram")
    model()
    assert issues.fill() == 0
    assert of(a, entry)
    body = {"kind": "case", "title": "One", "tags": [], "sharing": "auto"} | CASE
    r = a.put(f"{H}/../knowledge/{entry}".replace("/hub/..", ""), json=body | {"cause": "Vanadium"})
    assert r.status_code == 200, r.text
    model()
    assert of(a, entry) is None
    monkeypatch.setattr(reranking, "there", lambda: False)
    monkeypatch.setattr(reranking, "scores", lambda _: None)
    with session_scope() as s:
        before = len(s.scalars(select(HubCompared)).all())
    assert issues.fill(60) == before, "without the model, all are compared by their vectors"


def pair(a, b, same=None, kind="same", score=1.0):
    return HubPair(a_id=a, b_id=b, same=same, kind=kind, score=score)


def test_groups():
    def found(*pairs):
        return sorted(sorted(x) for x in issues.together(pairs))

    assert found(pair("a", "b"), pair("b", "c"), pair("a", "c")) == [["a", "b", "c"]]
    chain = [pair("a", "b", score=3), pair("b", "c"), pair("c", "d", score=2), pair("d", "e")]
    assert found(*chain) == [["a", "b"], ["c", "d", "e"]], "a chain is no group"
    assert found(pair("a", "b", kind="alike")) == []
    assert found(pair("a", "b", kind=None, same=True)) == [["a", "b"]]
    kept = pair("a", "c", same=False, kind="same")
    assert found(pair("a", "b", score=9), pair("b", "c"), kept) == [["a", "b"]]


def test_cases_wait_for_the_model(model, monkeypatch):
    """What is compared by vectors only would stay like this."""
    a, _ = person("Waits")
    one, two = case(a, "Lamp", "Osmium gap large"), case(a, "Light", "Osmium gap too large")

    def away(_):
        reranking.missed += 1

    with monkeypatch.context() as x:
        x.setattr(reranking, "scores", away)
        model()
    assert of(a, one) is None
    model()
    assert ids(of(a, one)) == {one, two}
