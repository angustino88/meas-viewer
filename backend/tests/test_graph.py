"""Facts of every answer and entry without a click, how they are connected, and contradictions"""

from datetime import timedelta

import pytest
from conftest import API
from test_assistant import QUESTION, clean, report, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_evidence import CASE, KNOWLEDGE, talk  # noqa: F401
from test_workspaces import create, me, person, share

from app.agent import collecting
from app.agent.context import Context
from app.agent.tools.knowledge import search_knowledge
from app.core.db import session_scope
from app.domain.models import (
    Analysis,
    Extraction,
    Fact,
    KeptAnalysis,
    Knowledge,
    Measurement,
    User,
    Workspace,
    utcnow,
)
from app.knowledge import comparing, extraction, sorting
from app.knowledge.graph import View
from app.processing import clash
from app.services import kept_analyses

G = f"{API}/graph"
# Words that no other test has, because what is published there can be read here
LOW = {
    "kind": "rule",
    "title": "Pantograph at docking",
    "text": "The pantograph contact voltage during docking shall stay above 9 V.",
}
HIGH = {
    "kind": "rule",
    "title": "Docking limit",
    "text": "During docking, the pantograph contact voltage shall stay above 11 V.",
}


def learn():
    while extraction.fill() or comparing.fill():
        pass


def get(b, path="", status=200, **params):
    r = b.get(f"{G}{path}", params=params)
    assert r.status_code == status, r.text
    return r.json()


def add(b, status=201, space=None, **body):
    r = b.post(KNOWLEDGE, json=body, params={"workspace": space} if space else {})
    assert r.status_code == status, r.text
    return r.json()["id"]


def cause(b, name, **params):
    return get(b, "/thing", kind="cause", key=extraction.key_of("cause", name), **params)


def linked(x, kind):
    return {y["name"]: y["trust"] for y in x["links"] if y["kind"] == kind}


@pytest.fixture(autouse=True)
def _nothing_waits(client):
    """What other tests have written is read before there is an AI."""
    learn()


@pytest.fixture
def two():
    """Two people of the same organization, each in an own workspace"""
    return person("Ann")[0], person("Bob")[0]


# ---------------------------------------------------------------- every answer


def test_every_answer_is_in_the_graph_without_a_click(client, blf, talk):  # noqa: F811
    first, last = talk
    before = get(client)["sessions"]  # Other tests have left answers in this workspace
    learn()
    x = cause(client, "Red light")
    assert linked(x, "signal") == {"BrakeActive": "proposed", "VehicleSpeed": "proposed"}
    # Both questions are about one problem, so it counts once, with the signals of the first one.
    (source,) = x["sources"]
    assert (source["id"], source["origin"], source["trust"]) == (last["id"], "session", "proposed")
    assert source["measurement_id"] == blf["id"] and QUESTION in source["title"]
    assert get(client)["sessions"] == before + 2

    signal = get(client, "/thing", kind="signal", key="brakeactive")
    assert linked(signal, "cause") == {"Red light": "proposed"}

    # What the assistant has only proposed is never told to it as something that is known.
    with session_scope() as s:
        a = s.get_one(Analysis, last["id"])
        m = s.get_one(Measurement, a.measurement_id)
        view = View(s, s.get_one(User, a.user_id), m.workspace_id)
        assert view.told("What is wrong with BrakeActive?", (), None) == []

    r = client.put(f"{url(blf['id'], last['id'])}/causes/0", json={"ruled_out": True, "note": "No"})
    assert r.status_code == 200, r.text
    learn()
    assert cause(client, "Red light")["sources"][0]["trust"] == "ruled_out"


