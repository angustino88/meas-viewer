"""Skills of the assistant: those that come with Meadas, and those that people write."""

import json
import re
from pathlib import Path

import pytest
import yaml
from conftest import API, upload_ready
from test_assistant import FINISH, action, ask, clean, report, run, step, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_kept_analyses import removed
from test_source_code import allowed, code, drives  # noqa: F401
from test_workspaces import create, me, person, share

from app.agent import steps, tools
from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Workspace
from app.knowledge import skill_texts, skills
from app.knowledge.skill_texts import State
from app.services import code_in_answers
from app.services.errors import ServiceError

SKILLS, KNOWLEDGE = f"{API}/skills", f"{API}/knowledge"
TEMPLATE = Path(__file__).parents[2] / "frontend/src/features/assistant/skill-template.md"
BRAKE = {
    "kind": "skill",
    "title": "Soft pedal",
    "when": "The pedal feels soft, or the pressure rises late.",
    "needs": "The pedal and the pressure",
    "steps": "1. **Search events** where the pedal is pressed.\n2. Look at **Usual values**.",
    "decide": "Late pressure with a normal pedal is air in the line.",
    "avoid": "A cold car is slower.",
    "domain": "General",  # else the AI is asked for it
}
USUAL = "signal-plausibility"
TITLE = skills.built_in()[USUAL].title


@pytest.fixture(autouse=True)
def all_on(client):
    """As it is in a new workspace"""
    yield
    with session_scope() as s:
        s.get_one(Workspace, me(client)).skills_off = None


def write(b, status=201, project=None, x=None, **more):
    params = {"workspace": project} if project else {}
    body = {**BRAKE, **more}
    r = b.put(f"{KNOWLEDGE}/{x['id']}", json=body) if x else None
    r = r or b.post(KNOWLEDGE, json=body, params=params)
    assert r.status_code == (200 if x and status == 201 else status), r.text
    return r.json()


def listed(b, project=None):
    r = b.get(SKILLS, params={"workspace": project} if project else {})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["skills"]}


def switch(b, name, on, status=204, project=None):
    params = {"workspace": project} if project else {}
    r = b.put(f"{SKILLS}/{name}", json={"on": on}, params=params)
    assert r.status_code == status, r.text


def send(b, text, status=201, name="SKILL.md", project=None):
    data = text if isinstance(text, bytes) else text.encode()
    params = {"workspace": project} if project else {}
    r = b.post(f"{KNOWLEDGE}/skills", files={"file": (name, data)}, params=params)
    assert r.status_code == status, r.text
    return r.json()


def one(b, mid, endpoint, *answers, **body):
    """An analysis with these answers of the AI, until it is finished"""
    endpoint.says(*answers)
    a = run(b, mid, ask(b, mid, **body))
    assert a["state"] == "done", a["error"]
    return a


def use(title):
    return action("use_skill", text=title)


# ---------------------------------------------------------------- those that come with Meadas


@pytest.mark.parametrize("name", skills.built_in())
def test_a_skill_of_meadas(name):
    x = skills.built_in()[name]
    text = (skills.FOLDER / f"{name}.md").read_text("utf-8")
    # Other tools read them too, so the head has to be real YAML.
    head = yaml.safe_load(text.split("---")[1])
    assert head["name"] == name and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)
    assert (head["title"], head["description"]) == (x.title, x.texts["when"])
    assert head["area"] == x.area and x.area in skill_texts.AREAS
    assert all(x.texts.values()), "every part is there"
    assert sum(map(len, x.texts.values())) <= skill_texts.MOST_LETTERS
    assert len(x.texts["when"]) <= skill_texts.MOST_WHEN
    # What is bold in the steps is a step of the assistant, with the name that people see.
    possible = tools.possible(x.area == skill_texts.CODE, True, False, required=True).values()
    bold = set(re.findall(r"\*\*(.+?)\*\*", x.texts["steps"]))
    assert bold and bold <= set(possible), bold - set(possible)
    of_code = {tools.title(y) for y in code_in_answers.STEPS}
    assert bool(bold & of_code) == (x.area == skill_texts.CODE)


def test_every_skill_of_meadas_has_an_own_title():
    titles = {x.title.casefold() for x in skills.built_in().values()}
    assert len(titles) == len(skills.built_in()) >= 16
    areas = [x.area for x in skills.built_in().values()]
    assert areas.count(skill_texts.RECORDING) >= 8 and areas.count(skill_texts.CODE) >= 4


