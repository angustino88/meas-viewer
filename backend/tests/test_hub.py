"""Exercise the organization boundary through real workspace sessions and assistant tools."""

import uuid

import pytest
from conftest import API
from sqlalchemy import select
from test_auth import entra  # noqa: F401
from test_workspaces import create, me, person, share

from app.agent.context import Context
from app.agent.tools.knowledge import knows_nothing, read_case, search_knowledge
from app.core.db import session_scope
from app.domain.models import (
    HubCheck,
    KeptAnalysis,
    Knowledge,
    Measurement,
    SystemRole,
    User,
    Workspace,
    utcnow,
)
from app.knowledge import graph, hub, hybrid, publication

pytestmark = pytest.mark.usefixtures("entra")
H = f"{API}/hub"
K = f"{API}/knowledge"


def save(b, workspace=None, **values):
    body = dict(
        kind="rule",
        title="Routing",
        text="Wakeup routing timeout",
        tags=["component=Gateway"],
        sharing="auto",
    )
    r = b.post(K, json=body | values, params={"workspace": workspace} if workspace else None)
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
        tools = tools_of(s, uid)
        assert not knows_nothing(tools)
        assert any(x["id"] == "hub-" + entry for x in search_knowledge(tools, "routing").sources)
        tools.tags = ["release 5"]
        assert not any(
            x["id"] == "hub-" + entry for x in search_knowledge(tools, "routing").sources
        )
    assert a.put(f"{H}/{entry}/sharing", json={"mode": "local"}).status_code == 204
    assert b.get(f"{H}/{entry}").status_code == 404
    with session_scope() as s:
        assert entry not in hub.external(s, s.get_one(User, uid), uid)


def tools_of(s, uid):
    """What the assistant of this person has"""
    tools = Context.__new__(Context)
    tools.s, tools.workspace_id, tools.hub_user = s, uid, s.get_one(User, uid)
    tools.tags, tools.domains, tools.without = [], [], None
    tools.where, tools.may_see = "", lambda *_: True
    tools.m, tools.storage = Measurement(id="none", workspace_id=uid), None
    tools.versions = ()
    return tools


def read(b, title):
    """What the assistant gets, and from which entries"""
    with session_scope() as s:
        found = read_case(tools_of(s, me(b)), title)
        return found.text, [x["id"] for x in found.sources]


CASE = dict(kind="case", symptom="No frames after wake-up", cause="Late table", fix="Load early")


def test_the_assistant_reads_the_right_case_of_another_team():
    a, _ = person("First team")
    c, _ = person("Second team")
    b, _ = person("Asks")
    one = save(a, title="Silent bus", proof="Measured twice", **CASE)
    with session_scope() as s:
        x = s.get_one(Knowledge, one)
        x.details = x.details | {"recording": {"id": "r", "filename": "secret.blf"}}
        x.evidence = {"steps": [{"title": "S", "detail": "", "text": "secret step"}],
                      "signals": [], "places": [], "code": []}  # fmt: skip
    with session_scope() as s:
        told = search_knowledge(tools_of(s, me(b)), "silent bus after wake-up").text
        assert f"read_case with hub-{one}" in told
    for title in (f"hub-{one}", f"Read hub-{one}.", "“silent  Bus”"):
        text, ids = read(b, title)
        assert ids == ["hub-" + one] and "Measured twice" in text and "another team" in text
        assert "secret" not in text

    # The same title in two teams: it has to choose, and never gets a third one instead.
    two = save(c, title="Silent bus", **(CASE | {"cause": "Bad plug"}))
    text, ids = read(b, "Silent bus")
    assert not ids and f"hub-{one}" in text and f"hub-{two}" in text
    assert "Bad plug" in read(b, f"hub-{two}")[0]
    # One of the own workspace comes first, with a word about the others.
    own = save(b, title="Silent bus", sharing="local", **(CASE | {"cause": "Own cause"}))
    text, ids = read(b, "Silent bus")
    assert ids == [own] and "Own cause" in text and f"hub-{one}" in text
    # What is no case, or belongs to the own workspace, is not read this way.
    rule = save(a, title="Only a rule")
    for entry in (rule, own, "0" * 32):
        assert read(b, f"hub-{entry}")[1] == []

    # Withdrawn between the search and the reading
    assert a.put(f"{H}/{one}/sharing", json={"mode": "local"}).status_code == 204
    text, ids = read(b, f"hub-{one}")
    assert not ids and "Late table" not in text


