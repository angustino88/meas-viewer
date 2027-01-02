"""Which part of the vehicle an entry of the knowledge is about. Nobody has to choose it."""

import pytest
from conftest import wait_for
from sqlalchemy import select
from test_assistant import FINISH, action, ask, clean, report, run  # noqa: F401
from test_auth import entra  # noqa: F401
from test_collecting import confirm, lesson
from test_evidence import CAUSE, DRAFT, KNOWLEDGE, brake, read, talk  # noqa: F401
from test_knowledge import add, send
from test_workspaces import create, me, person, share

from app.agent import collecting
from app.core.db import session_scope
from app.domain.models import Knowledge, User, Workspace
from app.knowledge import domains, entries, reading, sorting
from app.knowledge.contract import GENERAL
from app.llm import ai, ai_tokens
from app.services import workspaces

BRAKES, BATTERY, GENERAL = "Chassis and brakes", "Battery and charging", GENERAL
USUAL = [*domains.USUAL, GENERAL]
CASE = {"kind": "case", "symptom": "The sensor reports a fault", "cause": "Low voltage"}


@pytest.fixture(autouse=True)
def usual(client):
    """The list as it is in a new workspace"""
    yield
    for x in client.get(KNOWLEDGE).json():
        client.delete(f"{KNOWLEDGE}/{x['id']}")
    change(client, *[(x, x) for x in domains.USUAL])


def write(b, status=201, project=None, **body):
    params = {"workspace": project} if project else {}
    r = b.post(KNOWLEDGE, json={"kind": "rule", "text": "A limit", **body}, params=params)
    assert r.status_code == status, r.text
    return r.json()


def now(b, project=None):
    """The list, and how many entries each of them has"""
    x = b.get(f"{KNOWLEDGE}/summary", params={"workspace": project} if project else {}).json()
    counts = {y["name"]: y["count"] for y in x["domains"] if y["count"]}
    return [y["name"] for y in x["domains"]], counts | (
        {None: x["unsorted"]} if x["unsorted"] else {}
    )


def change(b, *names, status=204, project=None):
    body = {"domains": [{"name": x, "was": was} for x, was in names]}
    params = {"workspace": project} if project else {}
    r = b.put(f"{KNOWLEDGE}/domains", json=body, params=params)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def mark(b, x, domain, status=204):
    r = b.post(f"{KNOWLEDGE}/marks", json={"ids": [x["id"]], "domain": domain})
    assert r.status_code == status, r.text


def propose(b, *entries, status=200, project=None):
    params = {"workspace": project} if project else {}
    body = {"ids": [x["id"] for x in entries]}
    r = b.post(f"{KNOWLEDGE}/domains/propose", json=body, params=params)
    assert r.status_code == status, r.text
    return r.json()


def sorted_as(*domains_):
    return {"entries": [{"entry": f"K{n}", "domain": x} for n, x in enumerate(domains_, 1)]}


# ---------------------------------------------------------------- the list, and one click


def test_each_workspace_has_its_own_list(client):
    assert now(client) == (USUAL, {})
    x = write(client, title="A", domain="chassis  AND brakes")  # written as in the list
    assert x["domain"] == BRAKES and now(client)[1] == {BRAKES: 1}
    assert write(client, title="B", domain="Hydraulics", status=409)
    # A new name moves the entries, and what is gone leaves them without one. No date changes.
    other = write(client, title="C", domain=BATTERY)
    change(client, ("Battery", BATTERY), ("Chassis", BRAKES), (" Heat  pump ", None))
    assert now(client)[0] == ["Battery", "Chassis", "Heat pump", GENERAL]
    assert (read(client, x)["domain"], read(client, other)["domain"]) == ("Chassis", "Battery")
    assert read(client, x)["updated_at"] == x["updated_at"]
    change(client, ("Chassis", "Battery"), ("Battery", "Chassis"))  # they change their names
    assert (read(client, x)["domain"], read(client, other)["domain"]) == ("Battery", "Chassis")
    change(client, ("Battery", "Battery"))
    assert now(client) == (["Battery", GENERAL], {"Battery": 1, None: 1})