# ---------------------------------------------------------------- in an analysis


def test_the_ai_uses_a_skill(client, blf, endpoint):
    text = f"“{TITLE.upper()}.”"  # small models do not copy it exactly
    evidence = [{"title": "Sensor", "likelihood": "high", "evidence": ["E1"]}]
    a = one(
        client, blf["id"], endpoint,
        use(text), action("find_signals", text="brake"), use(TITLE), FINISH,
        report(causes=evidence, advice=[{"kind": "test", "text": "Look", "evidence": ["E1, E2"]}]),
    )  # fmt: skip
    first, _, again = a["steps"]
    assert first["title"] == "Use a skill" and first["detail"] == TITLE
    source = {"name": "Skill", "id": USUAL, "kind": "skill", "title": TITLE, "page": None,
              "part": 0, "builtin": True}  # fmt: skip
    assert first["sources"] == [source]
    assert "How to decide:\n" in first["text"] and "“Statistics” is statistics" in first["text"]
    assert "You have this skill already, see E1." in again["text"] and not again["sources"]
    # At first the AI only knows when to use each of them, and nothing of those for code.
    before = endpoint.question(0)
    assert f"- “{TITLE}”: {skills.built_in()[USUAL].texts['when']}" in before
    assert "How to decide" not in before
    assert skills.built_in()["code-timing"].title not in before
    assert "At most 3 in one question" in endpoint.asked[0]["messages"][0]["content"]
    # Then it has all of it in every step and for the report, but only once.
    for i in range(1, 5):
        asked = endpoint.question(i)
        assert asked.count(first["text"]) == 1
        assert f"Skills in use: E1 ({TITLE}). Go on as they say." in asked
    # It does not cost a step, and says nothing about the recording.
    assert a["most_steps"] == steps.MOST_STEPS + 1
    assert "Actions left before the report: 12" in endpoint.question(1)
    cause = a["result"]["causes"][0]
    assert cause["evidence"] == [] and cause["likelihood"] == "low"
    assert a["result"]["advice"][0]["evidence"] == ["E2"]


def test_it_stays_complete_when_there_is_no_room(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 8000)
    long = {"steps": "Look at everything. " * 170, "when": "Always."}
    x = write(client, title="Long", **long)
    find = [action("find_signals", text=t) for t in ("speed", "brake", "torque")]
    a = one(client, blf["id"], endpoint, use("Long"), *find, use(TITLE), FINISH, report())
    assert a["steps"][0]["text"] in endpoint.question()
    assert a["steps"][0]["sources"][0]["id"] == x["id"]
    assert not a["steps"][0]["sources"][0]["builtin"]
    assert "no room for another skill" in a["steps"][-1]["text"], "half of it is for the results"
    assert a["steps"][-2]["text"] in endpoint.question(), "the newest result is there"


def test_not_too_many_of_them(client, blf, endpoint):
    titles = [x.title for x in skills.built_in().values() if x.area == skill_texts.RECORDING]
    a = one(client, blf["id"], endpoint, *map(use, titles[:4]), use("Nothing"), FINISH, report())
    *used, fourth, unknown = a["steps"]
    assert all(x["sources"] for x in used) and len(used) == skill_texts.MOST_AT_ONCE
    assert "no room" in fourth["text"] and "no such skill" in unknown["text"]
    assert a["most_steps"] == steps.MOST_STEPS + 3, "one that it has not got costs a step"


def test_without_any_skill_the_ai_is_not_told_of_them(client, blf, endpoint):
    for name in skills.built_in():
        switch(client, name, False)
    a = one(client, blf["id"], endpoint, use(TITLE), FINISH, report())
    assert "no such skill" in a["steps"][0]["text"]
    assert "use_skill" not in json.dumps(endpoint.asked[0])


def test_skills_for_source_code_need_it(client, drives, code, endpoint, allowed):  # noqa: F811
    mid, title = drives["roadworks"], skills.built_in()["code-why-this-state"].title
    r = client.post(url(mid), json={"question": "Why?", "skill": "code-why-this-state"})
    assert r.status_code == 400 and "needs source code" in r.json()["detail"]
    a = one(client, mid, endpoint, use(title), FINISH, report(), code=code["id"])
    assert f"- “{title}”" in endpoint.question(0)
    assert a["steps"][0]["sources"][0]["id"] == "code-why-this-state"
    assert "is where_set" in a["steps"][0]["text"]
    assert a["most_steps"] == steps.MOST_STEPS + steps.MORE_FOR_CODE + 1
    client.delete(url(mid, a["id"]))