SECRET = "The quokka sleeps"  # other tests have cases too, and the assistant may find those


def everywhere(b, entry, text):
    """All ways in which another team could get this entry"""
    uid = me(b)
    found = set()
    if b.get(f"{H}/{entry}").status_code != 404:
        found.add("link")
    for name, params in (("list", {}), ("search", {"q": text})):
        page = b.get(H, params=params).json()
        if entry in str(page) or text in str(page):
            found.add(name)
    if b.put(f"{H}/{entry}/vote", json={"value": True, "revision": ""}).status_code != 404:
        found.add("vote")
    with session_scope() as s:
        tools = tools_of(s, uid)
        for name, said in (
            ("assistant search", search_knowledge(tools, text)),
            ("assistant reads the ID", read_case(tools, f"hub-{entry}")),
            ("assistant reads the title", read_case(tools, text)),
        ):
            # An answer can repeat the title that was asked for.
            if entry in str(said.sources) or SECRET in said.text:
                found.add(name)
        view = graph.View(s, s.get_one(User, uid), uid)
        if entry in str(view.things()) or view.sources({entry: "written"}):
            found.add("connections")
        if entry in hub.external(s, s.get_one(User, uid), uid):
            found.add("catalog")
    return found


WAYS = {"link", "list", "search", "vote", "assistant search", "assistant reads the ID",
        "assistant reads the title", "connections", "catalog"}  # fmt: skip


def test_no_way_to_what_is_not_published():
    a, _ = person("Has secrets")
    b, _ = person("Is curious")
    admin, _ = person("Decides", role=SystemRole.ADMIN)
    title = "Quokka gateway"
    entry = save(a, title=title, **CASE | {"cause": SECRET})
    assert everywhere(b, entry, title) == WAYS, "else this test proves nothing"

    def share(mode):
        assert a.put(f"{H}/{entry}/sharing", json={"mode": mode}).status_code == 204

    def change(**values):
        with session_scope() as s:
            x = s.get_one(Knowledge, entry)
            for name, value in values.items():
                setattr(x, name, value)

    for hide, show in (
        (lambda: share("local"), lambda: share("auto")),
        (lambda: share("review"), lambda: share("auto")),
        (lambda: change(outdated=True), lambda: change(outdated=False)),
        (lambda: change(tags=["Strictly confidential"]), lambda: change(tags=[])),
        (lambda: change(domain="mail a.b@example.com"), lambda: change(domain=None)),
    ):
        hide()
        assert everywhere(b, entry, title) == set()
        show()
        assert everywhere(b, entry, title) == WAYS
    item = admin.get(f"{H}/{entry}").json()
    decision = {"revision": item["revision"], "value": False, "reason": "Wrong vehicle"}
    assert admin.put(f"{H}/{entry}/decision", json=decision).status_code == 204
    assert everywhere(b, entry, title) == set()
    assert a.get(f"{H}/{entry}").json()["reason"] == "Wrong vehicle"


def test_confidential_text_waits_for_a_person():
    a, _ = person("Shares too much")
    b, _ = person("Other team")
    admin, _ = person("Reviewer of texts", role=SystemRole.ADMIN)
    entry = save(a, title="Contact", text="Ask jane.doe@example.com")
    assert b.get(f"{H}/{entry}").status_code == 404
    mine = a.get(f"{H}/{entry}").json()
    assert mine["state"] == "review"
    found = {"kind": "E-mail address", "mode": "review", "text": "jane.doe@example.com", "part": 0}
    assert mine["findings"] == [found]
    decision = {"revision": mine["revision"], "value": True}
    assert admin.put(f"{H}/{entry}/decision", json=decision).status_code == 204
    theirs = b.get(f"{H}/{entry}").json()
    assert theirs["state"] == "published" and "findings" not in theirs
    assert "findings" not in str([x for x in b.get(H).json()["items"] if not x["local"]])
    # What nobody shares needs no warning.
    local = save(a, title="Own", text="Ask jane.doe@example.com", sharing="local")
    assert a.get(f"{H}/{local}").json()["findings"] == []
    # A key is never for others, whatever an administrator says.
    body = dict(kind="rule", title="Contact", text="ghp_" + "a1B2" * 9)
    assert a.put(f"{K}/{entry}", json=body).status_code == 200
    mine = a.get(f"{H}/{entry}").json()
    assert mine["state"] == "local" and mine["findings"][0]["text"] == ""
    assert admin.get(f"{H}/{entry}").status_code == b.get(f"{H}/{entry}").status_code == 404


