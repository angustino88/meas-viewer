"""Teams: joining, creating, managing and closing them, proxies, their workspaces and storage."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from conftest import API, give_team
from fastapi.routing import APIRoute
from test_admin import ADMIN, give, report, role, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import WS, add, create, listed, me, person, share

from app.core.days import today
from app.core.db import session_scope
from app.domain.models import Team, TeamMember, TeamRequest, TeamRole, User, Workspace
from app.services import roles
from app.services.errors import ServiceError
from app.services.roles import Feature

pytestmark = pytest.mark.usefixtures("entra")
TEAMS = f"{API}/teams"
UPLOADS = f"{API}/measurements/uploads"


def visitor(name="Vic"):
    return person(name, role=None)


def team_of(b):
    return b.get(f"{TEAMS}/mine").json()["team"]["id"]


def state(b):
    return b.get(f"{TEAMS}/mine").json()


def shown(b, team):
    r = b.get(f"{TEAMS}/{team}")
    assert r.status_code == 200, r.text
    return r.json()


def member(name, team, role=TeamRole.MEMBER):  # noqa: F811
    """Somebody who is in this team already"""
    b, username = visitor(name)
    with session_scope() as s:
        give_team(s, s.get(User, me(b)), role, team)
    return b, username


def ask(b, team, reason="I look at brake tests"):
    return b.post(f"{TEAMS}/requests/join", json={"team_id": team, "reason": reason})


def ask_new(b, name="Brakes", center="4711", about="Brake tests"):
    body = {"name": name, "cost_center": center, "about": about}
    return b.post(f"{TEAMS}/requests/new", json=body)


def waiting(b, team):
    return shown(b, team)["waiting"]


def answer(b, team, request, approve, text=""):
    body = {"approve": approve, "answer": text}
    return b.put(f"{TEAMS}/{team}/requests/{request['id']}", json=body)


def new_one(root, name):  # noqa: F811
    return next(
        (x for x in root.get(f"{ADMIN}/team-requests").json() if x["team"]["name"] == name), None
    )


def answer_new(root, request, approve, text=""):  # noqa: F811
    body = {"approve": approve, "answer": text}
    return root.put(f"{ADMIN}/team-requests/{request['id']}", json=body)


def proxy(b, team, manager, who, first=0, last=7):
    """Days from today on. None: without an end"""
    last = None if last is None else str(today() + timedelta(days=last))
    body = {"user_id": who, "first_day": str(today() + timedelta(days=first)), "last_day": last}
    return b.put(f"{TEAMS}/{team}/people/{manager}/proxy", json=body)


def set_quota(team, quota):
    with session_scope() as s:
        s.get(Team, team).quota_bytes = quota


# ---------------------------------------------------------------- what people may do


def test_somebody_new_is_a_visitor():
    b, _ = visitor()
    user = b.get(f"{API}/auth/me").json()["user"]
    assert user["role"] == "visitor" and user["features"] == [] and user["team"] is None
    ann, _ = person("Ann")
    user = ann.get(f"{API}/auth/me").json()["user"]
    assert user["features"] == sorted(Feature) and user["role"] == "member"
    assert user["team"]["name"] == "Team Ann"


def test_every_feature_says_what_is_missing():
    nobody = User(username="a", object_id="b", admin=False)
    for feature in Feature:
        with pytest.raises(ServiceError, match="Join a team first"):
            roles.need(nobody, feature)
    nobody.admin = True  # can do everything but create a workspace, which belongs to a team
    assert roles.features_of(nobody) == set(Feature) - {Feature.WORKSPACES}


def test_an_administrator_without_a_team(root, entra, monkeypatch):  # noqa: F811
    b, name = visitor("Boss")
    monkeypatch.setattr(entra, "admins", [*entra.admins, name])
    assert role(b) == "admin"
    r = b.post(WS, json={"name": "Second"})
    assert r.status_code == 403 and "Join a team first" in r.json()["detail"]


def test_without_a_team_people_work_with_their_own_recordings(samples):
    (vic, _), (_, bob_name) = visitor(), person("Bob")
    m, own = add(vic, samples), me(vic)
    assert vic.post(f"{m}/open").status_code == 200
    assert len(vic.get(f"{m}/frames").json()) == 200
    mid = m.rsplit("/", 1)[-1]
    for method, url, body in (
        ("POST", WS, {"name": "Second"}),
        ("PUT", f"{WS}/{own}/members", {"username": bob_name}),
        ("PUT", f"{WS}/{own}/link", {"access": "view"}),
        ("GET", f"{API}/people?q=bob", None),
        ("PATCH", m, {"shared": True}),
        ("PATCH", m, {"keep": True}),
        ("POST", f"{m}/ai/find", {"text": "speed"}),
        ("POST", f"{m}/ai/signals", {"signals": []}),
    ):
        r = vic.request(method, url, json=body)
        detail = r.json()["detail"]
        assert r.status_code == 403 and "Join a team first" in detail, f"{method} {url}"
    r = vic.post(f"{API}/measurements/bulk", json={"ids": [mid], "action": "keep"}).json()
    assert not r["done"] and "Only people in a team can keep" in r["problems"][0]["detail"]
    assert list(listed(vic)) == ["My workspace"]


def test_every_endpoint_of_the_ai_is_for_teams(entra, monkeypatch):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")
    monkeypatch.setattr(entra, "ai_base_url", "http://localhost:1/v1")
    assert ann.get(f"{API}/ai").json()["available"] is True
    assert vic.get(f"{API}/ai").json()["available"] is False
    from app.api.v1.ai import router

    asked = [r.path for r in router.routes if isinstance(r, APIRoute) and "POST" in r.methods]
    assert len(asked) == 6
    for path in asked:
        url = API + path.replace("{measurement_id}", "x")
        body = {"text": "a", "signals": [], "part": "ego"}
        assert vic.post(url, json=body).status_code == 403


def test_somebody_without_a_team_takes_part_in_a_workspace_of_one(samples, entra, monkeypatch):  # noqa: F811
    (vic, vic_name), (ann, _) = visitor(), person("Ann")
    project = create(ann)
    share(ann, project, vic_name, can_edit=True)
    monkeypatch.setattr(entra, "person_quota_bytes", 10)
    m = add(vic, samples, project)  # counts for the team
    assert ann.get(m).json()["uploaded_by"] == "Vic"
    assert vic.patch(m, json={"keep": True}).status_code == 403
    assert ann.patch(m, json={"keep": True}).status_code == 200
    assert vic.patch(m, json={"keep": True}).status_code == 200, "nothing changes"


def test_a_few_signals_at_once_without_a_team(samples, entra, monkeypatch):  # noqa: F811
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
                    assert r.status_code == 403 and "a graph can show 2 signals" in r.text, path
                else:  # there are no such signals, but the number was fine
                    assert r.status_code not in (403, 405, 422), (path, r.text)
        # The same one twice is one.
        r = b.post(f"{m}/signals/query", json={"signal_ids": ["1", "2", "2"]})
        assert r.status_code != 403


# ---------------------------------------------------------------- joining


def test_a_manager_agrees(root):  # noqa: F811
    (vic, _), (ann, _), (bob, _) = visitor(), person("Ann"), person("Bob")
    team = team_of(ann)
    x = next(x for x in vic.get(TEAMS).json() if x["id"] == team)
    assert (x["name"], x["managers"], x["people"]) == ("Team Ann", ["Ann"], 1)
    assert state(vic) == {
        "role": "visitor", "team": None, "person_bytes": 5e9, "team_bytes": 200e9,
        "visitor_signals": 10, "request": None,
    }  # fmt: skip
    assert ask(vic, team, "  ").status_code == 400
    assert ask(vic, "nothing").status_code == 404
    r = ask(vic, team, " Brake tests ")
    assert r.status_code == 201 and r.json()["request"]["state"] == "waiting"
    assert r.json()["request"]["team"] == "Team Ann" and not r.json()["request"]["new"]
    assert ask(vic, team_of(bob)).status_code == 409, "only one at a time"

    (x,) = waiting(ann, team)
    assert x["reason"] == "Brake tests" and x["name"] == "Vic" and x["from_team"] is None
    assert state(ann)["team"]["waiting"] == 1
    assert answer(bob, team, x, True).status_code == 404, "a manager of another team"
    assert answer(vic, team, x, True).status_code == 404 and role(vic) == "visitor"
    assert answer(ann, team, x, True).status_code == 204
    assert role(vic) == "member" and create(vic), "without signing in again"
    mine = state(vic)
    assert mine["team"] == {"id": team, "name": "Team Ann", "role": "member", "waiting": 0}
    assert mine["request"]["state"] == "approved" and mine["request"]["unseen"]
    assert vic.put(f"{TEAMS}/requests/seen").status_code == 204
    assert not state(vic)["request"]["unseen"]
    assert waiting(ann, team) == [] and state(ann)["team"]["waiting"] == 0
    assert ask(vic, team).status_code == 409, "already in it"
    assert answer(ann, team, x, False).status_code == 409 and role(vic) == "member"
    (x,) = shown(ann, team)["answered"]
    assert (x["name"], x["state"], x["by"], x["for_"]) == ("Vic", "approved", "Ann", None)


def test_a_manager_declines():
    (vic, _), (ann, _) = visitor(), person("Ann")
    team = team_of(ann)
    ask(vic, team)
    assert answer(ann, team, waiting(ann, team)[0], False, " Ask Bob ").status_code == 204
    mine = state(vic)
    assert mine["team"] is None and mine["request"]["answer"] == "Ask Bob"
    assert mine["request"]["state"] == "declined" and mine["request"]["decided_by"] == "Ann"
    assert ask(vic, team, "Bob agrees").status_code == 201


def test_withdrawing():
    (vic, _), (ann, _) = visitor(), person("Ann")
    url, team = f"{TEAMS}/requests", team_of(ann)
    assert vic.delete(url).status_code == 409
    ask(vic, team)
    (x,) = waiting(ann, team)
    assert vic.delete(url).json()["request"] is None
    assert waiting(ann, team) == []
    assert answer(ann, team, x, True).status_code == 409 and role(vic) == "visitor"
    assert ask(vic, team).status_code == 201


def test_only_one_answer_counts():
    (vic, _), (ann, _) = visitor(), person("Ann")
    team = team_of(ann)
    ask(vic, team)
    (x,) = waiting(ann, team)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda yes: answer(ann, team, x, yes).status_code, [True, False] * 2))
    assert sorted(codes) == [204, 409, 409, 409]
    mine = state(vic)
    assert (mine["request"]["state"] == "approved") == (mine["team"] is not None)


def test_only_one_request_at_the_same_moment():
    (vic, _), (ann, _) = visitor(), person("Ann")
    team = team_of(ann)
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: ask(vic, team), range(4)))
    assert codes == [201, 409, 409, 409]


def test_joining_another_team_leaves_the_first_one(samples):
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    first, second = team_of(ann), team_of(bob)
    vic, _ = member("Vic", first)
    project = create(vic, "Brakes")
    m = add(vic, samples, project)
    assert ask(ann, second).status_code == 409, "the last manager"
    ask(vic, second)
    (x,) = waiting(bob, second)
    assert x["from_team"] == "Team Ann" and vic.get(m).status_code == 200
    assert answer(bob, second, x, True).status_code == 204
    assert state(vic)["team"]["id"] == second and [
        x["name"] for x in shown(ann, first)["people"]
    ] == ["Ann"]
    # What this person has uploaded stays in the team.
    assert vic.get(m).status_code == 404 and ann.get(m).status_code == 200
    assert "Brakes" not in listed(vic) and listed(ann)["Brakes"]["role"] == "owner"
    with session_scope() as s:
        rows = s.query(TeamMember).filter_by(user_id=me(vic)).order_by(TeamMember.since)
        assert [(x.team_id, x.until is None) for x in rows] == [(first, False), (second, True)]


# ---------------------------------------------------------------- creating


def test_an_administrator_agrees_to_a_new_team(root):  # noqa: F811
    vic, _ = visitor()
    assert ask_new(vic, name=" ").status_code == ask_new(vic, center=" ").status_code == 400
    body = {"name": "No center"}
    assert vic.post(f"{TEAMS}/requests/new", json=body).status_code == 422
    r = ask_new(vic, " Brake  lab ", " 4711 ")
    assert r.status_code == 201 and r.json()["request"]["new"]
    assert r.json()["request"]["team"] == "Brake lab" and r.json()["team"] is None
    x = new_one(root, "Brake lab")
    assert x["team"]["cost_center"] == "4711" and x["name"] == "Vic"
    assert answer_new(vic, x, True).status_code == 403
    assert answer_new(root, x, True).status_code == 204
    mine = state(vic)
    assert mine["team"]["role"] == "manager" and mine["request"]["state"] == "approved"
    team = shown(vic, mine["team"]["id"])
    assert (team["cost_center"], team["about"]) == ("4711", "Brake tests")
    assert team["quota_bytes"] == 200e9 and team["manages"]
    assert new_one(root, "Brake lab") is None
    assert ask_new(vic, "Another").status_code == 409, "one at a time"
    other, _ = visitor("Otto")
    r = ask_new(other, "brake LAB")
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    assert answer_new(root, x, False).status_code == 409


def test_a_declined_team_does_not_exist(root):  # noqa: F811
    vic, _ = visitor()
    ask_new(vic, "Fun")
    answer_new(root, new_one(root, "Fun"), False, "Which project?")
    mine = state(vic)
    assert mine["team"] is None and mine["request"]["answer"] == "Which project?"
    assert "Fun" not in {x["name"] for x in vic.get(TEAMS).json()}


def test_two_want_the_same_name(root):  # noqa: F811
    (vic, _), (otto, _) = visitor(), visitor("Otto")
    assert ask_new(vic, "Axles").status_code == ask_new(otto, "Axles").status_code == 201
    first = new_one(root, "Axles")
    assert answer_new(root, first, True).status_code == 204
    second = new_one(root, "Axles")
    r = answer_new(root, second, True)
    assert r.status_code == 409 and new_one(root, "Axles") == second, "still to answer"


def test_an_administrator_creates_a_team_at_once(entra, monkeypatch):  # noqa: F811
    boss, name = visitor("Boss")
    monkeypatch.setattr(entra, "admins", [name])
    mine = ask_new(boss, "Tool makers").json()
    assert mine["team"]["role"] == "manager" and not mine["request"]["unseen"]
    assert create(boss)


# ---------------------------------------------------------------- managing


def test_what_each_can_do_in_a_team(root):  # noqa: F811
    (ann, _), (eve, _) = person("Ann"), person("Eve")
    team = team_of(ann)
    (vic, vic_name) = member("Vic", team)
    url, days = f"{TEAMS}/{team}", {"first_day": str(today())}
    managing = [
        ("PUT", url, {"name": "X", "cost_center": "1"}),
        ("DELETE", url, None),
        ("POST", f"{url}/people", {"username": vic_name}),
        ("PUT", f"{url}/people/{me(vic)}/role", {"role": "manager"}),
        ("DELETE", f"{url}/people/{me(ann)}", None),
        ("PUT", f"{url}/people/{me(ann)}/proxy", {"user_id": me(vic), **days}),
        ("DELETE", f"{url}/people/{me(ann)}/proxy", None),
        ("PUT", f"{url}/requests/x", {"approve": True}),
    ]
    for method, address, body in managing:
        assert vic.request(method, address, json=body).status_code == 403, (method, address)
        assert eve.request(method, address, json=body).status_code == 404, (method, address)
    assert eve.get(url).status_code == 404
    seen = shown(vic, team)
    assert seen["cost_center"] is None and not seen["manages"] and not seen["answers"]
    assert seen["changes"] == seen["waiting"] == seen["answered"] == []
    assert {x["last_login_at"] for x in seen["people"]} == {None}
    assert shown(root, team)["manages"] and shown(root, team)["cost_center"] == "4711"


def test_name_and_cost_center_can_be_changed(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    team, url = team_of(ann), f"{TEAMS}/{team_of(ann)}"
    with session_scope() as s:
        s.get(Team, team_of(bob)).name = "Bob only"

    def change(**values):
        return ann.put(url, json={"name": "Brakes A", "cost_center": "4711", **values})

    assert change(name="bob ONLY").status_code == 409
    assert change(name=" ").status_code == change(cost_center=" ").status_code == 400
    assert change().status_code == 204 == change(cost_center="4812", about="New").status_code
    assert change(cost_center="4812", about="New").status_code == 204, "nothing changes"
    x = shown(ann, team)
    assert (x["name"], x["cost_center"], x["about"]) == ("Brakes A", "4812", "New")
    assert [(y["what"], y["before"], y["after"], y["by"]) for y in x["changes"]] == [
        ("cost_center", "4711", "4812", "Ann"), ("name", "Team Ann", "Brakes A", "Ann"),
    ]  # fmt: skip


def test_adding_and_removing_people():
    (ann, ann_name), (bob, bob_name), (vic, vic_name) = person("Ann"), person("Bob"), visitor()
    team, url = team_of(ann), f"{TEAMS}/{team_of(ann)}/people"
    assert ann.post(url, json={"username": "who@example.com"}).status_code == 404
    assert ann.post(url, json={"username": ann_name}).status_code == 409
    r = ann.post(url, json={"username": bob_name})
    assert r.status_code == 409 and "is a member of Team Bob" in r.json()["detail"]
    ask(vic, team_of(bob))
    assert ann.post(url, json={"username": vic_name.upper()}).status_code == 204
    assert state(vic)["team"]["id"] == team
    assert waiting(bob, team_of(bob)) == [], "the question is over"
    assert [x["name"] for x in shown(vic, team)["people"]] == ["Ann", "Vic"]
    assert ann.delete(f"{url}/{me(vic)}").status_code == 204
    assert ann.delete(f"{url}/{me(vic)}").status_code == 404
    assert state(vic)["team"] is None and vic.get(f"{TEAMS}/{team}").status_code == 404


def test_adding_somebody_answers_the_question():
    (ann, _), (vic, vic_name) = person("Ann"), visitor()
    team = team_of(ann)
    ask(vic, team)
    ann.post(f"{TEAMS}/{team}/people", json={"username": vic_name})
    assert waiting(ann, team) == [] and state(vic)["request"]["state"] == "approved"


def test_there_is_always_a_manager():
    ann, _ = person("Ann")
    team = team_of(ann)
    vic, _ = member("Vic", team)
    url = f"{TEAMS}/{team}/people"
    for r in (
        ann.delete(f"{url}/{me(ann)}"),
        ann.put(f"{url}/{me(ann)}/role", json={"role": "member"}),
    ):
        assert r.status_code == 409 and "last manager" in r.json()["detail"]
    assert ann.put(f"{url}/{me(vic)}/role", json={"role": "manager"}).status_code == 204
    with ThreadPoolExecutor(2) as pool:  # both leave at the same moment
        codes = pool.map(lambda b: b.delete(f"{url}/{me(b)}").status_code, (ann, vic))
        assert sorted(codes) == [204, 409]
    with session_scope() as s:
        rows = s.query(TeamMember).filter_by(team_id=team, until=None, role="manager")
        assert rows.count() == 1


def test_a_manager_who_cannot_sign_in_does_not_count():
    ann, _ = person("Ann")
    team = team_of(ann)
    gone, _ = member("Gone", team, TeamRole.MANAGER)
    with session_scope() as s:
        s.get(User, me(gone)).active = False
    assert ann.delete(f"{TEAMS}/{team}/people/{me(ann)}").status_code == 409


def test_closing_a_team(samples):
    (ann, _), (eve, _) = person("Ann"), visitor("Eve")
    team, project = team_of(ann), create(ann)
    vic, _ = member("Vic", team)
    ask(eve, team)
    url = f"{TEAMS}/{team}"
    r = ann.delete(url)
    assert r.status_code == 409 and "still has 1 workspace." in r.json()["detail"]
    ann.delete(f"{WS}/{project}")
    assert ann.delete(url).status_code == 204
    assert role(ann) == role(vic) == "visitor"
    assert state(eve)["request"]["state"] == "declined"
    assert team not in {x["id"] for x in eve.get(TEAMS).json()}
    assert ask(eve, team).status_code == 404 and ann.get(url).status_code == 404
    with session_scope() as s:
        assert s.get(Team, team).cost_center == "4711", "what was, stays"


# ---------------------------------------------------------------- proxies


def test_a_proxy_answers_for_the_manager():
    (ann, _), (eve, _), (otto, _) = person("Ann"), visitor("Eve"), visitor("Otto")
    team = team_of(ann)
    (vic, _), (kim, _) = member("Vic", team), member("Kim", team, TeamRole.MANAGER)
    assert proxy(ann, team, me(ann), me(kim)).status_code == 409, "can answer already"
    assert proxy(ann, team, me(vic), me(vic)).status_code == 409, "only a manager has one"
    assert proxy(ann, team, me(ann), me(eve)).status_code == 404, "not in the team"
    assert proxy(ann, team, me(ann), me(vic), first=3, last=2).status_code == 400
    assert proxy(ann, team, me(ann), me(vic), first=-3, last=-1).status_code == 400
    assert proxy(ann, team, me(ann), me(vic)).status_code == 204
    x = next(x for x in shown(kim, team)["people"] if x["name"] == "Ann")["proxy"]
    assert x["name"] == "Vic" and x["first_day"] == str(today())

    ask(eve, team)
    seen = shown(vic, team)
    assert seen["answers"] and not seen["manages"] and seen["proxy_for"] == ["Ann"]
    assert seen["cost_center"] is None, "only answers"
    assert state(vic)["team"]["waiting"] == 1
    assert answer(vic, team, seen["waiting"][0], True).status_code == 204
    assert state(eve)["team"]["id"] == team
    (x,) = shown(ann, team)["answered"]
    assert (x["by"], x["for_"]) == ("Vic", "Ann")
    r = vic.delete(f"{TEAMS}/{team}/people/{me(eve)}")
    assert r.status_code == 403, "nothing else"

    ask(otto, team)
    assert kim.delete(f"{TEAMS}/{team}/people/{me(ann)}/proxy").status_code == 204
    assert kim.delete(f"{TEAMS}/{team}/people/{me(ann)}/proxy").status_code == 404
    assert answer(vic, team, waiting(ann, team)[0], True).status_code == 403


def test_a_proxy_counts_from_the_first_day_to_the_last_one(monkeypatch):
    (ann, _), (eve, _) = person("Ann"), visitor("Eve")
    team = team_of(ann)
    vic, _ = member("Vic", team)
    ask(eve, team)
    proxy(ann, team, me(ann), me(vic), first=1, last=3)
    now = today()
    for day, answers in ((0, False), (1, True), (3, True), (4, False)):
        monkeypatch.setattr("app.services.teams.today", lambda day=day: now + timedelta(days=day))
        assert shown(vic, team)["answers"] is answers, day
    monkeypatch.undo()


def test_a_proxy_ends_with_the_team_or_the_role():
    ann, _ = person("Ann")
    team = team_of(ann)
    (vic, _), (kim, _) = member("Vic", team), member("Kim", team, TeamRole.MANAGER)
    url = f"{TEAMS}/{team}/people"

    def count():
        return sum(x["proxy"] is not None for x in shown(ann, team)["people"])

    for end in (
        lambda: kim.put(f"{url}/{me(vic)}/role", json={"role": "manager"}),
        lambda: kim.put(f"{url}/{me(kim)}/role", json={"role": "member"}),
    ):
        proxy(ann, team, me(kim), me(vic), last=None)
        assert count() == 1
        assert end().status_code == 204 and count() == 0
        ann.put(f"{url}/{me(vic)}/role", json={"role": "member"})
    proxy(ann, team, me(ann), me(vic), last=None)
    assert vic.delete(f"{url}/{me(vic)}").status_code == 204 and count() == 0


# ---------------------------------------------------------------- their workspaces


def test_who_can_open_a_workspace_of_the_team(samples):
    ann, _ = person("Ann")
    team = team_of(ann)
    (vic, _), (kim, kim_name) = member("Vic", team), member("Kim", team)
    project = create(vic, "Brakes")
    m = add(vic, samples, project)
    w = listed(vic)["Brakes"]
    assert (w["owner"], w["team_id"], w["team_access"], w["role"]) == (
        "Team Ann",
        team,
        "none",
        "owner",
    )
    assert listed(ann)["Brakes"]["role"] == "owner", "managers see all"
    assert "Brakes" not in listed(kim) and kim.get(m).status_code == 404

    def access(b, value):
        return b.put(f"{WS}/{project}/team-access", json={"access": value})

    assert access(kim, "edit").status_code == 404
    assert access(vic, "view").json()["team_access"] == "view"
    assert listed(kim)["Brakes"]["role"] == "view" and not kim.get(m).json()["mine"]
    assert access(kim, "edit").status_code == 403
    share(vic, project, kim_name, can_edit=True)
    assert listed(kim)["Brakes"]["role"] == "edit", "the better one counts"
    access(vic, "edit")
    share(vic, project, kim_name, can_edit=False)
    assert listed(kim)["Brakes"]["role"] == "edit" and kim.get(m).json()["mine"]
    assert kim.delete(f"{WS}/{project}").status_code == 403
    access(vic, "none")
    assert listed(kim)["Brakes"]["role"] == "view", "as chosen"
    r = vic.put(f"{WS}/{project}/members", json={"username": kim_name, "can_edit": True})
    assert r.status_code == 200
    assert ann.get(f"{API}/measurements").json()[0]["workspace_id"] == project


def test_creating_one_for_the_whole_team():
    ann, _ = person("Ann")
    kim, _ = member("Kim", team_of(ann))
    r = kim.post(WS, json={"name": "All", "team_access": "edit"})
    assert r.status_code == 201 and listed(ann)["All"]["team_access"] == "edit"
    assert ann.post(WS, json={"name": "ALL"}).status_code == 409, "a name is there once in a team"


def test_my_workspace_is_only_for_one_person(root, samples):  # noqa: F811
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    own = me(ann)
    for url, body in (
        (f"{WS}/{own}/members", {"username": bob_name}),
        (f"{WS}/{own}/link", {"access": "view"}),
        (f"{WS}/{own}/team-access", {"access": "view"}),
    ):
        r = ann.put(url, json=body)
        assert r.status_code == 409 and "My workspace is private" in r.json()["detail"]
    kim, _ = member("Kim", team_of(ann), TeamRole.MANAGER)
    assert kim.get(f"{WS}/{own}/members").status_code == 404, "not even for a manager"
    # One recording can be shared with everyone, as before.
    m = add(ann, samples)
    assert ann.patch(m, json={"shared": True}).status_code == 200
    assert bob.get(m).status_code == 200


def test_what_somebody_created_is_managed_by_the_team_later():
    ann, _ = person("Ann")
    team = team_of(ann)
    vic, _ = member("Vic", team)
    project = create(vic)
    vic.delete(f"{TEAMS}/{team}/people/{me(vic)}")
    assert vic.get(f"{WS}/{project}/members").status_code == 404
    vic.post(f"{API}/access-requests", json={"workspace_id": project})
    (x,) = ann.get(f"{API}/access-requests").json()
    assert x["name"] == "Vic" and x["workspace"] == "Project"
    # Whoever is back is the creator again.
    with session_scope() as s:
        give_team(s, s.get(User, me(vic)), TeamRole.MEMBER, team)
    assert listed(vic)["Project"]["role"] == "owner"


def test_the_trash_of_a_team(samples):
    ann, _ = person("Ann")
    team = team_of(ann)
    (vic, _), (kim, _) = member("Vic", team), member("Kim", team)
    project = create(vic)
    vic.put(f"{WS}/{project}/team-access", json={"access": "edit"})
    vic.delete(f"{WS}/{project}")

    def trash(b):
        return [x["id"] for x in b.get(f"{API}/trash").json()["workspaces"]]

    assert trash(ann) == trash(vic) == [project] and trash(kim) == []
    assert kim.post(f"{API}/trash/workspaces/{project}/restore").status_code == 404
    assert ann.post(f"{API}/trash/workspaces/{project}/restore").status_code == 204
    assert "Project" in listed(kim)


def test_nothing_is_lost_without_the_team(samples, entra, monkeypatch):  # noqa: F811
    ann, _ = person("Ann")
    team = team_of(ann)
    vic, _ = member("Vic", team)
    m = add(vic, samples)
    vic.patch(m, json={"keep": True, "shared": True})
    assert ann.delete(f"{TEAMS}/{team}/people/{me(vic)}").status_code == 204
    monkeypatch.setattr(entra, "person_quota_bytes", 10)
    # All of it still works, also above the limit
    assert vic.post(f"{m}/open").status_code == 200 and vic.get(f"{m}/original").status_code == 200
    x = vic.get(m).json()
    assert x["keep"] and x["shared"]
    # but there is nothing new,
    assert vic.post(UPLOADS, json={"filename": "b.asc", "size_bytes": 5}).status_code == 413
    assert vic.patch(m, json={"keep": True, "shared": True}).status_code == 200, "as it is already"
    # and less is always possible.
    assert not vic.patch(m, json={"keep": False, "shared": False}).json()["keep"]


# ---------------------------------------------------------------- storage


def test_the_limits_of_storage(root, entra, monkeypatch):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")
    usage = vic.get(f"{API}/storage/usage").json()
    assert usage["quota_bytes"] == 5e9 and usage["team"] is None
    r = vic.post(UPLOADS, json={"filename": "a.asc", "size_bytes": 6_000_000_000})
    assert r.status_code == 413
    assert "your limit of 5 GB for My workspace" in r.json()["detail"]
    assert "A team has more room" in r.json()["detail"]

    team, project = team_of(ann), create(ann)
    assert root.put(f"{ADMIN}/teams/{team}/quota", json={"quota_bytes": 1000}).status_code == 204
    usage = ann.get(f"{API}/storage/usage").json()
    assert usage["team"] == {"id": team, "name": "Team Ann", "used": 0, "quota": 1000}
    body = {"filename": "a.asc", "size_bytes": 1001, "workspace_id": project}
    r = ann.post(UPLOADS, json=body)
    assert r.status_code == 413 and "for Team Ann" in r.json()["detail"]
    assert ann.post(UPLOADS, json={**body, "size_bytes": 600}).status_code == 201
    usage = ann.get(f"{API}/storage/usage").json()
    assert usage["own_bytes"] == 0 and usage["team"]["used"] == 600
    row = next(x for x in report(root)["teams"] if x["id"] == team)
    assert (row["used_bytes"], row["quota_bytes"], row["workspaces"]) == (600, 1000, 1)
    assert row["managers"] == ["Ann"] and row["people"] == 1 and row["cost_center"] == "4711"


@pytest.mark.parametrize("for_team", [True, False])
def test_files_that_come_at_the_same_moment_share_the_limit(entra, monkeypatch, for_team):  # noqa: F811
    ann, _ = person("Ann")
    monkeypatch.setattr(entra, "person_quota_bytes", 2500)
    set_quota(team_of(ann), 2500)
    space = create(ann) if for_team else None

    def start(i):
        body = {"filename": f"{i}.asc", "size_bytes": 1000, "workspace_id": space}
        return ann.post(UPLOADS, json=body).status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(start, range(6))) == [201, 201, 413, 413, 413, 413]


def test_requests_go_with_the_person():
    (vic, _), (ann, _) = visitor(), person("Ann")
    ask(vic, team_of(ann))
    user = me(vic)
    with session_scope() as s:
        s.delete(s.get(Workspace, user))
        s.flush()
        s.delete(s.get(User, user))
        s.flush()
        assert not s.query(TeamRequest).filter_by(user_id=user).count()
        s.rollback()


def test_only_an_administrator_gives_storage():
    ann, _ = person("Ann")
    url = f"{ADMIN}/teams/{team_of(ann)}/quota"
    assert ann.put(url, json={"quota_bytes": 10**15}).status_code == 403
    assert give(ann, me(ann), True).status_code == 403