# ---------------------------------------------------------------- those of the people


def test_a_skill_of_the_team(client, blf, endpoint):
    x = write(client)
    assert x["details"] | {"area": "recording", "draft": False} == x["details"]
    there = listed(client)
    mine = there[x["id"]]
    assert next(iter(there)) == x["id"], "the own ones first"
    assert (mine["state"], mine["builtin"], mine["by"]) == ("on", False, "Test")
    assert mine["texts"] == {k: BRAKE[k] for k in skill_texts.FIELDS}
    a = one(client, blf["id"], endpoint, use("Soft pedal"), FINISH, report())
    text = a["steps"][0]["text"]
    assert text.startswith("Skill “Soft pedal”\n\nWhen to use it: The pedal feels soft")
    assert text.endswith("“Search events” is find_events, “Usual values” is usual_values.") or (
        text.endswith("“Usual values” is usual_values, “Search events” is find_events.")
    )


def test_what_a_skill_must_have(client):
    for wrong, why in (
        ({"title": " "}, "title"),
        ({"when": ""}, "when to use it"),
        ({"steps": ""}, "how to do it"),
        ({"when": "x" * 401}, "400 characters"),
        ({"decide": "x" * 6000}, "6,000 letters"),
    ):
        assert why in write(client, 400, **wrong)["detail"]
    assert "area" in json.dumps(write(client, 422, area="car"))
    assert write(client, replaces="nothing-of-meadas")["details"]["replaces"] is None


def test_there_can_be_only_so_many(client, monkeypatch):
    monkeypatch.setattr(skills, "MOST", 1)
    x = write(client)
    assert "1 own skills" in write(client, 409)["detail"]
    assert write(client, x=x, title="Changed")["title"] == "Changed"


def test_a_draft_is_only_used_when_a_person_wants_it(client, blf, endpoint):
    x = write(client, draft=True)
    assert listed(client)[x["id"]]["state"] == "draft"
    assert client.get(f"{KNOWLEDGE}/summary").json()["sets"] == [{"tags": [], "count": 0}]
    a = one(client, blf["id"], endpoint, use("Soft pedal"), FINISH, report())
    assert "Soft pedal" not in endpoint.question(0) and "no such skill" in a["steps"][0]["text"]

    endpoint.says(action("find_signals", text="brake"), FINISH, report())
    a = ask(client, blf["id"], skill=x["id"])
    (first,) = a["steps"]
    assert (first["id"], first["state"], first["title"]) == ("E1", "waiting", "Use a skill")
    asked = len(endpoint.asked)
    a = step(client, blf["id"], a)
    assert len(endpoint.asked) == asked, "nobody has to ask the AI for this"
    assert a["steps"][0]["detail"] == "Soft pedal" and "Search events" in a["steps"][0]["text"]
    a = run(client, blf["id"], a)
    asked = endpoint.question(asked)
    assert "Result:\nSkill “Soft pedal”" in asked and TITLE not in asked
    assert "The user has chosen this skill." in asked

    # The next question can use it again, and all others.
    endpoint.says(use("Soft pedal"), FINISH, report())
    b = run(client, blf["id"], ask(client, blf["id"], after=a["id"]))
    asked = endpoint.question(-3)
    assert "- “Soft pedal”: The pedal feels soft" in asked and f"- “{TITLE}”" in asked
    assert "1. **Search events**" not in asked, "what is told of the conversation is shorter"
    assert "How to look for such a problem." in asked
    assert b["steps"][0]["id"] == "E3" and "1. **Search events**" in b["steps"][0]["text"]

    client.post(f"{KNOWLEDGE}/marks", json={"ids": [x["id"]], "draft": False})
    assert listed(client)[x["id"]]["state"] == "on"


def test_what_cannot_be_chosen(client, blf, endpoint):
    x = write(client, outdated=True)
    assert listed(client)[x["id"]]["state"] == "outdated"
    switch(client, USUAL, False)
    for skill in (x["id"], USUAL, "nothing"):
        r = client.post(url(blf["id"]), json={"question": "Why?", "skill": skill})
        assert r.status_code == 409 and "no longer used in this workspace" in r.json()["detail"]
    one(client, blf["id"], endpoint, FINISH, report())
    assert "Soft pedal" not in endpoint.question() and TITLE not in endpoint.question()