def test_the_words_of_the_administrators():
    admin, _ = person("Has words", role=SystemRole.ADMIN)
    a, _ = person("Knows customers")
    b, _ = person("Another team")

    def save_policy(status=204, rules=(), terms=None):
        version = admin.get(H).json()["policy"]["version"]
        body = dict(version=version, rules=list(rules))
        r = admin.put(H + "/policy", json=body if terms is None else body | {"terms": terms})
        assert r.status_code == status, r.text

    one = save(a, text="Seen at Wombat Motors")
    two = save(a, text="Seen in PRJ-4711")
    three = save(a, text="Call 10.1.2.3")
    try:
        assert b.get(f"{H}/{one}").status_code == b.get(f"{H}/{two}").status_code == 200
        words = [{"text": "wombat  motors", "mode": "local"}, {"text": "PRJ-*", "mode": "review"}]
        save_policy(terms=words)
        assert admin.get(H).json()["policy"]["terms"][0]["text"] == "wombat motors"
        assert b.get(H).json()["policy"] is None
        assert a.get(f"{H}/{one}").json()["state"] == "local"
        assert a.get(f"{H}/{two}").json()["state"] == "review"
        assert b.get(f"{H}/{one}").status_code == b.get(f"{H}/{two}").status_code == 404
        # Saving only the rules, as an older page does, keeps the words. A rule can be stricter
        # about what was found.
        save_policy(rules=[{"labels": ["contains=Internal address"], "mode": "local"}])
        assert a.get(f"{H}/{one}").json()["state"] == "local"
        assert a.get(f"{H}/{three}").json()["state"] == "local"
        save_policy(400, terms=[{"text": "*", "mode": "local"}])
        twice = [{"text": x, "mode": m} for x, m in (("Emu", "local"), ("EMU", "review"))]
        save_policy(terms=[*words, *twice])
        assert admin.get(H).json()["policy"]["terms"][2:] == [{"text": "Emu", "mode": "local"}]
        save_policy(422, terms=[{"text": "Wombat", "mode": "auto"}])
    finally:
        save_policy(terms=[])
    assert b.get(f"{H}/{one}").status_code == 200


def test_a_large_text_waits_for_the_worker(monkeypatch):
    a, _ = person("Has a long one")
    b, _ = person("Waits")
    monkeypatch.setattr(publication, "AT_ONCE", 10)
    entry = save(a, text="Nothing special in this long text")

    def listed():
        return entry in hub_of(b)

    assert not listed()
    publication.fill()
    assert listed()
    with session_scope() as s:
        s.get_one(Knowledge, entry).title = "Changed"
    assert not listed(), "until the new text was checked"
    publication.fill()
    assert listed()
    with session_scope() as s:
        assert s.get_one(HubCheck, entry).found is None
        for x in s.scalars(select(HubCheck)):
            x.version = "older"
    assert not listed(), "also when Meadas has learned what to look for"
    publication.fill()
    assert listed()


def hub_of(b):
    with session_scope() as s:
        return hub.external(s, s.get_one(User, me(b)), me(b))


def test_evidence_counts_more_than_votes():
    def item(recordings, useful=0, failed=0):
        x = hub.Item("i", "t", "case", ["component=Gateway"], "", "published", "", False)
        x.level, x.useful, x.failed = min(recordings, 2) + 2 if recordings else 1, useful, failed
        return x.priority(["component=Gateway"])

    assert item(2) > item(1) > item(0)
    assert item(0, useful=1) > item(0) > item(0, failed=1)
    assert item(1, failed=1000) > item(0, useful=1000)
    assert item(5) == item(2), "the same evidence, however popular"


def became(by, entry):
    r = by.get(f"{H}/{entry}/attempts")
    assert r.status_code == 200, r.text
    return r.json()


def tried(by, entry, result, status=204, **more):
    body = {"seen": became(by, entry)["seen"], "result": result} | more
    r = by.post(f"{H}/{entry}/attempts", json=body)
    assert r.status_code == status, r.text