def test_a_list_can_be_wrong(client):
    assert "twice" in change(client, ("A", None), ("a", None), status=400)["detail"]
    assert "twice" in change(client, ("general", None), status=400)["detail"]
    assert "name" in change(client, (" ", None), status=400)["detail"]
    assert "40" in change(client, ("x" * 41, None), status=400)["detail"]
    assert "20" in change(client, *[(f"D{n}", None) for n in range(21)], status=400)["detail"]
    assert now(client)[0] == USUAL
    change(client)  # nobody needs them
    assert now(client)[0] == [GENERAL]


def test_one_click_corrects_it(client):
    x = write(client, title="A", domain=BRAKES)
    later = write(client, title="B", domain=BATTERY)
    mark(client, x, "Powertrain")
    assert read(client, x)["domain"] == "Powertrain"
    # The rest of the entry has not changed, so it does not come first in the list.
    assert [y["id"] for y in client.get(KNOWLEDGE).json()] == [later["id"], x["id"]]
    mark(client, x, "Hydraulics", 409)
    # Who changes the text, and says nothing about the domain, keeps it.
    body = {"kind": "rule", "title": "A", "text": "Another limit"}
    assert client.put(f"{KNOWLEDGE}/{x['id']}", json=body).json()["domain"] == "Powertrain"


def test_only_who_can_edit(client, entra):  # noqa: F811
    ann, _ = person("Ann")
    ben, ben_name = person("Ben")
    project = create(ann)
    share(ann, project, ben_name)
    x = write(ann, title="A", domain=BRAKES, project=project)
    assert now(ben, project)[1] == {BRAKES: 1} and read(ben, x)["domain"] == BRAKES
    change(ben, ("Other", BRAKES), status=403, project=project)
    mine = {"ids": [x["id"]], "domain": BATTERY}
    assert (
        ben.post(f"{KNOWLEDGE}/marks", json=mine, params={"workspace": project}).status_code == 403
    )
    change(ann, ("Other", BRAKES), project=project)
    assert now(ann, project)[0] == ["Other", GENERAL] and now(ann)[0] == USUAL


# ---------------------------------------------------------------- the AI says it


def test_a_case_with_one_click_has_one(client, blf, endpoint, monkeypatch):  # noqa: F811
    monkeypatch.setattr(collecting, "complete", lambda *_: None)
    m = blf["id"]
    rule = {"kind": "rule", "title": "Brake first", "text": "It is so", "evidence": ["E1"]}
    given = [
        rule | {"domain": "battery and charging"},
        rule | {"title": "Other", "domain": "No idea"},
    ]
    endpoint.says(
        action("find_events", conditions=[brake(signal="BrakeActive")]), FINISH,
        report(causes=[CAUSE], domain="chassis and brakes", learned=given),
    )  # fmt: skip
    a = run(client, m, ask(client, m))
    assert "Domains of the knowledge: ADAS; Chassis and brakes;" in endpoint.question()
    assert a["result"]["domain"] == BRAKES
    assert [x["domain"] for x in a["result"]["learned"]] == [BATTERY, GENERAL]  # not clear
    listed = client.get(f"{KNOWLEDGE}/overview").json()["learned"]
    assert {x["title"]: x["domain"] for x in listed} == {"Brake first": BATTERY, "Other": GENERAL}
    kept = lesson(client, a, 0, True)["entry"]
    assert client.get(f"{KNOWLEDGE}/{kept}").json()["domain"] == BATTERY
    assert confirm(client, a, cause_number=0)["domain"] == BRAKES


def test_a_domain_that_is_gone_is_not_used(client, blf, endpoint, monkeypatch):  # noqa: F811
    monkeypatch.setattr(collecting, "complete", lambda *_: None)
    endpoint.says(FINISH, FINISH, report(causes=[CAUSE], domain=BRAKES))
    a = run(client, blf["id"], ask(client, blf["id"]))
    change(client, ("Battery", BATTERY))
    assert confirm(client, a, cause_number=0)["domain"] is None


def test_the_draft_says_it_too(client, talk, endpoint):  # noqa: F811
    more = [{**DRAFT["more"][0], "domain": BATTERY}, DRAFT["more"][1]]
    endpoint.says({**DRAFT, "domain": "CHASSIS AND BRAKES", "more": more})
    r = client.post(f"{KNOWLEDGE}/answers/{talk[1]['id']}/draft", json={"cause_number": 0}).json()
    assert r["case"]["domain"] == BRAKES
    assert [x["domain"] for x in r["more"]] == [BATTERY, GENERAL]