def test_what_people_confirm(client, blf, talk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(collecting, "complete", lambda *_: None)
    _, last = talk
    learn()
    r = client.post(f"{KNOWLEDGE}/answers/{last['id']}/confirm", json={"cause_number": 0})
    assert r.status_code == 201, r.text
    case = r.json()["id"]
    learn()
    x = cause(client, "Red light")
    assert [y["trust"] for y in x["sources"]] == ["confirmed"]
    # The case says it in other words. Its answer connects both.
    assert linked(x, "cause") == {"It was red": "confirmed"}
    assert {y["id"] for y in cause(client, "It was red")["sources"]} == {case, last["id"]}
    (near, *_) = get(client, f"/related/{case}")
    assert near["id"] == last["id"] and "BrakeActive" in [y["name"] for y in near["via"]]

    with session_scope() as s:
        x = s.get_one(Knowledge, case)
        view = View(s, None, x.workspace_id)
        (line,) = view.told("Why is BrakeActive on?", (), None)
        assert "It was red" in line and x.title in line
        # Not in a test about the same recording, and not for another vehicle
        assert view.told("Why is BrakeActive on?", (), blf["id"]) == []
        x.tags = ["Release 4"]
        s.flush()
        assert view.told("Why is BrakeActive on?", ("Release 5",), None) == []

    assert client.delete(f"{KNOWLEDGE}/{case}").status_code == 204
    learn()
    assert cause(client, "Red light")["sources"][0]["trust"] == "proposed"
    get(client, "/thing", 404, kind="cause", key=extraction.key_of("cause", "It was red"))


def test_nobody_sees_what_was_deleted_or_moved(client, blf, talk):  # noqa: F811
    _, last = talk
    learn()
    cause(client, "Red light")
    with session_scope() as s:  # to another workspace, and nothing has read it since
        m = s.get_one(Measurement, blf["id"])
        here = m.workspace_id
        other = Workspace(name="Other", tenant_id="t", owner_id=s.get_one(Workspace, here).owner_id)
        s.add(other)
        s.flush()
        m.workspace_id, there = other.id, other.id
    get(client, "/thing", 404, kind="cause", key=extraction.key_of("cause", "Red light"))
    learn()
    assert cause(client, "Red light", workspace=there)["total"] == 1
    with session_scope() as s:
        s.get_one(Measurement, blf["id"]).workspace_id = here
    learn()
    assert client.delete(url(blf["id"], last["id"])).status_code == 204
    # At once, before anything was cleaned up. Then the question before it counts.
    assert last["id"] not in [y["id"] for y in get(client, "/related/none")]
    learn()
    with session_scope() as s:
        assert s.get(Extraction, last["id"]) is None
        assert not s.query(Fact).filter_by(source=last["id"]).count()


def test_answers_of_deleted_recordings_stay(client, blf, talk):  # noqa: F811
    _, last = talk
    learn()
    with session_scope() as s:
        m = s.get_one(Measurement, blf["id"])
        kept_analyses.keep(s, m)
        s.query(Analysis).filter_by(measurement_id=m.id).delete()
    learn()
    sources = {y["id"]: y for y in cause(client, "Red light")["sources"]}
    assert sources[last["id"]]["origin"] == "archive" and not sources[last["id"]]["measurement_id"]
    with session_scope() as s:
        s.query(KeptAnalysis).delete()


# ---------------------------------------------------------------- entries


@pytest.mark.usefixtures("entra")
def test_entries_are_connected_by_what_they_name(two):
    ann, _ = two
    code = add(ann, kind="rule", title="Wake-up", text="After U0100, look at BMS_Volt first.")
    case = add(ann, **CASE | {"title": "No start", "cause": "Bad ground of the BMS. It was loose.",
                              "not_it": "Empty battery: 12.6 V", "fix": "Clean the ground",
                              "symptom": "U0100 is stored"})  # fmt: skip
    learn()
    x = cause(ann, "Bad ground of the BMS")
    assert x["name"] == "Bad ground of the BMS"
    assert linked(x, "fix") == {"Clean the ground": "confirmed"}
    assert linked(x, "cause") == {"Empty battery": "ruled_out"}
    assert linked(x, "symptom") == {"U0100 is stored": "confirmed"}
    assert {y["name"]: y["relation"] for y in x["links"]} == {
        "Clean the ground": "is solved by", "Empty battery": "in contrast to",
        "U0100 is stored": "causes", "U0100": "is seen in",
    }  # fmt: skip
    fix = get(ann, "/thing", kind="fix", key=extraction.key_of("fix", "Clean the ground"))
    said = {y["name"]: y["relation"] for y in fix["links"]}
    assert said["Bad ground of the BMS"] == "solves"
    with session_scope() as s:
        space = s.get_one(Knowledge, case).workspace_id
        (line,) = View(s, None, space).told("What does U0100 mean?", (), None)
        assert line.startswith("- U0100 shows “Bad ground of the BMS”, solved by “Clean the")
    # After the problem came back, this fix is no solution until somebody has looked at it.
    fix = f"{API}/hub/{case}/attempts?workspace={me(ann)}"
    seen = ann.get(fix).json()["seen"]
    assert ann.post(fix, json={"seen": seen, "result": "back"}).status_code == 204
    with session_scope() as s:
        (line,) = View(s, None, space).told("What does U0100 mean?", (), None)
        assert "came back after its fix" in line and "solved by" not in line
    dtc = get(ann, "/thing", kind="code", key="u0100")
    assert {y["id"] for y in dtc["sources"]} == {code, case}
    assert [y["id"] for y in get(ann, f"/related/{code}")] == [case]
    # A word that looks like a signal is only one when a recording or a case says so.
    assert "BMS_Volt" not in [y["name"] for y in dtc["links"]]
    # In other words, and in German
    add(ann, **CASE | {"title": "Again", "cause": "The BMS ground is bad"})
    learn()
    assert cause(ann, "The BMS ground is bad")["total"] == 2, "the same words are the same cause"
    assert [y["name"] for y in get(ann, text="ground", kind="cause")["things"]] != []
    # Outdated ones do not count, at once.
    ann.post(f"{KNOWLEDGE}/marks", json={"ids": [code], "outdated": True})
    assert get(ann, "/thing", kind="code", key="u0100")["total"] == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Brake_Pressure rises late.", ["Brake_Pressure"]),
        ("Brake_PressureRear rises late.", ["Brake_Pressure", "Lane_Angle"]),
        ("It rises late", ["Brake_Pressure", "Lane_Angle"]),
    ],
)
def test_a_step_that_compares_many_signals(text, expected):
    assert extraction._telling(["Brake_Pressure", "Lane_Angle"], text) == expected


