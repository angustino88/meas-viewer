"""Live sessions: several people look at one recording together."""

import uuid
from datetime import timedelta

import pytest
from conftest import API
from sqlalchemy import select, update
from test_auth import entra  # noqa: F401
from test_workspaces import WS, add, create, me, person, share

from app.core.db import session_scope
from app.domain.models import LivePerson, LiveSession, utcnow
from app.services import live

pytestmark = pytest.mark.usefixtures("entra")


class Window:
    """A browser window, as frontend/src/features/live does it"""

    def __init__(self, browser, m):
        self.browser, self.url, self.client, self.seq = browser, f"{m}/live", uuid.uuid4().hex, 0

    def _post(self, path, status, **body):
        r = self.browser.post(f"{self.url}{path}", json={"client": self.client, **body})
        assert r.status_code == status, r.text
        if status == 200:
            self.seq = r.json()["seq"]
        return r.json()

    def join(self, state=None, status=200):
        return self._post("", status, state=state or {})

    def sync(self, status=200, **body):
        return self._post("/sync", status, known=self.seq, **body)

    def lead(self, state=None, status=200):
        return self._post("/lead", status, state=state or {})

    def leave(self):
        assert self.browser.delete(f"{self.url}/{self.client}").status_code == 204


def silent(*windows):
    """As if they had not asked for a long time"""
    with session_scope() as s:
        s.execute(
            update(LivePerson)
            .where(LivePerson.client.in_([w.client for w in windows]))
            .values(seen_at=utcnow() - live.GONE_AFTER - timedelta(seconds=1))
        )


@pytest.fixture
def shared(samples):
    """A recording of Ann in a workspace that Vic can view"""
    (ann, _), (vic, vic_name) = person("Ann"), person("Vic")
    project = create(ann)
    m = add(ann, samples, project)
    share(ann, project, vic_name)
    return ann, vic, m, project


