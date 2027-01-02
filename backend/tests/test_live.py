"""Sessions: several people work on one recording together. Those for comparisons are in
test_kept_comparisons.py."""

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

    def stop_asking(self, status=200):
        return self._post("/lead/cancel", status)

    def answer(self, to, give, status=200):
        return self._post("/answer", status, to=to.client, give=give)

    def call(self, status=200):
        return self._post("/call", status)

    def leave(self):
        assert self.browser.delete(f"{self.url}/{self.client}").status_code == 204


def asked_long_ago(window):
    with session_scope() as s:
        s.execute(
            update(LivePerson)
            .where(LivePerson.client == window.client)
            .values(asked_at=utcnow() - live.ANSWER_WITHIN - timedelta(seconds=1))
        )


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

    # A person who can only view the workspace can have control too.
    assert a.answer(v, True)["leader"] == v.client
    v.sync(state={"view": 3})
    late = a.sync(state={"view": 4})
    assert late["leader"] == v.client and late["state"] == {"view": 3}
    assert ann.get(f"{m}/view").json() == {"content": None}, "it is not saved for anybody"


def test_control_goes_from_one_to_the_other_in_order(shared):
    ann, vic, m, _ = shared
    a, v, w = Window(ann, m), Window(vic, m), Window(vic, m)
    for x in (a, v, w):
        x.join({"of": x.client})

    def asking(r):
        return [p["client"] for p in r["people"] if p["asks"]]

    # Who wants it asks, and nothing on the screen of the others changes.
    r = v.lead({"of": v.client})
    assert r["leader"] == a.client and r["state"] == {"of": a.client} and asking(r) == [v.client]
    assert v.lead()["leader"] == a.client, "asking again does not help"
    assert asking(a.answer(v, False)) == []
    v.lead()
    assert asking(v.stop_asking()) == []

    # Only the one who has it can answer.
    v.lead()
    assert w.answer(v, True, status=409)["detail"] == "Another participant now has control."
    v.sync(following=False)
    r = a.answer(v, True)
    assert r["leader"] == v.client and asking(r) == [] and r["people"][1]["following"]
    assert r["state"] == {"of": a.client}, "until the new one shows something"

    # Without an answer it can be taken.
    r = w.lead()
    assert not r["people"][2]["may_take"]
    asked_long_ago(w)
    assert v.sync()["people"][2]["may_take"]
    r = w.lead({"of": w.client})
    assert r["leader"] == w.client and r["state"] == {"of": w.client} and asking(r) == []

    # Nobody has to be asked when the one with control has left.
    w.leave()
    assert a.lead()["leader"] == a.client
    a.answer(w, True, status=409)  # 404 would say that the session is over


def test_the_one_with_control_calls_the_others(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join()
    assert v.join()["called"] == 0
    v.call(status=409)
    first = a.call()["called"]
    assert v.sync()["called"] == first > 0
    assert a.call()["called"] != first


def test_the_others_see_the_pointer_and_who_looks_around_alone(shared):
    ann, vic, m, _ = shared
    a, v = Window(ann, m), Window(vic, m)
    a.join()
    v.join()
    place = {"t": 5_000_000_123, "y": 0.25, "lane": "one", "signal": None, "row": None}
    row = {"t": None, "y": None, "lane": "two", "signal": "two", "row": None}  # in the legend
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
        ids = set(s.scalars(select(LiveSession.room)))
        assert m.rsplit("/", 1)[-1] not in ids
    assert a.sync(status=404)["detail"] == "The session has ended."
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
    stamps = [x["changes"]["bookmarks"] for x in (before, added, changed)]
    assert len(set(stamps)) == 3 and gone["changes"] == before["changes"]

    group = next(g for g in client.get(f"{m}/channels").json() if g["signals"])
    body = {"name": "Twice", "unit": "", "formula": "2 * x"}
    body["inputs"] = {"x": group["signals"][0]["id"]}
    r = client.post(f"{m}/computed", json=body)
    assert r.status_code < 300, r.text
    created = w.sync()["changes"]["signals"]
    url = f"{m}/computed/{r.json()['id']}"
    assert client.put(url, json={**body, "formula": "3 * x"}).status_code < 300
    other = w.sync()["changes"]["signals"]
    assert client.delete(url).status_code < 300
    assert len({before["changes"]["signals"], created, other}) == 3
    assert w.sync()["changes"]["signals"] == before["changes"]["signals"]

    content = b"type,id,name\nDTC,P0301,Misfire\n"
    file = client.post(f"{API}/names", files={"file": ("n.csv", content)}).json()["id"]
    assert client.put(f"{m}/names/{file}").status_code == 204
    assert w.sync()["changes"]["signals"] != before["changes"]["signals"], (
        "the diagnostics have other texts now"
    )
    client.delete(f"{m}/names/{file}")
    assert client.delete(f"{API}/names/{file}").status_code == 204
    assert w.sync()["changes"]["signals"] == before["changes"]["signals"]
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