@pytest.mark.usefixtures("entra")
def test_other_teams_only_see_what_is_published(two):
    ann, bob = two
    text = {"title": "Gateway sleeps", "cause": "Wake line is broken", "symptom": "C1234 appears"}
    case = add(ann, **CASE | text, sharing="auto")
    with session_scope() as s:  # from its recording, and not in its text
        s.get_one(Knowledge, case).evidence = {
            "steps": [{"title": "Secret method"}], "places": [],
            "code": [{"project": "Secret project", "version": "9.1"}],
            "signals": [{"name": "SecretSignal_1", "group": "", "source": "", "origin": ""}],
        }  # fmt: skip
    learn()
    mine = cause(ann, "Wake line is broken")
    assert "SecretSignal_1" in linked(mine, "signal")
    assert linked(mine, "method") == {"Secret method": "confirmed"}
    assert linked(mine, "version") == {"Secret project 9.1": "confirmed"}
    seen = cause(bob, "Wake line is broken")
    assert [(y["id"], y["local"]) for y in seen["sources"]] == [(case, False)]
    assert linked(seen, "signal") == {} and "Secret" not in str(seen)
    assert "Secret" not in str(get(bob, text="secret"))
    with session_scope() as s:
        user = s.get_one(User, me(bob))
        (line,) = View(s, user, user.id).told("C1234", ("component=Gateway",), None)
        assert "Secret" not in line
    get(bob, "/thing", 404, kind="signal", key="secretsignal_1")
    ann.put(f"{API}/hub/{case}/sharing", json={"mode": "local"})
    get(bob, "/thing", 404, kind="cause", key=extraction.key_of("cause", "Wake line is broken"))
    with session_scope() as s:
        space = s.get_one(Knowledge, case).workspace_id
    get(bob, "/thing", 404, kind="cause", key="x", workspace=space)


def test_one_that_cannot_be_read_does_not_stop_the_others(client, monkeypatch):
    learn()
    real = extraction._of_entry

    def broken(s, x):
        if x.title == "Broken":
            raise ValueError("Broken")
        return real(s, x)

    monkeypatch.setattr(extraction, "_of_entry", broken)
    bad = add(client, kind="rule", title="Broken", text="P0001")
    good = add(client, kind="rule", title="Good", text="P0002")
    assert extraction.fill(5) == 1
    assert extraction.fill(5) == 0
    assert get(client, "/thing", kind="code", key="p0002")["sources"][0]["id"] == good
    client.post(f"{KNOWLEDGE}/remove", json={"ids": [bad, good]})


