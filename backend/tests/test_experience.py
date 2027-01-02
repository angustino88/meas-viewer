"""What several cases about the same problem teach together, see knowledge/experience.py"""

import re
import uuid

import pytest
from sqlalchemy import select
from test_attempts import told
from test_auth import entra  # noqa: F401
from test_hub import CASE, H, K, save, tools_of, tried
from test_issues import case, of
from test_issues import model as model
from test_workspaces import me, person

from app.agent.tools.knowledge import search_knowledge
from app.core.db import session_scope
from app.domain.models import Experience, ExperienceCase, HubPolicy, SystemRole, User
from app.knowledge import experience

pytestmark = pytest.mark.usefixtures("entra")
E = f"{H}/experiences"
CAUSE = "Zinc plug was loose"


def said(*more, title="Loose zinc plug"):
    points = [("common", "The zinc plug was loose in all of them (C1, C2, C3)", ["C1", "C2, C3"]),
              ("helps", "A plug with a lock has worked", "C2"), *more]  # fmt: skip
    return {"title": title,
            "points": [{"about": a, "text": t, "cases": c} for a, t, c in points]}  # fmt: skip


@pytest.fixture
def group(model):
    """Three cases of two teams, and a boss who has said that they are the same problem"""
    a, _ = person("Experience A")
    b, _ = person("Experience B")
    boss, _ = person("Experience boss", role=SystemRole.ADMIN)
    # Another word in each test, so that the cases of the others are in groups of their own
    cause = f"{uuid.uuid4().hex} {CAUSE}"
    ids = [case(x, f"Lamp {n}", cause) for x, n in ((a, "one"), (a, "two"), (b, "three"))]
    model()
    r = boss.put(f"{H}/issues", json={"entries": ids, "same": True})
    assert r.status_code == 204, r.text
    return a, b, boss, ids


def read(who, entry):
    return who.get(f"{K}/{entry}").json()["details"]["cause"]


def shown(who, ids):
    return of(who, *ids)["experiences"]


def confirm(who, x, status=204, **more):
    r = who.put(f"{E}/{x['id']}", json={"title": x["title"], "points": x["points"]} | more)
    assert r.status_code == status, r.text
    return r


def test_from_the_proposal_to_the_assistant(group, model, endpoint):
    a, b, boss, ids = group
    tried(b, ids[2], "worked", where="Release 4 of the pump")
    endpoint.says(said(
        ("common", "Only one says it", ["C1"]), ("where", "Nobody says it", []),
        ("where", "Not a case", ["C9"]), ("strange", "Another word", ["C1"]),
    ))  # fmt: skip
    assert a.post(E, json={"entries": ids}).status_code == 403
    assert boss.post(E, json={"entries": ids[:2]}).status_code == 422
    assert boss.post(E, json={"entries": ids}).status_code == 204
    asked = endpoint.question()
    assert "Lamp three" in asked and "The fix worked, Release 4 of the pump" in asked

    (x,) = shown(boss, ids)
    assert (x["title"], x["checked"], x["again"], x["more"]) == ("Loose zinc plug", False, False, 0)
    assert [y["about"] for y in x["points"]] == ["common", "helps"]
    assert x["points"][0]["text"] == "The zinc plug was loose in all of them"
    assert set(x["points"][0]["cases"]) == set(ids)
    assert shown(a, ids) == [], "nobody has checked it"
    assert "Experience from" not in told(a, "Lamp one")

    assert a.put(f"{E}/{x['id']}", json={"title": "T", "points": []}).status_code == 403
    confirm(boss, x, 400, points=[])
    confirm(boss, x, points=[x["points"][0] | {"text": "All zinc plugs were loose"}])
    assert shown(a, ids)[0]["checked"] and len(shown(b, ids)[0]["points"]) == 1
    text = told(a, "Lamp one")
    assert "Experience from 3 solved cases about the same problem" in text
    assert "All zinc plugs were loose (3 of 3 cases)" in text and "“Lamp three”" in text
    assert "Experience from 3" in told(b, "hub-" + ids[0]), "also from a case of another team"
    with session_scope() as s:
        found = search_knowledge(tools_of(s, me(a)), "Lamp two zinc plug").text
    assert found.count("Experience from 3 solved cases") == 1
    save(b, title="Lamp five", **CASE | {"cause": read(b, ids[2])})
    model()
    (x,) = shown(a, ids)
    assert x["more"] == 1 and not of(a, *ids)["confirmed"], "it stays when a case comes in"