def test_a_fix_that_helped_and_an_expert():
    a, _ = person("Has the case")
    b, _ = person("Tries the fix")
    c, name = person("Expert")
    boss, _ = person("Boss", role=SystemRole.ADMIN)
    entry = save(a, title="Tried", **CASE)

    def seen(by=b):
        return by.get(f"{H}/{entry}").json()

    def say(by, what, value, **more):
        body = {"revision": seen(by)["revision"], "value": value} | more
        return by.put(f"{H}/{entry}/{what}", json=body).status_code

    assert (seen()["level"], seen()["solved"], seen()["own"]) == (1, 0, None)
    tried(b, entry, "worked")
    tried(b, entry, "worked", where="Release 4")
    assert (seen()["solved"], seen()["unsolved"]) == (1, 0)
    tried(b, entry, "failed")
    assert (seen()["solved"], seen()["unsolved"]) == (0, 1), "one voice for each team"
    tried(b, entry, "worked", done="A new cable")
    assert (seen()["solved"], seen()["unsolved"]) == (0, 1), "that was not this fix"
    for x in became(b, entry)["attempts"]:
        assert b.delete(f"{H}/{entry}/attempts/{x['id']}").status_code == 204
    assert (seen()["solved"], seen()["unsolved"], became(b, entry)["attempts"]) == (0, 0, [])

    assert say(c, "opinion", True, why="Up to version 5") == 403
    assert boss.put(f"{H}/experts", json={"names": ["nobody@x.example"]}).status_code == 400
    assert b.put(f"{H}/experts", json={"names": [name]}).status_code == 403
    before = seen()["revision"]
    assert boss.put(f"{H}/experts", json={"names": [name.upper()]}).status_code == 204
    assert seen()["revision"] == before, "approvals stay"
    assert boss.get(H).json()["policy"]["experts"] == [name]
    assert (seen(c)["expert"], seen()["expert"]) == (True, False)
    assert say(c, "opinion", True, why=" ") == 400
    assert say(c, "opinion", True, why="Up to version 5") == 204
    assert (seen()["level"], seen()["right"], seen()["scope"]) == (5, True, "Up to version 5")
    assert seen()["validation"].startswith("Checked by an expert")
    tried(b, entry, "worked")
    with session_scope() as s:
        told = read_case(tools_of(s, me(b)), "hub-" + entry).text
        assert (
            "It is right for: Up to version 5" in told
            and "It worked, nobody has said where" in told
        )
    # It was about the text as it was.
    details = CASE | dict(title="Tried", tags=["component=Gateway"], sharing="auto")
    assert a.put(f"{K}/{entry}", json=details | {"cause": "Another one"}).status_code == 200
    assert (seen()["level"], seen()["solved"], seen()["right"]) == (1, 0, None)
    assert say(c, "opinion", False, why="Wrong pin") == 204
    assert seen()["right"] is False and "wrong" in seen()["validation"]
    assert boss.put(f"{H}/experts", json={"names": []}).status_code == 204
    assert seen()["right"] is None, "only those who are experts now"


def test_the_same_recording_counts_once():
    a, _ = person("Confirms")
    b, _ = person("Reads it")
    entry, uid = save(a, title="Twice", **CASE), me(a)

    def confirmed(name, fingerprint, **values):
        """An answer whose recording was deleted since"""
        with session_scope() as s:
            s.add(KeptAnalysis(
                id=uuid.uuid4().hex, workspace_id=uid, user_id=uid, question=name, context={},
                recording={"id": name}, fingerprint=fingerprint, signals=[], steps=[], result={},
                ruled_out={}, outcome="confirmed", case_id=entry, text="", created_at=utcnow(),
                **values,
            ))  # fmt: skip

    def said():
        return b.get(f"{H}/{entry}").json()["validation"]

    assert said() == "Reported case"
    confirmed("one", "f1")
    confirmed("the same file", "f1")
    assert said() == "Confirmed cause · Reported case"
    confirmed("old", "f2", outdated=True)
    assert said() == "Confirmed cause · Reported case"
    confirmed("two", "f3")
    assert said() == "Confirmed in 2 recordings · Reported case"