def test_the_search_of_the_ai_leaves_them_out(client, blf, endpoint):
    """What to do is no fact about a vehicle."""
    write(client)
    a = one(client, blf["id"], endpoint, action("search_knowledge", text="pedal soft pressure"),
            FINISH, report())  # fmt: skip
    first = a["steps"][0]
    assert "knowledge of the team is still empty" in first["text"] and not first["sources"]
    hits = client.get(f"{KNOWLEDGE}/search", params={"text": "pedal soft"}).json()
    assert hits[0]["entry"]["title"] == "Soft pedal", "but people find them"


def test_tags_as_with_the_rest_of_the_knowledge(client, blf, endpoint):
    write(client, tags=["V1"], replaces=USUAL)
    assert listed(client)[USUAL]["state"] == "replaced"
    for tags, team in ((["V1"], True), (["V2"], False), ([], True)):
        one(client, blf["id"], endpoint, FINISH, report(), tags=tags)
        asked = endpoint.question(-2)  # the report does not need the list
        assert ("“Soft pedal” (V1)" in asked) == team, tags
        assert (TITLE in asked) != team, "for other vehicles there is still the one of Meadas"


def test_an_own_version_of_a_skill_of_meadas(client, blf, endpoint):
    x = write(client, replaces=USUAL, draft=True)
    assert listed(client)[USUAL]["state"] == "on", "nobody has finished it yet"
    x = write(client, x=x, replaces=USUAL)
    assert listed(client)[USUAL]["state"] == "replaced"
    one(client, blf["id"], endpoint, FINISH, report())
    assert "Soft pedal" in endpoint.question(-2) and TITLE not in endpoint.question(-2)
    client.delete(f"{KNOWLEDGE}/{x['id']}")
    assert listed(client)[USUAL]["state"] == "on"


def test_switch_one_off_and_on_again(client):
    switch(client, USUAL, False)
    switch(client, "vibration", False)
    states = {k: x["state"] for k, x in listed(client).items()}
    assert [k for k, x in states.items() if x == "off"] == [USUAL, "vibration"]
    switch(client, USUAL, True)
    assert listed(client)[USUAL]["state"] == "on"
    switch(client, "nothing", False, 404)


def test_who_can_change_them(client, blf, endpoint, entra):  # noqa: F811
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    eve, _ = person("Eve")
    project = create(ann)
    share(ann, project, bobs)
    x = write(ann, project=project)
    assert listed(bob, project)[x["id"]]["title"] == "Soft pedal"
    assert x["id"] not in listed(ann), "it is in the other workspace"
    write(bob, 403, project)
    send(bob, "---\nname: x\ndescription: y\n---\nz", 403, project=project)
    switch(bob, USUAL, False, 403, project)
    assert bob.put(f"{KNOWLEDGE}/{x['id']}", json=BRAKE).status_code == 403
    assert bob.get(f"{SKILLS}/{x['id']}/file", params={"workspace": project}).status_code == 200
    for path in ("", f"/{x['id']}/file"):
        assert eve.get(f"{SKILLS}{path}", params={"workspace": project}).status_code == 404
    assert client.get(f"{SKILLS}/{x['id']}/file").status_code == 404
    r = client.post(url(blf["id"]), json={"question": "Why?", "skill": x["id"]})
    assert r.status_code == 409, "of a workspace that this person does not know"


# ---------------------------------------------------------------- as a file


def test_a_skill_as_a_file_and_back(client):
    more = {"tags": ["V1", 'He said "no"'], "area": "code", "replaces": "code-timing"}
    x = write(client, title="Pedal: soft, or not?", domain="General", **more)
    r = client.get(f"{SKILLS}/{x['id']}/file").json()
    assert r["name"] == "pedal-soft-or-not.md"
    head = yaml.safe_load(r["text"].split("---")[1])
    assert head["title"] == "Pedal: soft, or not?" and head["tags"] == more["tags"]
    client.delete(f"{KNOWLEDGE}/{x['id']}")
    y = send(client, r["text"])
    assert y["details"] == x["details"] | {"draft": True}, "nobody here has read it yet"
    for name in ("title", "tags", "domain", "kind"):
        assert y[name] == x[name]


@pytest.mark.parametrize("name", skills.built_in())
def test_a_skill_of_meadas_as_a_file_and_back(client, name):
    r = client.get(f"{SKILLS}/{name}/file").json()
    x = skill_texts.read(r["text"])
    of = skills.built_in()[name]
    assert r["name"] == f"{name}.md"
    assert (x.title, x.area, x.texts) == (of.title, of.area, of.texts)


