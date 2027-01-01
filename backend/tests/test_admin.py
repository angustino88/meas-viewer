"""Roles in the whole system, and the report for administrators."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from conftest import API, upload_ready, wait_for
from sqlalchemy import delete, select
from test_auth import entra, sign_in  # noqa: F401
from test_trash import bulk
from test_workspaces import WS, add, create, dbc, listed, me, person, share

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    AiUsageDay,
    FileTime,
    Job,
    JobState,
    UsageDay,
    User,
    Workspace,
    utcnow,
)
from app.llm import ai_usage
from app.main import app
from app.services import maintenance, usage, workspaces
from app.services.uploads import _seconds

pytestmark = pytest.mark.usefixtures("entra")
ADMIN = f"{API}/admin"


@pytest.fixture
def root(entra, monkeypatch):  # noqa: F811
    """An administrator by the settings of the server"""
    b, name = person("Root")
    monkeypatch.setattr(entra, "admins", [name.upper()])
    return b


def role(b):
    return b.get(f"{API}/auth/me").json()["user"]["role"]


def give(b, user, value):
    return b.put(f"{ADMIN}/people/{user}/role", json={"role": value})


def report(b, **params):
    r = b.get(f"{ADMIN}/report", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def row(b, workspace, **params):
    return next(w for w in report(b, **params)["workspaces"] if w["id"] == workspace)


def finished(url):
    """No job of this recording is waiting or running."""
    with session_scope() as s:
        jobs = select(Job.id).where(Job.measurement_id == url.rsplit("/", 1)[-1])
        return not s.scalar(jobs.where(Job.state.in_([JobState.QUEUED, JobState.RUNNING])))


def test_nothing_here_is_for_users(root):
    ann, _ = person("Ann")
    assert role(ann) == "member" and role(root) == "admin"
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods if path.startswith(ADMIN) else ():
            assert ann.request(method, path, json={}).status_code == 403, f"{method} {path}"
            checked += 1
    assert checked >= 3


def test_an_administrator_gives_roles(root, entra, monkeypatch):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    assert give(root, me(ann), "admin").status_code == 204
    assert role(ann) == "admin", "without signing in again"
    assert give(ann, me(bob), "boss").status_code == 422
    assert give(ann, "nobody", "admin").status_code == 404
    r = give(ann, me(root), "member")
    assert r.status_code == 409 and "settings of the server" in r.json()["detail"]
    people = {x["id"]: x for x in report(ann)["people"]}
    assert people[me(root)]["fixed"] and not people[me(ann)]["fixed"]
    assert people[me(bob)]["role"] == "member"

    # The last one stays
    monkeypatch.setattr(entra, "admins", [])
    with session_scope() as s:
        s.query(User).filter(User.id != me(ann)).update({"role": "member"})
    assert role(root) == "member" and root.get(f"{ADMIN}/report").status_code == 403
    r = give(ann, me(ann), "member")
    assert r.status_code == 409 and "at least one" in r.json()["detail"]
    give(ann, me(bob), "admin")
    assert give(ann, me(ann), "member").status_code == 204
    assert ann.get(f"{ADMIN}/report").status_code == 403


def test_several_people_get_a_role(root, entra, monkeypatch):  # noqa: F811
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")

    def give_all(value, *who):
        body = {"ids": [me(x) if x is not None else "nobody" for x in who], "role": value}
        return root.put(f"{ADMIN}/people/roles", json=body)

    assert give_all("visitor", ann, bob).status_code == 204
    assert role(ann) == role(bob) == "visitor"
    for refused, *people in ((404, None), (409, root)):
        assert give_all("member", ann, *people).status_code == refused
        assert role(ann) == "visitor", "all or nobody"
    assert give_all("admin", ann).status_code == 422
    monkeypatch.setattr(entra, "admins", [*entra.admins, bob_name])
    r = give_all("member", ann, bob)
    assert r.status_code == 409 and "Bob" in r.json()["detail"] and role(ann) == "visitor"
    assert give_all("member", ann).status_code == 204 and role(ann) == "member"
    changed = root.get(f"{ADMIN}/role-changes").json()
    assert (changed[0]["name"], changed[0]["after"]) == ("Ann", "member")


def test_the_object_id_works_too(entra, monkeypatch):  # noqa: F811
    ann, _ = person("Ann")
    with session_scope() as s:
        monkeypatch.setattr(entra, "admins", ["", s.get(User, me(ann)).object_id])
    assert role(ann) == "admin"
    assert role(sign_in("No name", preferred_username=None)) == "member", "an empty name is nobody"


def test_an_administrator_can_do_everything_in_every_workspace(root, samples):
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    m = add(ann, samples, project)
    mid = m.rsplit("/", 1)[-1]

    def used():
        with session_scope() as s:
            return s.get(Workspace, project).last_used_at

    before = used()
    # Lists have it only on request, because there can be very many.
    also = {"also": project}

    def recordings(b, **params):
        return {x["id"]: x for x in b.get(f"{API}/measurements", params=params).json()}

    assert "Project" not in listed(root) and mid not in recordings(root)
    (w,) = [w for w in root.get(WS, params=also).json() if w["id"] == project]
    assert w["role"] == "owner" and not w["mine"] and w["owner"] == "Ann"
    x = recordings(root, **also)[mid]
    assert x["mine"] and x["workspace_id"] == project
    assert listed(ann)["Project"]["mine"]
    # Nobody else gets more with it.
    assert mid not in recordings(bob, **also)
    assert project not in [w["id"] for w in bob.get(WS, params=also).json()]
    assert bob.get(m).status_code == 404

    assert root.post(f"{m}/open").status_code == 200
    assert used() == before, "looking after it is not using it"
    ann.post(f"{m}/open")
    assert used() > before
    dbc(root, samples, project)
    display = {"name": "D", "content": {}}
    d = root.put(f"{API}/displays", json=display, params={"workspace": project}).json()["id"]
    r = root.put(f"{API}/displays/{d}/standard", json={"standard": True})
    assert r.status_code < 300, r.text
    assert root.patch(f"{WS}/{project}", json={"name": "My workspace"}).status_code == 409
    assert root.patch(f"{WS}/{project}", json={"name": "Axle"}).status_code == 200
    share(root, project, bob_name)
    assert bob.get(m).status_code == 200

    root.delete(m)
    assert mid in [x["id"] for x in root.get(f"{API}/trash", params=also).json()["recordings"]]
    assert mid not in [x["id"] for x in root.get(f"{API}/trash").json()["recordings"]]
    assert bulk(root, "restore", m)["done"]

    assert root.delete(f"{WS}/{project}").status_code == 202
    assert row(root, project)["trashed_at"] and root.get(m).status_code == 404
    assert root.get(f"{API}/trash").json()["workspaces"] == [], "it is not an own one"
    assert bob.post(f"{API}/trash/workspaces/{project}/restore").status_code == 404
    assert root.post(f"{API}/trash/workspaces/{project}/restore").status_code == 204
    assert ann.get(m).status_code == 200


def found(b, q=""):
    r = b.get(f"{ADMIN}/workspaces", params={"q": q})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["workspaces"]}


def test_an_administrator_finds_the_databases_of_others(root, samples):
    (ann, ann_name), (bob, _) = person("Ann Keller"), person("Bob")
    project, empty = create(ann, "Brakes 100%"), create(ann, "Empty")
    dbc(ann, samples, project)
    # They are in the library of their workspace, and not in the one of the administrator.
    assert root.get(f"{API}/databases").json() == []
    (file,) = root.get(f"{API}/databases", params={"workspace": project}).json()
    assert root.get(f"{API}/databases/{file['id']}/messages").status_code == 200
    assert bob.get(f"{API}/databases", params={"workspace": project}).status_code == 404

    # Without a search, those with something in them. The last used ones are first.
    assert next(iter(found(root))) == project
    assert empty not in found(root) and me(ann) not in found(root)
    x = found(root)[project]
    assert (x["name"], x["owner"], x["owner_username"]) == ("Brakes 100%", "Ann Keller", ann_name)
    assert (x["recordings"], x["databases"]) == (0, 1)
    assert set(found(root, ann_name)) == {project, empty, me(ann)}
    assert set(found(root, f"100% {ann_name.upper()}")) == {project}
    assert found(root, f"nothing {ann_name}") == {}
    assert row(root, project)["databases"] == 1 and listed(ann)["Brakes 100%"]["databases"] == 1


def test_what_is_shared_with_an_administrator_is_not_of_others(root, samples):
    ann, ann_name = person("Ann")
    project = create(ann)

    def seen():
        rows = root.get(WS, params={"also": project}).json()
        return next(w for w in rows if w["id"] == project)

    assert seen()["as_admin"] and project in found(root, ann_name)
    share(ann, project, root.get(f"{API}/auth/me").json()["user"]["username"])
    assert not seen()["as_admin"] and seen()["role"] == "owner"
    assert project not in found(root, ann_name)
    assert not any(w["as_admin"] for w in root.get(WS).json()), "also not the examples"
    assert ann.delete(f"{WS}/{project}").status_code == 202
    assert project not in found(root, ann_name)


def test_only_some_workspaces_of_others_are_listed(root, monkeypatch):
    monkeypatch.setattr(workspaces, "MOST_FOUND", 2)
    ann, ann_name = person("Ann")
    create(ann, "One")
    url = f"{ADMIN}/workspaces"
    assert root.get(url, params={"q": ann_name}).json()["more"] is False
    create(ann, "Two")
    r = root.get(url, params={"q": ann_name}).json()
    assert len(r["workspaces"]) == 2 and r["more"] is True


def test_the_owner_can_be_changed(root, samples, entra, monkeypatch):  # noqa: F811
    (ann, ann_name), (bob, bob_name), (cat, cat_name) = map(person, ("Ann", "Bob", "Cat"))
    project = create(ann)
    create(bob)  # has the same name
    m = add(ann, samples, project)
    share(ann, project, bob_name)
    share(ann, project, cat_name)
    url = f"{ADMIN}/workspaces/{project}/owner"
    assert root.put(url, json={"username": "who@example.com"}).status_code == 404
    assert root.put(url, json={"username": ann_name}).status_code == 409
    monkeypatch.setattr(entra, "member_quota_bytes", 1000)
    r = root.put(url, json={"username": bob_name})
    assert r.status_code == 413 and "for Bob" in r.json()["detail"]
    assert row(root, project)["owner"] == "Ann"
    monkeypatch.setattr(entra, "member_quota_bytes", 10**11)

    r = root.put(url, json={"username": bob_name})
    assert r.json() == {"id": project, "name": "Project (2)", "owner": "Bob"}
    assert listed(bob)["Project (2)"]["mine"] and listed(cat)["Project (2)"]["role"] == "view"
    assert listed(ann)["Project (2)"]["role"] == "edit"
    assert ann.get(m).status_code == 200
    assert bob.get(f"{API}/storage/usage").json()["own_bytes"] > 0
    assert ann.get(f"{API}/storage/usage").json()["own_bytes"] == 0


def test_the_first_workspace_is_handed_over_with_its_content(root, samples):
    (ann, _), (bob, bob_name), (_cat, cat_name) = map(person, ("Ann", "Bob", "Cat"))
    m, first = add(ann, samples), me(ann)
    dbc(ann, samples)
    ann.put(f"{API}/displays", json={"name": "D", "content": {}})
    names = {"counters": ["HeartBeat"], "checksums": [], "algorithms": [], "uses": []}
    ann.put(f"{API}/check-names", json=names)
    rule = {**ann.get(f"{API}/checks").json()["bus"], "limit": 5}
    assert ann.put(f"{API}/checks/bus", json=rule).status_code < 300
    for name in (bob_name, cat_name):
        share(ann, first, name)

    r = root.put(f"{ADMIN}/workspaces/{first}/owner", json={"username": bob_name}).json()
    assert r["id"] != first and r["name"] == "My workspace of Ann"
    where = {"workspace": r["id"]}
    for path in ("databases", "displays"):
        assert len(bob.get(f"{API}/{path}", params=where).json()) == 1
        assert ann.get(f"{API}/{path}").json() == []
    assert bob.get(f"{API}/check-names", params=where).json()["counters"] == ["HeartBeat"]
    assert bob.get(f"{API}/checks", params=where).json()["bus"]["limit"] == 5
    assert ann.get(f"{API}/checks").json()["bus"]["limit"] != 5
    assert ann.get(m).json()["workspace_id"] == r["id"]
    spaces = listed(ann)
    assert spaces["My workspace"]["recordings"] == spaces["My workspace"]["members"] == 0
    assert spaces["My workspace of Ann"]["role"] == "edit"
    assert {x["name"] for x in bob.get(f"{WS}/{r['id']}/members").json()} == {"Ann", "Cat"}


def test_the_report_counts(root, samples):
    ann, _ = person("Ann")
    project = create(ann)
    m = add(ann, samples, project)
    wait_for(lambda: ann.get(m).json()["checks"]["state"] == "DONE")
    wait_for(lambda: finished(m))  # the size is only noted after the checks are shown
    w = row(root, project)
    assert w["recordings"] == w["uploads"] == 1
    assert w["owner"] == "Ann" and w["owner_id"] == me(ann)
    r = report(root)
    mine = next(x for x in r["people"] if x["id"] == me(ann))
    assert mine["workspaces"] == 2 and mine["used_bytes"] == w["size_bytes"] > 0
    today = r["history"][-1]
    in_use = [x for x in r["workspaces"] if not x["trashed_at"]]
    assert today["size_bytes"] == sum(x["size_bytes"] for x in in_use)
    assert today["recordings"] == sum(x["recordings"] for x in in_use)
    assert today["uploads"] >= 1

    # The past stays, also after a recording and its workspace are gone.
    day = usage.today()
    with session_scope() as s:
        for ago, n, size in ((10, 4, 500), (40, 7, 900), (500, 1, 1)):
            past = day - timedelta(days=ago)
            s.merge(UsageDay(day=past, workspace_id="gone", uploads=n, size_bytes=size))
        s.merge(UsageDay(day=day - timedelta(days=5), workspace_id=project, uploads=2))
    maintenance.run()
    maintenance.run()  # a second note of the same day
    with session_scope() as s:
        noted = s.get(UsageDay, (day, project))
        assert noted.recordings == 1 and noted.uploads == 1
        assert s.get(UsageDay, (day - timedelta(days=500), "gone")) is None
    known = {x["day"]: x for x in report(root, days=30)["history"]}
    assert known[str(day - timedelta(days=10))]["size_bytes"] == 500
    assert known[str(day - timedelta(days=5))]["size_bytes"] is None, "not noted is not zero"
    assert str(day - timedelta(days=40)) not in known
    assert row(root, project, days=30)["uploads"] == 3
    assert row(root, project, days=1)["uploads"] == 1
    assert len(report(root, days=90)["history"]) == len(known) + 1
    assert report(root)["since"] == str(day - timedelta(days=40))
    assert root.get(f"{ADMIN}/report", params={"days": 0}).status_code == 422


def test_the_report_counts_the_ai(root, monkeypatch):
    with session_scope() as s:
        s.execute(delete(AiUsageDay))
    assert report(root)["ai"] is None, "this server has none"
    monkeypatch.setattr(get_settings(), "ai_base_url", "http://ai.example.com/v1")
    empty = report(root)["ai"]
    assert empty["since"] is None and empty["uses"] == [] and empty["people"] == {}
    assert [x["questions"] for x in empty["history"]] == [0]
    monkeypatch.setattr(get_settings(), "ai_base_url", "")

    ann, bob = (me(person(x)[0]) for x in ("Ann", "Bob"))
    one = {"failed": 0, "uncounted": 0, "prompt_tokens": 1000, "answer_tokens": 50, "seconds": 2.5}
    ai_usage.count_ai(ann, "search", "m1", **one)
    ai_usage.count_ai(ann, "search", "m1", **one)
    ai_usage.count_ai(ann, "vehicle", "m1", **one)
    ai_usage.count_ai(bob, "search", "x" * 300, **one | {"failed": 1, "prompt_tokens": 0})
    day = usage.today()
    with session_scope() as s:
        for ago in (10, 40, 500):
            past = day - timedelta(days=ago)
            s.add(AiUsageDay(day=past, user_id=bob, kind="search", model="m0", questions=1, **one))
    maintenance.run()
    r = report(root, days=30)["ai"]  # also without an endpoint: the past is still known
    assert r["since"] == str(day - timedelta(days=40))
    assert [(x["day"], x["questions"], x["prompt_tokens"]) for x in r["history"]] == [
        (str(day - timedelta(days=10)), 1, 1000), (str(day), 4, 3000),
    ]  # fmt: skip
    assert [(x["kind"], x["model"][:5], x["questions"], x["seconds"]) for x in r["uses"]] == [
        ("search", "m0", 1, 2.5), ("search", "m1", 2, 5), ("search", "xxxxx", 1, 2.5),
        ("vehicle", "m1", 1, 2.5),
    ]  # fmt: skip
    assert {k: (x["questions"], x["failed"]) for k, x in r["people"].items()} == {
        ann: (3, 0),
        bob: (2, 1),
    }
    # Two of a server at the same time do not lose a question.
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: ai_usage.count_ai(ann, "search", "m2", **one), range(40)))
    uses = report(root)["ai"]["uses"]
    assert next(x for x in uses if x["model"] == "m2")["answer_tokens"] == 40 * 50


def test_a_restored_workspace_keeps_to_the_limits_of_its_owner(root):
    ann, _ = person("Ann")
    project = create(ann)
    ann.delete(f"{WS}/{project}")
    create(ann)
    create(root)  # the same name, but of somebody else
    assert root.post(f"{API}/trash/workspaces/{project}/restore").status_code == 204
    assert set(listed(ann)) == {"My workspace", "Project", "Project (2)"}


def test_days_are_those_of_utc():
    assert usage.today() == utcnow().date()


def test_an_upload_takes_the_time_without_its_breaks():
    start = utcnow()
    at = [start + timedelta(seconds=x) for x in (12, 4, 4000, 4010)]
    assert _seconds(start, at) == 22
    assert _seconds(start, []) == 0


def test_the_report_has_the_times_of_files(root, samples):
    with session_scope() as s:
        s.execute(delete(FileTime))
    empty = report(root)["times"]
    assert empty["since"] is None and empty["formats"] == [] and empty["latest"] == []
    assert [x["files"] for x in empty["history"]] == [0]

    ann, _ = person("Ann")
    project = create(ann)
    log = add(ann, samples, project)
    mf4 = f"{API}/measurements/{upload_ready(ann, samples / 'sample.mf4', project)['id']}"
    signals = [x["id"] for g in ann.get(f"{mf4}/channels").json() for x in g["signals"]][:1]
    query = {"signal_ids": signals}
    wait_for(lambda: ann.post(f"{mf4}/signals/query", json=query).status_code == 200)
    wait_for(lambda: finished(mf4) and finished(log))

    times = report(root)["times"]
    formats = {x["format"]: x for x in times["formats"]}
    asc, mdf = formats["asc"], formats["mf4"]
    size = (samples / "sample.asc").stat().st_size
    assert asc["files"] == asc["uploads"] == 1 and asc["upload_bytes"] == size
    assert asc["whole_bytes"] == size and asc["whole_seconds"] == asc["read_seconds"] > 0
    assert mdf["whole_bytes"] == 0, "only its list of signals was read"
    assert mdf["prepared"] >= 1 and mdf["prepare_seconds"] > 0 and mdf["files"] == 1
    assert times["history"][-1]["files"] == 2
    first, second = times["latest"]
    assert (first["filename"], second["filename"]) == ("sample.mf4", "sample.asc")
    assert first["workspace"] == "Project" and first["prepare_seconds"] > 0
    assert second["prepare_seconds"] is None and second["upload_seconds"] >= 0

    # They stay when the recording is gone, and end after a while.
    day, at = usage.today(), utcnow()
    with session_scope() as s:
        for ago, seconds in ((3, 900), (40, 5), (500, 5)):
            past = {"day": day - timedelta(days=ago), "at": at - timedelta(days=ago)}
            s.add(
                FileTime(**past, measurement_id="gone", workspace_id="gone", kind="ingest",
                         format="blf", size_bytes=100, wait_seconds=1, work_seconds=seconds)
            )  # fmt: skip
    maintenance.run()
    times = report(root, days=30)["times"]
    assert times["since"] == str(day - timedelta(days=40))
    slow = times["slowest"][0]
    assert slow["filename"] is None and slow["read_seconds"] == 900
    assert slow["upload_seconds"] is None and times["latest"][0]["filename"] == "sample.mf4"
    blf = next(x for x in times["formats"] if x["format"] == "blf")
    assert (blf["files"], blf["uploads"], blf["read_longest"]) == (1, 0, 900)
