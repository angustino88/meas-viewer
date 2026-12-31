"""Exercise the organization boundary through real workspace sessions and assistant tools."""

import pytest
from conftest import API
from test_auth import entra  # noqa: F401
from test_workspaces import me, person, share

from app.core.db import session_scope
from app.domain.models import Knowledge, SystemRole, User, Workspace
from app.services import hub
from app.services.agent_tools import Tools

pytestmark = pytest.mark.usefixtures("entra")
H = f"{API}/hub"
K = f"{API}/knowledge"


def save(b, **values):
    body = dict(
        kind="rule", title="Routing", text="Wakeup routing timeout", tags=["component=Gateway"]
    )
    r = b.post(K, json=body | values)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_boundaries_and_assistant():
    a, _ = person("Writer")
    b, _ = person("Reader")
    visitor, _ = person("Guest", role=SystemRole.VISITOR)
    entry = save(a)
    local = save(a, sharing="local")
    assert visitor.get(H).status_code == 403
    assert b.get(f"{K}/{entry}").status_code == 404
    assert b.get(f"{H}/{local}").status_code == 404
    result = b.get(H, params={"q": "routing", "label": "component=Gateway"}).json()
    assert entry in [x["id"] for x in result["items"]]
    item = b.get(f"{H}/{entry}").json()
    assert "details" not in item and "recording" not in item and "by" not in item
    vote = dict(value=True, revision=item["revision"])
    for _ in range(2):
        assert b.put(f"{H}/{entry}/vote", json=vote).status_code == 204
    assert b.get(f"{H}/{entry}").json()["useful"] == 1
    assert b.put(f"{H}/{entry}/decision", json=vote).status_code == 403
    assert b.put(f"{H}/{entry}/sharing", json={"mode": "auto"}).status_code == 404
    uid = me(b)
    with session_scope() as s:
        tools = Tools.__new__(Tools)
        tools.s, tools.workspace_id, tools.hub_user = s, uid, s.get_one(User, uid)
        tools.tags, tools.domains, tools.without = [], [], None
        tools.where, tools.may_see = "", lambda _: True
        assert not tools.knows_nothing()
        assert any(x["id"] == "hub-" + entry for x in tools.search_knowledge("routing").sources)
        tools.tags = ["release 5"]
        assert not any(x["id"] == "hub-" + entry for x in tools.search_knowledge("routing").sources)
    assert a.put(f"{H}/{entry}/sharing", json={"mode": "local"}).status_code == 204
    assert b.get(f"{H}/{entry}").status_code == 404
    with session_scope() as s:
        assert entry not in hub.external(s, s.get_one(User, uid), uid)


def test_policy_and_revisions():
    admin, _ = person("Admin", role=SystemRole.ADMIN)
    a, _ = person("Engineer")
    b, name = person("Colleague")
    entry = save(a)
    share(a, me(a), name)
    assert (
        b.put(
            H + "/context", params={"workspace": me(a)}, json={"mode": "auto", "labels": []}
        ).status_code
        == 403
    )
    assert (
        a.put(
            H + "/context", json={"mode": "auto", "labels": ["product=Commercial/Truck"]}
        ).status_code
        == 204
    )
    policy = admin.get(H).json()["policy"]
    policy["rules"] = [dict(labels=["product=Commercial", "component=Gateway"], mode="review")]
    assert a.put(H + "/policy", json=policy).status_code == 403
    assert admin.put(H + "/policy", json=policy).status_code == 204
    assert admin.put(H + "/policy", json=policy).status_code == 409
    assert b.get(f"{H}/{entry}").status_code == 404
    q = admin.get(H, params={"tab": "review"}).json()["items"]
    item = next(x for x in q if x["id"] == entry)
    decision = dict(revision=item["revision"], value=True)
    assert admin.put(f"{H}/{entry}/decision", json=decision).status_code == 204
    assert b.get(f"{H}/{entry}").status_code == 200
    with session_scope() as s:
        s.get_one(Knowledge, entry).title = "Edited"
    assert admin.put(f"{H}/{entry}/decision", json=decision).status_code == 409
    assert b.get(f"{H}/{entry}").status_code == 404
    policy = admin.get(H).json()["policy"]
    policy["rules"].append(dict(labels=["component=Gateway"], mode="local"))
    assert admin.put(H + "/policy", json=policy).status_code == 204
    assert admin.get(f"{H}/{entry}").status_code == 404
    assert (
        admin.put(
            H + "/policy", json=dict(version=admin.get(H).json()["policy"]["version"], rules=[])
        ).status_code
        == 204
    )