@pytest.mark.parametrize(
    ("said", "chosen", "then"),
    [(BATTERY, None, BATTERY), ("", None, GENERAL), (BATTERY, "Powertrain", "Powertrain")],
)
def test_the_ai_completes_it(client, talk, endpoint, monkeypatch, said, chosen, then):  # noqa: F811
    write_ = collecting.case_draft.write

    def slow(s, user, a, *rest):
        found = write_(s, user, a, *rest)
        if chosen:  # a person was faster
            mark(client, {"id": a.case_id}, chosen)
        return found

    monkeypatch.setattr(collecting.case_draft, "write", slow)
    endpoint.says(DRAFT | {"domain": said})
    x = read(client, confirm(client, talk[1], cause_number=0))
    assert (x["title"], x["domain"]) == (DRAFT["title"], then)


def test_what_somebody_types_is_sorted_afterwards(client, endpoint):
    endpoint.says(sorted_as("powertrain"))
    x = write(client, title="Oil pressure", text="At least 1 bar. P0520 says that it is lower")
    assert x["domain"] is None  # nobody has waited for it
    then = read(client, x)
    assert then["domain"] == "Powertrain" and then["updated_at"] == x["updated_at"]
    assert "K1: rule “Oil pressure”\nAt least 1 bar. P0520" in endpoint.question()
    # Who has chosen one is not corrected, and it is not asked again.
    write(client, title="B", domain=BRAKES)
    body = {"kind": "rule", "title": "Oil pressure", "text": "At least 2 bar"}
    assert client.put(f"{KNOWLEDGE}/{x['id']}", json=body).json()["domain"] == "Powertrain"
    assert len(endpoint.asked) == 1


def test_it_tries_again_while_the_ai_is_busy(client, endpoint, monkeypatch):
    waited = []
    monkeypatch.setattr(ai.time, "sleep", waited.append)
    for _ in range(8):
        ai._free.acquire()
    try:
        x = write(client, title="A")
    finally:
        for _ in range(8):
            ai._free.release()
    assert waited == [ai.PAUSE] * (ai.TRIES - 1)
    assert read(client, x)["domain"] is None and now(client)[1] == {None: 1}


def test_documents_are_sorted_when_they_are_read(client, endpoint, monkeypatch):
    monkeypatch.setattr(reading, "send", lambda: None)
    text = b"# Cells\nThe cells need 3 V.\n# Charging\nBelow 45 C."
    sent = [
        send(client, "Cells.md", text),
        send(client, "Rack.txt", b"Rack", domain="Powertrain"),
        send(client, "Hello.txt", b"Hello"),
    ]
    endpoint.says(sorted_as(BATTERY, BATTERY))
    reading.read_waiting()
    wait_for(lambda: None not in now(client)[1])
    assert [read(client, x)["domain"] for x in sent] == [BATTERY, "Powertrain", BATTERY]
    assert "K1: document “Cells”\nChapters: Cells\nThe cells need" in endpoint.question()
    assert "Rack" not in endpoint.question()


def test_documents_of_somebody_with_an_own_token_wait(client, endpoint, monkeypatch):
    asked = []
    monkeypatch.setattr(sorting, "_send", lambda ids, _: asked.append(ids))
    monkeypatch.setattr(reading, "send", lambda: None)
    x = send(client, "Cells.txt", b"Cells")
    reading.read_waiting()
    assert asked == [[x["id"]]]
    # A worker cannot open the token, and must not use the key of the server without saying so.
    monkeypatch.setattr(ai_tokens, "server_pays", lambda _user: False)
    send(client, "Rack.txt", b"Rack")
    reading.read_waiting()
    assert len(asked) == 1 and now(client)[1] == {None: 2}