# ---------------------------------------------------------------- contradictions


@pytest.mark.parametrize(
    ("a", "b", "clashes"),
    [
        (LOW["text"], HIGH["text"], True),
        (LOW["text"], "The pantograph contact voltage during docking is at least 9000 mV.", False),
        (LOW["text"], "The window shall close within 9 s.", False),
        ("The horn shall sound within 100 ms.", "The horn shall sound within 0.1 s.", False),
        ("The door opens at 5 km/h.", "The door never opens above 3 km/h.", True),
        ("The voltage must not be below 9 V.", "The voltage must not exceed 16 V.", False),
        ("Die Spannung muss mindestens 9 V sein.", "Die Spannung darf höchstens 8,5 V sein.", True),
        ("启动时电池电压不低于9V。", "启动时电池电压不低于11V。", True),
        ("The brake light is on when the pedal is pressed.",
         "The brake light is not on when the pedal is pressed.", True),
        ("The radar shall not be blocked.", "Do not press the pedal.", False),
    ],
)  # fmt: skip
def test_rules_that_need_no_ai(a, b, clashes):
    assert bool(clash.between(a, b)) == bool(clash.between(b, a)) == clashes


@pytest.mark.usefixtures("entra")
def test_two_limits_and_the_decision_of_a_person(two):
    ann, bob = two
    low = add(ann, **LOW, sharing="local")
    high = add(ann, **HIGH, sharing="local")
    learn()
    (x,) = get(ann, "/conflicts")
    assert x["kind"] == "possible" and "above 9 V" in x["why"] and "above 11 V" in x["why"]
    assert {y["id"]: y["says"] for y in x["sides"]} == {low: LOW["text"], high: HIGH["text"]}
    assert get(bob, "/conflicts") == []
    where = f"{G}/conflicts/{x['id']}"
    assert bob.put(where, json={"note": "Mine"}).status_code == 404
    assert ann.put(where, json={"note": " "}).status_code == 400

    def told():
        with session_scope() as s:
            space = s.get_one(Knowledge, low).workspace_id
            tools = Context.__new__(Context)
            tools.s, tools.workspace_id, tools.hub_user = s, space, None
            tools.tags, tools.domains, tools.without = [], [], None
            tools.where, tools.may_see = "", lambda _: True
            return search_knowledge(tools, "pantograph docking").text

    assert "It may contradict the rule “Docking limit”" in told()
    assert ann.put(where, json={"note": "11 V is for the 48 V system"}).status_code == 204
    assert "both are right: 11 V is for the 48 V system" in told()
    # It stays decided while the texts are the same, whatever else is changed.
    ann.put(f"{API}/hub/{low}/sharing", json={"mode": "review"})
    learn()
    (x,) = get(ann, "/conflicts", entry=low)
    assert x["note"] and x["by"]
    # Another text needs another decision.
    ann.put(f"{KNOWLEDGE}/{high}", json=HIGH | {"text": HIGH["text"].replace("11", "12")})
    assert get(ann, "/conflicts") == [], "nobody has compared the new text yet"
    learn()
    (x,) = get(ann, "/conflicts")
    assert x["note"] is None and "12 V" in x["why"]
    ann.post(f"{KNOWLEDGE}/marks", json={"ids": [low], "outdated": True})
    assert get(ann, "/conflicts") == []


@pytest.mark.usefixtures("entra")
def test_other_versions_do_not_contradict(two):
    ann, _ = two
    add(ann, **LOW, tags=["Release 4"], sharing="local")
    add(ann, **HIGH, tags=["Release 5"], sharing="local")
    learn()
    assert get(ann, "/conflicts") == []
    add(ann, **HIGH | {"title": "For all"}, sharing="local")
    learn()
    assert len(get(ann, "/conflicts")) == 1