def test_everybody_sees_what_the_one_with_control_shows(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    assert vic.get(a.url).json() == []
    assert a.join({"view": 1})["leader"] == a.client
    assert vic.get(a.url).json() == ["Ann"]

    first = v.join({"view": "of Vic"})
    assert first["state"] == {"view": 1} and first["leader"] == a.client
    assert [(p["name"], p["client"]) for p in first["people"]] == [
        ("Ann", a.client),
        ("Vic", v.client),
    ]
    assert v.sync()["state"] is None, "nothing new"
    assert a.sync(state={"view": 2})["state"] == {"view": 2}
    assert v.sync()["state"] == {"view": 2}
    assert v.sync()["state"] is None

    # What somebody without control sends is not shown to anyone.
    assert v.sync(state={"view": "of Vic"})["state"] is None
    assert a.sync()["state"] is None

    # A person who can only view the workspace can take control too.
    assert v.lead({"view": 3})["leader"] == v.client
    late = a.sync(state={"view": 4})
    assert late["leader"] == v.client and late["state"] == {"view": 3}
    assert ann.get(f"{m}/view").json() == {"content": None}, "it is not saved for anybody"


def test_the_others_see_the_pointer_and_who_looks_around_alone(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join()
    v.join()
    place = {"t": 5_000_000_123, "y": 0.25, "lane": "one", "signal": None}
    row = {"t": None, "y": None, "lane": "two", "signal": "two"}  # in the legend
    v.sync(pointer=place, mark=row, following=False)
    seen = a.sync()["people"][1]
    assert (seen["pointer"], seen["mark"], seen["following"]) == (place, row, False)
    v.sync()
    seen = a.sync()["people"][1]
    assert (seen["pointer"], seen["mark"], seen["following"]) == (None, None, True)
    v.sync(422, pointer={**place, "y": 7})
    v.sync(422, mark={**place, "signal": "x" * 100})


def test_a_session_ends_with_the_last_person(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join({"view": 1})
    v.join()
    a.leave()
    alone = v.sync()
    assert alone["leader"] is None and len(alone["people"]) == 1
    v.leave()
    assert ann.get(a.url).json() == []
    # The next one starts a new session, and does not get what was shown in the old one.
    again = Window(vic, m)
    new = again.join({"view": "new"})
    assert new["state"] == {"view": "new"} and new["leader"] == again.client
    assert new["seq"] != alone["seq"]


def test_who_is_silent_is_gone_and_can_come_back(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join({"view": 1})
    v.join()
    silent(a)
    r = v.sync()
    assert r["leader"] is None and [p["name"] for p in r["people"]] == ["Vic"]
    r = a.sync()  # the PC wakes up
    assert r["leader"] == a.client and len(r["people"]) == 2

    silent(a, v)
    with session_scope() as s:
        live.forget_ended(s)
        ids = set(s.scalars(select(LiveSession.measurement_id)))
        assert m.rsplit("/", 1)[-1] not in ids
    assert a.sync(status=404)["detail"] == "The live session has ended."
    assert a.lead(status=404)
    assert a.join({"view": 2})["leader"] == a.client


def test_the_cleanup_keeps_a_session_with_people(shared):
    ann, _, m, _ = shared
    a = Window(ann, m)
    a.join()
    with session_scope() as s:
        live.forget_ended(s)
    a.sync()


def test_only_for_those_who_can_open_the_recording(shared):
    ann, vic, m, project = shared
    eve, _ = person("Eve")
    a, v, e = Window(ann, m), Window(vic, m), Window(eve, m)
    a.join()
    v.join()
    assert eve.get(e.url).status_code == 404
    for ask in (e.join, e.sync, e.lead):
        ask(status=404)
    # Nobody can speak for the window of somebody else, or send it away.
    v.client, own = a.client, v.client
    v.sync(status=403)
    v.lead(status=403)
    v.join(status=403)
    v.leave()
    assert len(a.sync()["people"]) == 2
    # Sharing ends at once, also in a session.
    v.client = own
    ann.delete(f"{WS}/{project}/members/{me(vic)}")
    v.sync(status=404)
    v.leave()
    assert len(a.sync()["people"]) == 1


def test_the_list_of_recordings_says_where_people_are(shared):
    ann, vic, m, _ = shared

    def named(b):
        return {x["id"]: x["live"] for x in b.get(f"{API}/measurements").json()}

    key = m.rsplit("/", 1)[-1]
    assert named(vic)[key] == []
    a, second, v = Window(ann, m), Window(ann, m), Window(vic, m)
    for w in (a, second, v):
        w.join()
    assert named(vic)[key] == ["Ann", "Vic"], "two windows of Ann are one person"
    assert ann.get(a.url).json() == ["Ann", "Vic"]


def test_the_others_notice_changes_in_the_recording(client, blf):
    m = f"{API}/measurements/{blf['id']}"
    w = Window(client, m)
    before = w.join()
    bookmark = {"start_ns": 1, "end_ns": 1, "text": "Here"}
    b = client.post(f"{m}/bookmarks", json=bookmark).json()
    added = w.sync()
    client.put(f"{m}/bookmarks/{b['id']}", json={**bookmark, "text": "There"})
    changed = w.sync()
    client.delete(f"{m}/bookmarks/{b['id']}")
    gone = w.sync()
    stamps = [x["bookmarks"] for x in (before, added, changed)]
    assert len(set(stamps)) == 3 and gone["bookmarks"] == before["bookmarks"]
    assert before["signals"] == gone["signals"]

    group = next(g for g in client.get(f"{m}/channels").json() if g["signals"])
    body = {"name": "Twice", "unit": "", "formula": "2 * x"}
    body["inputs"] = {"x": group["signals"][0]["id"]}
    r = client.post(f"{m}/computed", json=body)
    assert r.status_code < 300, r.text
    created = w.sync()["signals"]
    url = f"{m}/computed/{r.json()['id']}"
    assert client.put(url, json={**body, "formula": "3 * x"}).status_code < 300
    other = w.sync()["signals"]
    assert client.delete(url).status_code < 300
    assert len({before["signals"], created, other}) == 3
    assert w.sync()["signals"] == before["signals"]

    content = b"type,id,name\nDTC,P0301,Misfire\n"
    file = client.post(f"{API}/names", files={"file": ("n.csv", content)}).json()["id"]
    assert client.put(f"{m}/names/{file}").status_code == 204
    assert w.sync()["signals"] != before["signals"], "the diagnostics have other texts now"
    client.delete(f"{m}/names/{file}")
    assert client.delete(f"{API}/names/{file}").status_code == 204
    assert w.sync()["signals"] == before["signals"]
    w.leave()


def test_limits(shared, monkeypatch):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join({"x": "x" * 1_000_001}, status=413)
    a.join()
    a.sync(state={"x": "x" * 1_000_001}, status=413)
    monkeypatch.setattr(live, "MOST_PEOPLE", 1)
    v.join(status=409)
    a.join()  # who takes part already can do so again
    v.client = "not one"
    v.join(status=422)