def test_policy_and_revisions():
    admin, _ = person("Admin", role=SystemRole.ADMIN)
    a, _ = person("Engineer")
    b, name = person("Colleague")
    space = create(a)
    entry = save(a, space)
    share(a, space, name)
    assert (
        b.put(
            H + "/context", params={"workspace": space}, json={"mode": "auto", "labels": []}
        ).status_code
        == 403
    )
    assert (
        a.put(
            H + "/context",
            params={"workspace": space},
            json={"mode": "auto", "labels": ["product=Commercial/Truck"]},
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


def test_kept_results_show_nothing_that_was_withdrawn(monkeypatch):
    """The catalog and the results of a search are kept, but only as long as nothing has changed
    that decides who can read what."""
    a, _ = person("Shares")
    b, _ = person("Searches again")
    one = save(a, title="Xylograph", text="xylograph sensor is loose")

    def found():
        r = b.get(H, params={"q": "xylograph"}).json()
        return {x["id"]: x for x in r["items"]}

    times = []
    search = hub.entries.search
    monkeypatch.setattr(hub.entries, "search", lambda *x, **y: times.append(1) or search(*x, **y))
    assert one in found() and one in found()
    with session_scope() as s:
        postgresql = s.get_bind().dialect.name == "postgresql"
    if postgresql and hybrid.fill() is not None:
        found()
        times.clear()
        assert one in found() and not times, "nothing has changed"
    b.put(f"{H}/{one}/vote", json={"revision": found()[one]["revision"], "value": True})
    assert (found()[one]["useful"], found()[one]["vote"]) == (1, True)
    assert a.get(H, params={"q": "xylograph"}).json()["items"][0]["vote"] is None

    def change(**values):
        with session_scope() as s:
            x = s.get_one(Knowledge, one)
            for name, value in values.items():
                setattr(x, name, value)

    change(sharing="local")
    assert one not in found()
    change(sharing="auto")
    assert one in found()
    change(outdated=True)
    assert one not in found()
    change(outdated=False)
    space = me(a)
    with session_scope() as s:
        s.get_one(Workspace, space).hub_context = {"mode": "local", "labels": []}
    assert one not in found()
    with session_scope() as s:
        s.get_one(Workspace, space).hub_context = None
    assert one in found()
    a.put(f"{K}/{one}", json={"kind": "rule", "title": "Other", "text": "Nothing", "tags": []})
    assert one not in found()


def test_withdrawn_trash_and_tenant():
    a, _ = person("Owner")
    b, _ = person("Peer")
    one, two = save(a), save(a, title="Timeout")
    assert two in [x["id"] for x in b.get(f"{H}/{one}").json()["related"]]
    with session_scope() as s:
        x = s.get_one(Knowledge, two)
        x.sharing = "local"
    assert b.get(f"{H}/{two}").status_code == 404
    with session_scope() as s:
        w = s.get_one(Workspace, s.get_one(Knowledge, one).workspace_id)
        w.trashed_at = w.created_at
    assert b.get(f"{H}/{one}").status_code == 404
    with session_scope() as s:
        w = s.get_one(Workspace, s.get_one(Knowledge, one).workspace_id)
        w.trashed_at = None
        w.tenant_id = "other"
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
    doc = add(a, "bus.txt", b"Truck bus wiring")["id"]
    assert b.get(f"{H}/{doc}").status_code == 404, "also an administrator has to wait for it"
    assert a.put(f"{H}/{doc}/sharing", json={"mode": "auto"}).status_code == 204
    assert c.get(f"{H}/{doc}").status_code == 404
    pending = b.get(f"{H}/{doc}").json()
    assert pending["state"] == "review"
    decision = {"revision": pending["revision"], "value": True}
    assert b.put(f"{H}/{doc}/decision", json=decision).status_code == 204
    assert c.get(f"{H}/{doc}").json()["parts"][0]["text"] == "Truck bus wiring"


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


def test_nothing_leaves_the_workspace_by_itself():
    from test_knowledge import add

    a, _ = person("Careful")
    b, _ = person("Curious")
    admin, _ = person("Boss", role=SystemRole.ADMIN)
    case = dict(kind="case", title="C", symptom="Alarm", cause="Bad plug", fix="Replace it")
    typed = [dict(kind=k, title="T", text="Secret limit") for k in ("rule", "term")]
    made = [a.post(K, json=x).json()["id"] for x in [case, *typed]]
    made.append(add(a, "plan.txt", b"Secret plan")["id"])
    for entry in made:
        assert b.get(f"{H}/{entry}").status_code == admin.get(f"{H}/{entry}").status_code == 404
        assert a.get(f"{H}/{entry}").status_code == 200, "who can edit it can share it"
    assert a.put(f"{H}/{made[1]}/sharing", json={"mode": "auto"}).status_code == 204
    assert b.get(f"{H}/{made[1]}").status_code == 200
    # Editing it later does not change what somebody has chosen.
    body = typed[0] | {"title": "New title"}
    assert a.put(f"{K}/{made[1]}", json=body).status_code == 200
    assert b.get(f"{H}/{made[1]}").json()["title"] == "New title"