def test_it_has_to_be_checked_again(group, endpoint):
    a, b, boss, ids = group
    endpoint.says(said())
    boss.post(E, json={"entries": ids})
    confirm(boss, shown(boss, ids)[0])
    change = {"title": "Lamp three", **CASE, "sharing": "auto"}
    change["cause"] = f"{read(b, ids[2])}, and wet"
    assert b.put(f"{K}/{ids[2]}", json=change).status_code == 200
    (x,) = shown(boss, ids)
    assert x["again"] and shown(a, ids) == []
    assert "Experience from" not in told(a, "Lamp one")
    confirm(boss, x, 409)
    endpoint.says(said(title="Newer"))
    boss.post(E, json={"entries": ids})
    new, old = shown(boss, ids)
    assert (new["checked"], old["checked"]) == (False, True), "the old one stays until then"
    confirm(boss, new)
    assert [y["title"] for y in shown(a, ids)] == ["Newer"]
    boss.put(f"{H}/issues", json={"entries": ids, "same": False, "one": ids[2]})
    assert "Experience from" not in told(a, "Lamp one"), "it is another problem"


def test_nobody_sees_a_case_through_it(group, endpoint):
    a, b, boss, ids = group
    endpoint.says(said())
    boss.post(E, json={"entries": ids})
    confirm(boss, shown(boss, ids)[0])
    assert shown(a, ids)
    assert b.put(f"{H}/{ids[2]}/sharing", json={"mode": "local"}).status_code == 204
    assert all(x["experiences"] == [] for x in a.get(f"{H}/issues").json()["issues"])
    assert "Experience from" not in told(a, "Lamp one")
    assert boss.delete(f"{E}/{'0' * 32}").status_code == 404

    b.delete(f"{K}/{ids[2]}")
    with session_scope() as s:
        c = ExperienceCase
        left = select(Experience).join(c).where(c.case_id == ids[0])
        assert s.scalars(left).unique().one().total == 3
        assert experience.forget(s) >= 1
        s.flush()
        assert s.scalars(left).unique().one_or_none() is None


def test_what_is_refused(group, endpoint):
    a, b, boss, ids = group
    other = case(a, "Lamp four", "Copper cable was cut")
    r = boss.post(E, json={"entries": [*ids[:2], other]})
    assert r.status_code == 409 and "First confirm" in r.json()["detail"]
    secret = save(a, title="Secret", **CASE | {"sharing": "local"})
    assert boss.post(E, json={"entries": [*ids, secret]}).status_code == 404
    endpoint.says({"title": "", "points": [{"about": "where", "text": "Here", "cases": ["C1"]}]})
    r = boss.post(E, json={"entries": ids})
    assert r.status_code == 409 and "nothing that these cases have in common" in r.json()["detail"]
    endpoint.says(said())
    boss.post(E, json={"entries": ids})
    x = shown(boss, ids)[0]
    gone = case(a, "Lamp gone", read(a, ids[0]))
    boss.put(f"{H}/issues", json={"entries": [*ids, gone], "same": True})
    endpoint.says(lambda: a.delete(f"{K}/{gone}") and said())
    r = boss.post(E, json={"entries": [*ids, gone]})
    assert r.status_code == 409 and "deleted in the meantime" in r.json()["detail"]
    with session_scope() as s:
        tenant = s.get_one(User, me(boss)).tenant_id
        s.merge(HubPolicy(tenant=tenant, rules=[], terms=[{"text": "Quokka", "mode": "review"}]))
    try:
        r = confirm(boss, x, 409, title="As in Quokka")
        assert re.search("confidential", r.json()["detail"])
    finally:
        with session_scope() as s:
            s.query(HubPolicy).filter_by(tenant=tenant).delete()
    assert boss.delete(f"{E}/{x['id']}").status_code == 204
    assert shown(boss, ids) == []