@pytest.mark.usefixtures("entra")
def test_one_case_has_ruled_out_the_cause_of_the_other(two):
    ann, _ = two
    same = {"symptom": "The radar loses its target in the rain"}
    add(ann, **CASE | same | {"title": "A", "cause": "Water in the radar plug"}, sharing="local")
    add(ann, **CASE | same | {"title": "B", "cause": "Old software",
                              "not_it": "Water in the radar plug: it was dry"},
        sharing="local")  # fmt: skip
    learn()
    (x,) = get(ann, "/conflicts")
    assert "ruled it out" in x["why"]
    assert all(y["contradicted"] for y in cause(ann, "Water in the radar plug")["sources"])
    assert {y["title"]: y["says"] for y in x["sides"]} == {
        "A": "Water in the radar plug", "B": "Water in the radar plug: it was dry"}  # fmt: skip


@pytest.mark.usefixtures("entra")
def test_a_published_entry_of_another_team(two):
    ann, bob = two
    theirs = add(ann, **LOW, sharing="auto")
    add(bob, **HIGH, sharing="local")
    learn()
    (x,) = get(bob, "/conflicts")
    assert {y["id"]: y["local"] for y in x["sides"]}[theirs] is False
    assert get(ann, "/conflicts") == [], "the entry of the other team is not published"
    ann.put(f"{API}/hub/{theirs}/sharing", json={"mode": "local"})
    assert get(bob, "/conflicts") == [] and LOW["text"] not in str(get(bob, "/conflicts"))


def pair(entry="K1", verdict="contradiction", new=HIGH["text"], other=LOW["text"], why="9 or 11 V"):
    return {"entry": entry, "verdict": verdict, "new_says": new, "entry_says": other, "why": why}


@pytest.mark.usefixtures("entra")
def test_the_ai_has_to_quote_both(two, endpoint, monkeypatch):
    monkeypatch.setattr(sorting, "sort_new", lambda *_: None)
    ann, _ = two
    low = add(ann, **LOW, sharing="local")
    learn()
    assert endpoint.asked == [], "there is nothing to compare it with"
    endpoint.says({"pairs": [pair(), pair("K9"), pair("K1", "unclear")]})
    high = add(ann, **HIGH, sharing="local")
    learn()
    (x,) = get(ann, "/conflicts")
    assert (x["kind"], x["why"]) == ("contradiction", "9 or 11 V")
    assert "The new entry: rule “Docking limit”" in endpoint.question()

    # What it has made up is left out, and only what the rules have found stays.
    endpoint.says({"pairs": [pair(new="At least 48 V")]})
    ann.put(f"{KNOWLEDGE}/{high}", json=HIGH | {"title": "Again"})
    learn()
    (x,) = get(ann, "/conflicts")
    assert x["kind"] == "possible" and "48 V" not in str(x)

    # It counts more than the rules, also when these compare the other entry later.
    endpoint.says({"pairs": [pair(verdict="none")]})
    ann.put(f"{KNOWLEDGE}/{high}", json=HIGH | {"title": "They fit"})
    learn()
    with session_scope() as s:
        s.query(Extraction).filter_by(source=low).update({"compare": "rules"})
    learn()
    assert get(ann, "/conflicts") == []

    # Without an answer of the AI, the rules count.
    endpoint.says(500, 500)
    ann.put(f"{KNOWLEDGE}/{high}", json=HIGH | {"title": "Once more"})
    learn()
    (x,) = get(ann, "/conflicts")
    assert x["kind"] == "possible"


@pytest.mark.usefixtures("entra")
def test_older_entries_do_not_ask_the_ai_by_themselves(two, endpoint, monkeypatch):
    monkeypatch.setattr(sorting, "sort_new", lambda *_: None)
    (ann, _), (bob, bobs) = person("Old"), person("Viewer")
    space = create(ann, "Old one")
    ids = [add(ann, **x, sharing="local", space=space) for x in (LOW, HIGH)]
    with session_scope() as s:
        for i in ids:
            s.get_one(Knowledge, i).updated_at = utcnow() - timedelta(days=30)
    learn()
    assert endpoint.asked == [] and len(get(ann, "/conflicts", workspace=space)) == 1
    share(ann, space, bobs)
    again = f"{G}/conflicts/compare"
    assert bob.post(again, params={"workspace": space}).status_code == 403
    endpoint.says({"pairs": []}, {"pairs": []})
    r = ann.post(again, params={"workspace": space})
    assert r.json() == 2 and get(ann, workspace=space)["comparing"] == 2
    learn()
    assert len(endpoint.asked) == 2 and get(ann, "/conflicts", workspace=space) == []
