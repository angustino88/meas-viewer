"""What became of the fix of a case"""

from datetime import timedelta

import pytest
from test_auth import entra  # noqa: F401
from test_hub import CASE as OLD
from test_hub import H, K, became, hub_of, me, person, save, tools_of, tried

from app.agent.tools.knowledge import read_case
from app.core.db import session_scope
from app.domain.models import FixAttempt, HubPolicy, SystemRole, User, utcnow
from app.knowledge import attempts

pytestmark = pytest.mark.usefixtures("entra")
CASE = OLD | {"fix": "Tighten the plug"}
K1 = f"{K}/overview"


def told(b, name):
    with session_scope() as s:
        return read_case(tools_of(s, me(b)), name).text


def test_the_last_word_of_each_team():
    now = utcnow()

    def rows(*some):
        """Each is the team, the result, and what was done instead"""
        return [FixAttempt(workspace_id=w, result=x, done=done, seen=now, at=now + timedelta(n))
                for n, (w, x, done) in enumerate(some)]  # fmt: skip

    def of(*some):
        return attempts.became(rows(*some), "own", now)

    assert of() == attempts.Became()
    assert of(("own", "worked", "")).own == "worked"
    x = of(("a", "failed", ""), ("a", "worked", ""), ("b", "failed", ""))
    assert (x.solved, x.unsolved, x.own, x.back) == (1, 1, None, False)
    assert of(("own", "worked", ""), ("own", "back", "")).back
    assert of(("own", "worked", ""), ("b", "back", "")).back
    assert not of(("b", "back", ""), ("own", "failed", "")).back, "its team has looked at it"
    assert not of(("b", "back", ""), ("b", "worked", "")).back, "taken back by who has said it"
    assert not of(("b", "back", "Another cable")).back, "that was another fix"
    assert attempts.became(rows(("b", "back", "")), "own", now - timedelta(1)) == attempts.Became()


def test_the_own_team_says_it_too():
    a, _ = person("Own team")
    entry = save(a, title="Loose plug", **CASE | {"sharing": "local"})
    before = became(a, entry)
    assert (before["attempts"], before["back"], before["shared"]) == ([], False, False)
    tried(a, entry, "failed", where="Release 4,  below  0 °C")
    tried(a, entry, "worked", where="Release 4", done="A new plug")
    last, first = became(a, entry)["attempts"]
    assert (first["result"], first["where"]) == ("failed", "Release 4, below 0 °C")
    assert first["own"] and first["mine"] and not first["earlier"] and not first["hidden"]
    said = told(a, "Loose plug")
    assert "- It did not work, Release 4, below 0 °C" in said
    assert "- Another fix (A new plug) worked, Release 4" in said
    assert "unless the conditions are different" in said
    assert a.get(K1).json()["back"] == []
    tried(a, entry, "back")
    assert [x["id"] for x in a.get(K1).json()["back"]] == [entry]
    assert "Do not propose this fix as the solution" in told(a, "Loose plug")
    details = CASE | {"title": "Loose plug", "fix": "A plug with a lock", "sharing": "local"}
    assert a.put(f"{K}/{entry}", json=details).status_code == 200
    assert a.get(K1).json()["back"] == [], "somebody has looked at it"
    now = became(a, entry)
    assert all(x["earlier"] for x in now["attempts"]) and not now["back"]
    assert "about an earlier text of this case" in told(a, "Loose plug")


def test_what_other_teams_can_read():
    a, _ = person("Wrote it")
    b, _ = person("Tried it")
    c, _ = person("Reads it")
    boss, _ = person("Admin", role=SystemRole.ADMIN)
    entry = save(a, title="Shared plug", **CASE)
    tried(b, entry, "failed", where="Release 5 of Zeppelin")
    mine, other = became(b, entry)["attempts"][0], became(c, entry)["attempts"][0]
    assert mine["mine"] and not other["mine"] and other["where"] == "Release 5 of Zeppelin"
    assert not {"by", "workspace_id", "user_id"} & other.keys()
    assert "in another team" in told(c, "hub-" + entry)
    with session_scope() as s:
        tenant = s.get_one(User, me(boss)).tenant_id
        s.merge(HubPolicy(tenant=tenant, rules=[], terms=[{"text": "Zeppelin", "mode": "review"}]))
    try:
        hidden = became(c, entry)["attempts"][0]
        assert (hidden["where"], hidden["hidden"], hidden["result"]) == ("", True, "failed")
        assert became(b, entry)["attempts"][0]["where"], "who has written it still sees it"
        assert "Zeppelin" not in told(c, "hub-" + entry)
    finally:
        with session_scope() as s:
            s.delete(s.get_one(HubPolicy, tenant))
    assert c.delete(f"{H}/{entry}/attempts/{mine['id']}").status_code == 204
    assert len(became(b, entry)["attempts"]) == 1, "only who has said it takes it back"


def test_a_problem_that_came_back_counts_against_the_fix():
    a, _ = person("Fixes")
    b, _ = person("Sees it again")
    entry = save(a, title="Comes back", **CASE)

    def worth():
        return hub_of(b)[entry].priority([])

    before = worth()
    tried(a, entry, "worked")
    good = worth()
    assert good > before
    tried(b, entry, "back")
    assert worth() <= before and hub_of(b)[entry].back
    assert b.get(f"{H}/{entry}").json()["back"]
    assert [x["id"] for x in a.get(K1).json()["back"]] == [entry]
    tried(a, entry, "worked")
    assert not hub_of(b)[entry].back and hub_of(b)[entry].unsolved == 1


def test_who_may_say_it():
    a, _ = person("Has a rule")
    b, _ = person("Another team")
    private = save(a, title="Private", **CASE | {"sharing": "local"})
    assert b.get(f"{H}/{private}/attempts").status_code == 404
    rule = a.post(K, json={"kind": "rule", "title": "A rule", "text": "Below 5 V"}).json()["id"]
    assert a.get(f"{H}/{rule}/attempts").status_code == 400
    old = became(a, private)["seen"]
    details = CASE | {"title": "Private", "fix": "Another", "sharing": "local"}
    assert a.put(f"{K}/{private}", json=details).status_code == 200
    r = a.post(f"{H}/{private}/attempts", json={"seen": old, "result": "worked"})
    assert r.status_code == 409
    for _ in range(attempts.MOST):
        tried(a, private, "worked")
    tried(a, private, "worked", status=400)