def test_the_template_to_download(client):
    text = TEMPLATE.read_text("utf-8")
    head = yaml.safe_load(text.split("---")[1])
    x = skill_texts.read(text)
    assert (head["title"], head["description"]) == (x.title, x.texts["when"])
    assert all(x.texts.values()), "every part is there, with the name that Meadas knows"
    assert "#" not in "".join(x.texts.values()), "what is only for people is left out"
    # Its list of steps is the same as next to the form.
    lines = " ".join(line.strip("# ") for line in text.splitlines() if line.startswith("#"))
    every, of_code = re.search(
        r"For all skills: (.+?) Only for source code: (.+?)  ", lines
    ).groups()  # fmt: skip
    steps = client.get(SKILLS).json()["actions"]
    assert every.split(", ") == [y["title"] for y in steps if not y["code"]]
    assert of_code.split(", ") == [y["title"] for y in steps if y["code"]]
    assert set(re.findall(r"\*\*(.+?)\*\*", x.texts["steps"])) <= set(every.split(", "))
    for limit in (skill_texts.MOST_WHEN, skill_texts.MOST_LETTERS):
        assert f"up to {limit:,} letters" in lines
    entry = send(client, text, name="Meadas skill template.md")
    assert entry["title"] == head["title"] and entry["tags"] == [] and entry["details"]["draft"]


def test_a_file_of_another_tool(client):
    """Only the name and the description are the same everywhere."""
    text = """---
name: 'brake-check'
description: >
  Check the brakes. Use it
  when the car needs longer.
allowed-tools: Read
tags:
  - Brakes
  - "V1"
---

# Brake check

Look first.

```
# When to use it
```

## How to decide:

It is slow.
"""
    x = send(client, ("\ufeff" + text.replace("\n", "\r\n")).encode())
    of = x["details"]
    assert x["title"] == "Brake check" and x["tags"] == ["Brakes", "V1"]
    assert of["when"] == "Check the brakes. Use it when the car needs longer."
    assert of["steps"].startswith("# Brake check\n\nLook first.\n\n```\n# When to use it\n```")
    assert of["decide"] == "It is slow." and of["draft"] and of["area"] == "recording"


def test_files_that_are_no_skill(client, monkeypatch):
    for text, status, why in (
        ("Only a text", 400, "no file of a skill"),
        ("---\nname: x\n---\nText", 400, "no file of a skill"),
        ("---\nname: x\ndescription: y\n---\n", 400, "how to do it"),
        ("---\ndescription: y\n---\nText", 400, "Enter a title"),
        (b"\xff\xfe\x00-", 400, "no text file"),
        ("---\nname: x\ndescription: y\n---\n" + "x" * 6000, 400, "6,000 letters"),
        ("x" * (skills.MOST_BYTES + 1), 413, "100 kB"),
    ):
        assert why in send(client, text, status)["detail"]
    assert client.get(KNOWLEDGE).json() == []


def test_a_strange_head_does_no_harm():
    head = '---\nname: !!python/object:os.system x\ndescription: "a\\\nb: [}\n---\nText'
    x = skill_texts.read(head)
    assert x.texts["steps"] == "Text" and x.texts["when"]
    with pytest.raises(ServiceError):
        skill_texts.read("---\n" * 50_000)


# ---------------------------------------------------------------- how much they help


def test_how_often_they_have_helped(client, samples, endpoint):
    m = upload_ready(client, samples / "sample.asc")
    x = write(client)
    cause = report(causes=[{"title": "Air", "likelihood": "low", "evidence": []}])
    answers = [
        one(client, m["id"], endpoint, use("Soft pedal"), use(TITLE), FINISH, cause)
        for _ in range(3)
    ]
    one(client, m["id"], endpoint, FINISH, cause)

    def counts(name):
        of = listed(client)[name]
        return of["answers"], of["solved"], of["named"]

    assert counts(x["id"]) == counts(USUAL) == (3, 0, 0) and counts("vibration") == (0, 0, 0)
    for a, body in zip(answers, ({"cause_number": 0}, {"said": "The pump"}), strict=False):
        endpoint.says(500)  # the texts of the case are not needed here
        r = client.post(f"{KNOWLEDGE}/answers/{a['id']}/confirm", json=body)
        assert r.status_code == 201, r.text
    assert counts(x["id"]) == (3, 2, 1)
    # The answers stay in the archive when the recording is deleted, and count there.
    removed(client, f"{API}/measurements/{m['id']}")
    assert counts(x["id"]) == (3, 2, 1)
    assert State.ON == listed(client)[x["id"]]["state"]