def test_the_ai_proposes_and_a_person_saves(client, endpoint):
    entries = [write(client, title=x, domain=GENERAL) for x in ("A", "B", "C")]
    said = {"entries": [
        {"entry": "k2", "domain": BATTERY}, {"entry": "K1", "domain": "Something"},
        {"entry": "K9", "domain": BRAKES},
    ]}  # fmt: skip
    endpoint.says(said)
    found = propose(client, *entries, {"id": "gone"})
    assert sorted(found.values()) == sorted([BATTERY, GENERAL])  # and nothing for the third one
    assert now(client)[1] == {GENERAL: 3}
    assert (
        "At most 40" in propose(client, *[{"id": str(n)} for n in range(41)], status=400)["detail"]
    )
    # With nothing to choose from, nobody asks.
    change(client)
    assert set(propose(client, *entries).values()) == {GENERAL} and len(endpoint.asked) == 1


def test_only_what_is_in_this_workspace(client, endpoint, entra):  # noqa: F811
    ann, _ = person("Ann")
    ben, ben_name = person("Ben")
    project = create(ann)
    share(ann, project, ben_name)
    x = write(ann, title="Secret", domain=GENERAL, project=project)
    propose(ben, x, status=403, project=project)
    assert propose(ben, x) == {} and endpoint.asked == []


def test_without_an_ai(client):
    x = write(client, title="A")
    assert x["domain"] is None and now(client)[1] == {None: 1}
    propose(client, x, status=404)
    a = add(client, "A.txt", b"Tire")
    assert a["domain"] is None


# ---------------------------------------------------------------- the assistant finds others too


def found(domain, text="sensor fault voltage", most=3, **more):
    with session_scope() as s:
        newest = select(Knowledge.workspace_id).order_by(Knowledge.updated_at.desc())
        workspace_id = s.scalar(newest.limit(1))
        hits = entries.search(s, workspace_id, text, most, for_ai=True, domain=domain, **more)
        return [x.entry.title for x in hits]


def test_the_own_domain_comes_first_and_others_are_still_found(client):
    for n in range(4):
        write(client, **CASE, title=f"Brake {n}", domain=BRAKES)
    write(client, **CASE, title="Everywhere", domain=GENERAL)
    write(client, **CASE, title="Battery sensor fault voltage", domain=BATTERY)
    assert found(None)[0] == "Battery sensor fault voltage"
    # Its title fits best, but it is about something else. It has the last place.
    first = found(BRAKES)
    assert [x.split()[0] for x in first] == ["Brake", "Brake", "Battery"]
    assert found(BATTERY)[0] == "Battery sensor fault voltage"
    assert found(GENERAL) == found(None)  # it is for all of them
    assert "Everywhere" in found(BRAKES, most=6)
    # People can look into one of them only.
    r = client.get(f"{KNOWLEDGE}/search", params={"text": "voltage", "domain": BATTERY}).json()
    assert [x["entry"]["title"] for x in r] == ["Battery sensor fault voltage"]


def test_when_only_another_domain_knows_it(client):
    write(client, title="Radar", text="It needs 11 V", domain=BATTERY)
    assert found(BRAKES, "radar") == ["Radar"]


def test_the_assistant_says_where_it_looks(client, blf, endpoint):  # noqa: F811
    write(client, **CASE, title="Radar fault", domain=BATTERY, tags=["Model A"])
    write(client, **CASE, title="Brake fault", domain=GENERAL)
    endpoint.says(
        action("search_knowledge", text="fault", domain="battery AND charging"),
        action("search_knowledge", text="fault", domain="Strange"),
        *(FINISH, report()),
    )
    a = run(client, blf["id"], ask(client, blf["id"]))
    first, second = a["steps"][:2]
    assert first["detail"] == f"fault, first in {BATTERY}" and second["detail"] == "fault"
    assert "case “Radar fault” (Battery and charging, Model A):" in first["text"]
    assert "“Brake fault”:" in first["text"]  # nothing is said about General


def test_another_team_gets_the_list_too(client, entra):  # noqa: F811
    ann, ann_name = person("Ann")
    ben, _ = person("Ben")
    change(ann, ("Brakes", BRAKES))
    x = write(ann, title="A", domain="Brakes")
    with session_scope() as s:
        w = s.get_one(Workspace, s.get_one(Knowledge, x["id"]).workspace_id)
        user = s.scalar(select(User).where(User.username == ann_name))
        new = workspaces.give_to(s, w, s.get_one(User, me(ben)).in_team.team, user).id
        s.commit()
    assert now(ann, new) == (["Brakes", GENERAL], {"Brakes": 1})
    assert now(ann)[0] == USUAL
