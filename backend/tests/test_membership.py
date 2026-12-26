"""Visitors, how they become members, and what each role may do."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import API
from fastapi.routing import APIRoute
from test_admin import ADMIN, give, report, role, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import WS, add, create, listed, me, person, share

from app.core.db import session_scope
from app.domain.models import MembershipRequest, SystemRole, User, Workspace
from app.services import roles
from app.services.errors import ServiceError
from app.services.roles import Feature

pytestmark = pytest.mark.usefixtures("entra")
MINE = f"{API}/membership"
UPLOADS = f"{API}/measurements/uploads"


def visitor(name="Vic"):
    return person(name, role=None)


def ask(b, reason="I look at brake tests"):
    return b.post(MINE, json={"reason": reason})


def waiting(root, b):  # noqa: F811
    user = me(b)
    return next((x for x in root.get(f"{ADMIN}/membership").json() if x["user_id"] == user), None)


def answer(root, request, approve, text=""):  # noqa: F811
    body = {"approve": approve, "answer": text}
    return root.put(f"{ADMIN}/membership/{request['id']}", json=body)


# ---------------------------------------------------------------- what the roles may do


def test_somebody_new_is_a_visitor(entra):  # noqa: F811
    b, _ = visitor()
    user = b.get(f"{API}/auth/me").json()["user"]
    assert user["role"] == "visitor" and user["features"] == []
    ann, _ = person("Ann")
    assert ann.get(f"{API}/auth/me").json()["user"]["features"] == sorted(Feature)


def test_every_role_has_features_and_a_limit():
    for x in SystemRole:
        user = User(username="a", object_id="b", role=x)
        assert roles.quota_of(user) > 0
        assert roles.features_of(user) == (set() if x == SystemRole.VISITOR else set(Feature))
    for feature in Feature:
        with pytest.raises(ServiceError, match="Only members can"):
            roles.need(User(username="a", object_id="b", role="visitor"), feature)
    # A role of another version can do least.
    assert roles.role_of(User(username="a", object_id="b", role="boss")) == SystemRole.VISITOR


def test_the_limits_of_storage(root, entra, monkeypatch):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")

    def limit(b):
        return b.get(f"{API}/storage/usage").json()["quota_bytes"]

    assert [limit(x) for x in (vic, ann, root)] == [5e9, 50e9, 100e9]
    big = {"filename": "a.asc", "size_bytes": 6_000_000_000}
    monkeypatch.setattr(entra, "disk_block_percent", 100)
    r = vic.post(UPLOADS, json=big)
    assert r.status_code == 413
    assert "your limit of 5 GB" in r.json()["detail"] and "Members have 50 GB" in r.json()["detail"]
    people = {x["id"]: x["quota_bytes"] for x in report(root)["people"]}
    assert people[me(vic)] == 5e9 and people[me(ann)] == 50e9 and people[me(root)] == 100e9

    monkeypatch.setattr(entra, "member_quota_bytes", 10)
    r = ann.post(UPLOADS, json={**big, "size_bytes": 11})
    assert r.status_code == 413 and "Members have" not in r.json()["detail"]


def test_files_that_come_at_the_same_moment_share_the_limit(entra, monkeypatch):  # noqa: F811
    vic, _ = visitor()
    monkeypatch.setattr(entra, "visitor_quota_bytes", 2500)

    def start(i):
        return vic.post(UPLOADS, json={"filename": f"{i}.asc", "size_bytes": 1000}).status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(start, range(6))) == [201, 201, 413, 413, 413, 413]
    assert vic.get(f"{API}/storage/usage").json()["own_bytes"] == 2000


def test_a_visitor_works_with_own_recordings_but_needs_a_member_for_the_rest(samples):
    (vic, _), (_, bob_name) = visitor(), person("Bob")
    m, own = add(vic, samples), me(vic)
    assert vic.post(f"{m}/open").status_code == 200
    assert len(vic.get(f"{m}/frames").json()) == 200
    members = f"{WS}/{own}/members"
    mid = m.rsplit("/", 1)[-1]
    for method, url, body in (
        ("POST", WS, {"name": "Second"}),
        ("PUT", members, {"username": bob_name}),
        ("PUT", f"{WS}/{own}/link", {"access": "view"}),
        ("PUT", f"{WS}/{own}/link", {"access": "edit"}),
        ("GET", f"{API}/people?q=bob", None),
        ("PATCH", m, {"shared": True}),
        ("PATCH", m, {"keep": True}),
        ("POST", f"{m}/ai/find", {"text": "speed"}),
        ("POST", f"{m}/ai/signals", {"signals": []}),
    ):
        r = vic.request(method, url, json=body)
        assert r.status_code == 403 and "Only members can" in r.json()["detail"], f"{method} {url}"
    r = vic.post(f"{API}/measurements/bulk", json={"ids": [mid], "action": "keep"}).json()
    assert not r["done"] and "Only members can keep" in r["problems"][0]["detail"]
    m = vic.get(m).json()
    assert not m["keep"] and not m["shared"]
    assert list(listed(vic)) == ["My workspace"]


def test_every_endpoint_of_the_ai_is_for_members(entra, monkeypatch):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")
    monkeypatch.setattr(entra, "ai_base_url", "http://localhost:1/v1")
    assert ann.get(f"{API}/ai").json() == {"available": True}
    assert vic.get(f"{API}/ai").json() == {"available": False}
    from app.api.v1.ai import router

    asked = [r.path for r in router.routes if isinstance(r, APIRoute) and "POST" in r.methods]
    assert len(asked) == 3
    for path in asked:
        url = API + path.replace("{measurement_id}", "x")
        assert vic.post(url, json={"text": "a", "signals": [], "part": "ego"}).status_code == 403


def test_a_visitor_takes_part_in_the_workspace_of_a_member(samples, entra, monkeypatch):  # noqa: F811
    (vic, vic_name), (ann, _) = visitor(), person("Ann")
    project = create(ann)
    share(ann, project, vic_name, can_edit=True)
    monkeypatch.setattr(entra, "visitor_quota_bytes", 10)
    m = add(vic, samples, project)  # counts for Ann
    assert ann.get(m).json()["uploaded_by"] == "Vic"
    assert vic.patch(m, json={"keep": True}).status_code == 403
    assert ann.patch(m, json={"keep": True}).status_code == 200
    assert vic.patch(m, json={"keep": True}).status_code == 200, "nothing changes"


# ---------------------------------------------------------------- becoming a member


def test_an_administrator_agrees(root):  # noqa: F811
    vic, _ = visitor()
    assert vic.get(MINE).json() == {
        "role": "visitor", "visitor_bytes": 5e9, "member_bytes": 50e9, "admin_bytes": 100e9,
        "visitor_signals": 10, "request": None,
    }  # fmt: skip
    assert ask(vic, "  ").status_code == 400
    r = ask(vic, " Brake tests ")
    assert r.status_code == 201 and r.json()["request"]["state"] == "waiting"
    assert ask(vic).status_code == 409, "only one at a time"

    x = waiting(root, vic)
    assert x["reason"] == "Brake tests" and x["name"] == "Vic" and x["before"] is None
    assert answer(root, x, True).status_code == 204
    assert role(vic) == "member" and create(vic), "without signing in again"
    mine = vic.get(MINE).json()
    assert mine["role"] == "member"
    assert mine["request"]["state"] == "approved" and mine["request"]["unseen"]
    assert vic.put(f"{MINE}/seen").status_code == 204
    assert not vic.get(MINE).json()["request"]["unseen"]

    assert waiting(root, vic) is None
    assert ask(vic).status_code == 409, "a member already"
    r = answer(root, x, False)
    assert r.status_code == 409 and role(vic) == "member", "an answer is final"
    log = root.get(f"{ADMIN}/role-changes").json()[0]
    assert (log["name"], log["before"], log["after"], log["by"]) == (
        "Vic", "visitor", "member", "Root",
    )  # fmt: skip


def test_an_administrator_declines_and_the_next_one_sees_it(root):  # noqa: F811
    vic, _ = visitor()
    ask(vic)
    assert answer(root, waiting(root, vic), False, " Ask your team lead ").status_code == 204
    mine = vic.get(MINE).json()
    assert mine["role"] == "visitor" and mine["request"]["answer"] == "Ask your team lead"
    assert mine["request"]["state"] == "declined" and mine["request"]["unseen"]
    assert ask(vic, "My lead agrees").status_code == 201
    before = waiting(root, vic)["before"]
    assert before["state"] == "declined" and before["answer"] == "Ask your team lead"
    assert before["by"] == "Root"


def test_withdrawing(root):  # noqa: F811
    vic, _ = visitor()
    assert vic.delete(MINE).status_code == 409
    ask(vic)
    x = waiting(root, vic)
    assert vic.delete(MINE).json()["request"] is None
    assert waiting(root, vic) is None
    r = answer(root, x, True)
    assert r.status_code == 409 and role(vic) == "visitor"
    assert ask(vic).status_code == 201


def test_only_one_answer_counts(root):  # noqa: F811
    vic, _ = visitor()
    ask(vic)
    x = waiting(root, vic)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda yes: answer(root, x, yes).status_code, [True, False] * 2))
    assert sorted(codes) == [204, 409, 409, 409]
    state = vic.get(MINE).json()
    agreed = state["request"]["state"] == "approved"
    assert state["role"] == ("member" if agreed else "visitor")


def test_only_one_request_at_the_same_moment(entra):  # noqa: F811
    vic, _ = visitor()
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: ask(vic), range(4)))
    assert codes == [201, 409, 409, 409]


def test_nobody_answers_the_own_request(root):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")
    ask(vic)
    x = waiting(root, vic)
    for b in (vic, ann):
        assert answer(b, x, True).status_code == 403
        assert b.get(f"{ADMIN}/membership").status_code == 403
        assert give(b, me(vic), "member").status_code == 403
    assert role(vic) == "visitor"


def test_giving_the_role_by_hand_answers_the_request(root):  # noqa: F811
    vic, _ = visitor()
    ask(vic)
    assert give(root, me(vic), "member").status_code == 204
    assert waiting(root, vic) is None
    assert vic.get(MINE).json()["request"]["state"] == "approved"


def test_an_administrator_by_the_settings_does_not_wait(root, entra, monkeypatch):  # noqa: F811
    vic, name = visitor()
    ask(vic)
    monkeypatch.setattr(entra, "admins", [*entra.admins, name])
    assert waiting(root, vic) is None and role(vic) == "admin"


# ---------------------------------------------------------------- taking the role away


def test_nothing_is_lost_without_the_membership(root, samples, entra, monkeypatch):  # noqa: F811
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    m = add(ann, samples, project)
    share(ann, project, bob_name, can_edit=True)
    ann.put(f"{WS}/{project}/link", json={"access": "view"})
    ann.patch(m, json={"keep": True, "shared": True})
    assert give(root, me(ann), "visitor").status_code == 204
    monkeypatch.setattr(entra, "visitor_quota_bytes", 10)

    # All of it still works, also above the limit
    assert ann.post(f"{m}/open").status_code == 200 and ann.get(f"{m}/original").status_code == 200
    assert "Project" in listed(ann) and bob.get(m).status_code == 200
    x = ann.get(m).json()
    assert x["keep"] and x["shared"]
    # but there is nothing new,
    body = {"filename": "b.asc", "size_bytes": 5, "workspace_id": project}
    assert ann.post(UPLOADS, json=body).status_code == 413
    assert bob.post(UPLOADS, json=body).status_code == 413, "it counts for Ann"
    assert ann.post(WS, json={"name": "More"}).status_code == 403
    assert ann.patch(m, json={"keep": True, "shared": True}).status_code == 200, "as it is already"
    # and less is always possible.
    assert ann.put(f"{WS}/{project}/link", json={"access": "off"}).status_code == 200
    assert ann.delete(f"{WS}/{project}/members/{me(bob)}").status_code == 204
    assert not ann.patch(m, json={"keep": False, "shared": False}).json()["keep"]
    assert ann.delete(f"{WS}/{project}").status_code == 202
    assert bob.get(m).status_code == 404


def test_a_visitor_does_not_become_the_owner_of_more(root):  # noqa: F811
    (ann, _), (vic, vic_name) = person("Ann"), visitor()
    project = create(ann)
    url = f"{ADMIN}/workspaces/{project}/owner"
    r = root.put(url, json={"username": vic_name})
    assert r.status_code == 409 and "visitor" in r.json()["detail"]
    give(root, me(vic), "member")
    assert root.put(url, json={"username": vic_name}).status_code == 200
    with session_scope() as s:
        assert s.get(Workspace, project).owner_id == me(vic)


def test_requests_go_with_the_person(entra):  # noqa: F811
    vic, _ = visitor()
    ask(vic)
    user = me(vic)
    with session_scope() as s:
        s.delete(s.get(Workspace, user))
        s.flush()
        s.delete(s.get(User, user))
        s.flush()
        assert not s.query(MembershipRequest).filter_by(user_id=user).count()
        s.rollback()


# ---------------------------------------------------------------- signals at once


def test_a_visitor_asks_for_a_few_signals_at_once(samples, entra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(entra, "visitor_signals", 2)
    (vic, _), (ann, _) = visitor(), person("Ann")
    assert vic.get(f"{API}/auth/me").json()["user"]["signals"] == 2
    assert ann.get(f"{API}/auth/me").json()["user"]["signals"] is None
    for b, most in ((vic, 2), (ann, 3)):
        m = add(b, samples)
        ids = [str(i) for i in range(3)]
        for path, more in (
            ("signals/query", {}),
            ("statistics", {"start_ns": 0, "end_ns": 1}),
            ("signals/table", {"rows_of": "0"}),
            ("export", {"format": "csv", "start_ns": 0, "end_ns": 1}),
        ):
            for count in (2, 3):
                r = b.post(f"{m}/{path}", json={"signal_ids": ids[:count], **more})
                if count > most:
                    assert r.status_code == 403 and "Visitors can use 2 signals" in r.text, path
                else:  # there are no such signals, but the number was fine
                    assert r.status_code not in (403, 405, 422), (path, r.text)
        # The same one twice is one.
        r = b.post(f"{m}/signals/query", json={"signal_ids": ["1", "2", "2"]})
        assert r.status_code != 403