# ---------------------------------------------------------------- from wrong answers

AIR = {"title": "Air in the brake", "likelihood": "low", "evidence": ["E1"]}
DRAFTED = {
    "missed": "It has only looked at S1.", "improves": "",
    "title": "Find out why the pedal is soft",
    "when": "The pedal of the brake feels soft.", "needs": "The pressure of the brake.",
    "steps": "1. **find signals:** for the pressure.\n"
             "2. Look **first** at **What goes with it** (E1).",
    "decide": "- It is low while the pedal is pressed: a leak", "avoid": "S1 alone proves nothing.",
}  # fmt: skip


def wrong_answers(b, project=None):
    r = b.get(f"{SKILLS}/wrong-answers", params={"workspace": project} if project else {})
    assert r.status_code == 200, r.text
    return r.json()


def solve(b, a, endpoint, **body):
    endpoint.says(500)  # the texts of the case are not needed here
    r = b.post(f"{KNOWLEDGE}/answers/{a['id']}/confirm", json=body)
    assert r.status_code == 201, r.text


def drafted(b, *ids, status=200):
    r = b.post(f"{SKILLS}/draft", json={"answers": [*ids]})
    assert r.status_code == status, r.text
    return r.json()


def test_a_skill_from_wrong_answers(client, samples, endpoint):
    mid = upload_ready(client, samples / "sample.asc")["id"]
    find = action("find_signals", text="speed")
    right, other, open_ = (
        one(client, mid, endpoint, find, FINISH, report(causes=[AIR])) for _ in range(3)
    )
    assert wrong_answers(client) == []
    solve(client, right, endpoint, cause_number=0)
    solve(client, other, endpoint, said="The pump was worn out")
    (x,) = wrong_answers(client)
    assert x["id"] == other["id"] and x["said"] == [AIR["title"]] and not x["named"]
    assert x["case"]["title"] and x["skills"] == []

    endpoint.says(DRAFTED)
    new = drafted(client, other["id"], other["id"], "gone")
    rules, told = (y["content"] for y in endpoint.asked[-1]["messages"])
    assert "It is a method and not the solution of these cases" in rules
    assert "The pump was worn out" in told and AIR["title"] in told
    assert "Search events" in told and "- vibration: " in told, "what there is already"
    assert not re.search(r"\bS\d+\b", told), "they are others in each conversation"
    assert new["steps"].splitlines() == [
        "1. **Find signals** for the pressure.", "2. Look first at **What goes with it**."
    ]  # fmt: skip
    assert new["area"] == "recording" and new["improves"] is None and new["missed"]
    assert listed(client).keys() == skills.built_in().keys(), "nothing is saved"

    # A person saves it, and it is only a draft until they let everybody use it.
    texts = {k: new[k] for k in ("title", "when", "needs", "steps", "decide", "avoid", "answers")}
    x = write(client, draft=True, **texts)
    assert listed(client)[x["id"]]["state"] == State.DRAFT
    assert wrong_answers(client)[0]["skills"] == [{"id": x["id"], "title": DRAFTED["title"]}]
    write(client, x=x, status=200, draft=False, **texts | {"answers": []})
    assert wrong_answers(client)[0]["skills"], "it is still known after a change"

    # Also when the recording is gone. One of Meadas can be improved, too.
    removed(client, f"{API}/measurements/{mid}")
    assert [y["id"] for y in wrong_answers(client)] == [other["id"]]
    endpoint.says(DRAFTED | {"improves": "vibration"})
    assert drafted(client, other["id"])["improves"]["builtin"]


def test_who_can_let_the_ai_write_a_skill(client, samples, endpoint, entra):  # noqa: F811
    drafted(client, "gone", status=404)
    drafted(client, status=422)
    drafted(client, *"abcdef", status=422)
    ann, (ben, bens) = person("Ann")[0], person("Ben")
    project = create(ann)
    share(ann, project, bens)
    assert wrong_answers(ann, project) == []
    for r in (
        ben.get(f"{SKILLS}/wrong-answers", params={"workspace": project}),
        ben.post(f"{SKILLS}/draft", json={"answers": ["x"]}, params={"workspace": project}),
    ):
        assert r.status_code == 403, r.text