def test_legacy_trash_tenant_and_graph():
    a, _ = person("Owner")
    b, _ = person("Peer")
    one, two = save(a), save(a, title="Timeout")
    assert two in [x["id"] for x in b.get(f"{H}/{one}").json()["related"]]
    with session_scope() as s:
        x = s.get_one(Knowledge, two)
        x.sharing = None
    assert b.get(f"{H}/{two}").status_code == 404
    with session_scope() as s:
        w = s.get_one(Workspace, s.get_one(Knowledge, one).workspace_id)
        w.trashed_at = w.created_at
    assert b.get(f"{H}/{one}").status_code == 404
    with session_scope() as s:
        w = s.get_one(Workspace, s.get_one(Knowledge, one).workspace_id)
        w.trashed_at = None
        w.owner.tenant_id = "other"
    assert b.get(f"{H}/{one}").status_code == 404


def test_locked_context_rejection_and_documents():
    from test_knowledge import add

    a, _ = person("Author")
    b, _ = person("Reviewer", role=SystemRole.ADMIN)
    c, _ = person("Outside")
    entry = save(a)
    where = {"params": {"workspace": me(a)}}
    settings = {"mode": "local", "labels": ["customer=Restricted"], "locked": True}
    assert b.put(H + "/context", json=settings, **where).status_code == 204
    assert c.get(f"{H}/{entry}").status_code == 404
    settings.update(locked=False, mode="auto")
    assert a.put(H + "/context", json=settings).status_code == 403
    assert b.put(H + "/context", json=settings, **where).status_code == 204
    revision = b.get(f"{H}/{entry}").json()["revision"]
    decision = {"revision": revision, "value": False}
    assert b.put(f"{H}/{entry}/decision", json=decision).status_code == 204
    assert c.get(f"{H}/{entry}").status_code == 404
    with session_scope() as s:
        s.get_one(Knowledge, entry).title = "Resubmitted"
    assert c.get(f"{H}/{entry}").status_code == 404
    assert b.get(f"{H}/{entry}").json()["state"] == "review"
    doc = add(a, "bus.txt", b"Truck bus voltage")["id"]
    assert c.get(f"{H}/{doc}").status_code == 404
    pending = b.get(f"{H}/{doc}").json()
    assert pending["state"] == "review"
    decision = {"revision": pending["revision"], "value": True}
    assert b.put(f"{H}/{doc}/decision", json=decision).status_code == 204
    assert c.get(f"{H}/{doc}").json()["parts"][0]["text"] == "Truck bus voltage"


def test_case_projection():
    a, _ = person("Solver")
    b, _ = person("Analyst")
    entry = save(a, kind="case", symptom="Alarm", cause="Bad plug", fix="Replace plug")
    with session_scope() as s:
        x = s.get_one(Knowledge, entry)
        x.details = x.details | {"recording": {"filename": "secret.blf"}, "unread": True}
    assert b.get(f"{H}/{entry}").status_code == 404
    with session_scope() as s:
        x = s.get_one(Knowledge, entry)
        x.details = {k: v for k, v in x.details.items() if k != "unread"}
    response = b.get(f"{H}/{entry}")
    assert "Replace plug" in response.text and "secret.blf" not in response.text
    assert response.json()["validation"] == "Reported case"
