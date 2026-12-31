"""Solved cases that the AI proposes from the tickets of an export. A person keeps them or not."""

import json

import pytest
from fake_ai import endpoint  # noqa: F401
from test_auth import entra  # noqa: F401
from test_knowledge import URL, add, empty  # noqa: F401
from test_ticket_export import HEAD, row, table
from test_workspaces import person

from app.knowledge import ticket_groups
from app.services import ticket_links

CODE = "https://bitbucket.example.com/projects/BRK/repos/radar/pull-requests/12"
RADAR = [
    row("VEH-1", "Radar blind after a cold start",
        "FrntRdr_Blind is 1 for 40 s after a start in the frost. Ann Lee has seen it three times.",
        "The heater of the radome was off because the temperature was not known",
        f"05/Jan/26 9:12 AM;ann.lee;Fixed with [the change|{CODE}/diff?token=abc#x]. Software 3.4 "
        "heats when the temperature is not known.",
        "06/Jan/26 9:12 AM;bob;Analysis: https://wiki.example.com/pages/viewpage.action?pageId=77"),
    row("VEH-2", "Front radar blind in the frost",
        "After a cold start, FrntRdr_Blind is 1 until the radome is warm. Seen on two vehicles."),
    row("VEH-3", "Radar blind, frost, FrntRdr_Blind",
        "The radar blind message comes after a cold start on the car wash, the radome is dirty."),
]  # fmt: skip
OTHERS = [
    row("VEH-4", "Window reverses", "Anti pinch triggers without an obstacle, rear left window. "
        "It opens again halfway, on every second try."),
    row("VEH-5", "Radar blind again", "FrntRdr_Blind is 1 after a cold start.", resolution=""),
    row("VEH-6", "Radar blind too", "The same as in the other ticket", resolution="Duplicate"),
    row("VEH-7", "Show the radar state", "Drivers want to see it " * 9, kind="Story"),
    row("VEH-8", "Door", "Fixed."),
]  # fmt: skip
CASE = {
    "tickets": ["T1", "T2"], "cause_says": "“The heater of the radome was off”",
    "fix_says": "Software 3.4 heats when the temperature is not known",
    "title": "Radar blind after a cold start: radome not heated",
    "symptom": "FrntRdr_Blind is 1 for about 40 s after a start in the frost.",
    "cause": "The heater of the radome was off.", "proof": "Compare FrntRdr_Blind with Rdr_Heat.",
    "fix": "Software 3.4 heats when the temperature is not known.",
}  # fmt: skip


@pytest.fixture
def tickets(client):
    return add(client, "Jira.csv", table(*RADAR, *OTHERS), tag=["Model A"], domain="ADAS")


def cases(client, x):
    r = client.get(f"/api/v1/knowledge/{x['id']}/cases")
    assert r.status_code == 200, r.text
    return r.json()


def find(client, x, code=200):
    r = client.post(f"/api/v1/knowledge/{x['id']}/cases")
    assert r.status_code == code, r.text
    return r.json()


def decide(client, x, group, keep, code=200):
    r = client.put(f"/api/v1/knowledge/{x['id']}/cases/{group['id']}", json={"keep": keep})
    assert r.status_code == code, r.text
    return r.json()


def test_rules_leave_out_what_nobody_can_learn_from(client, tickets):
    x = cases(client, tickets)
    assert x["left_out"] == {"open": 1, "refused": 1, "no_problem": 1, "short": 1}
    assert (x["tickets"], x["problems"], x["waiting"], x["groups"]) == (8, 2, 2, [])


def test_from_tickets_to_a_case(client, tickets, endpoint):  # noqa: F811
    endpoint.says(CASE)
    x = find(client, tickets)
    question = endpoint.question()
    assert "T1: Radar blind after a cold start" in question and "T3: " in question
    assert "Ann Lee" not in question and "Window" not in question, "one problem in each question"
    assert (x["state"], x["count"], x["keys"], x["read"]) == (
        "proposed", 2, ["VEH-1", "VEH-2"], ["VEH-1", "VEH-2"])  # fmt: skip
    assert x["says"] == [
        {"what": "cause", "key": "VEH-1", "text": "The heater of the radome was off"},
        {"what": "fix", "key": "VEH-1", "text": CASE["fix_says"]},
    ]
    assert x["unknown"] == ["Rdr_Heat"], "no ticket has this signal"
    assert x["links"] == [
        {"url": CODE, "key": "VEH-1", "code": True},
        {"url": "https://wiki.example.com/pages/viewpage.action?pageId=77", "key": "VEH-1",
         "code": False},
    ]  # fmt: skip
    # The ticket about another problem waits again, and so does the window.
    now = cases(client, tickets)
    assert (now["problems"], now["waiting"], len(now["groups"])) == (3, 2, 1)
    assert not [e for e in client.get(URL).json() if e["kind"] == "case"], "nobody has kept it"

    case_id = decide(client, tickets, x, True)["case_id"]
    assert decide(client, tickets, x, True)["case_id"] == case_id, "two clicks are one case"
    decide(client, tickets, x, False, 409)
    case = client.get(f"/api/v1/knowledge/{case_id}").json()
    assert (case["kind"], case["title"], case["tags"]) == ("case", CASE["title"], ["Model A"])
    assert case["details"]["from_tickets"]["keys"] == ["VEH-1", "VEH-2"]
    text = " ".join(p["text"] for p in case["parts"])
    assert "From the tickets: VEH-1, VEH-2" in text and "https://" not in text

    # It still comes from them after somebody has changed the text.
    body = {"kind": "case", "title": "Radar", "symptom": "Blind", "cause": "Heater"}
    assert client.put(f"/api/v1/knowledge/{case_id}", json=body).status_code == 200
    case = client.get(f"/api/v1/knowledge/{case_id}").json()
    assert case["details"]["from_tickets"]["links"][0]["url"] == CODE

    # The next export has the same tickets. What was decided is not asked again.
    more = row("VEH-9", "Horn silent", "The contact ring in the steering wheel is broken. " * 3)
    new = add(client, "Jira.csv", table(*RADAR, *OTHERS, more), tag=["Model A"], domain="ADAS")
    assert cases(client, new)["left_out"]["known"] == 2 and cases(client, new)["problems"] == 3
    find(client, tickets, 409)  # outdated


def test_what_the_ai_makes_up_is_no_case(client, tickets, endpoint):  # noqa: F811
    endpoint.says({**CASE, "cause_says": "The plug was corroded"})
    x = find(client, tickets)
    assert x["state"] == "nothing" and "not in the tickets" in x["why_not"]
    decide(client, tickets, x, True, 404)
    endpoint.says({"why_not": "Nobody has written the cause."})
    x = find(client, tickets)
    assert (x["state"], x["why_not"]) == ("nothing", "Nobody has written the cause.")
    assert find(client, tickets) is None and len(endpoint.asked) == 2, "all were read"
    # The same tickets again do not cost tokens again.
    new = add(client, "Jira.csv", table(*RADAR, *OTHERS, OTHERS[0]), tag=["Model A"], domain="ADAS")
    assert cases(client, new)["waiting"] == 0


def test_a_fix_without_its_words_is_left_out(client, tickets, endpoint):  # noqa: F811
    endpoint.says({**CASE, "fix_says": "A new plug has helped"})
    x = find(client, tickets)
    assert x["case"]["fix"] == "" and [y["what"] for y in x["says"]] == ["cause"]


def test_no_and_undo(client, tickets, endpoint):  # noqa: F811
    endpoint.says(CASE)
    x = find(client, tickets)
    for keep, state in ((False, "declined"), (None, "proposed")):
        assert decide(client, tickets, x, keep) == {"case_id": None}
        assert cases(client, tickets)["groups"][0]["state"] == state


def test_after_a_mistake_of_the_ai_the_problem_still_waits(client, tickets, endpoint):  # noqa: F811
    endpoint.says(500, 500)
    find(client, tickets, 502)
    endpoint.says(CASE)
    assert find(client, tickets)["state"] == "proposed"


def test_only_for_tickets_and_for_who_may_edit(client, entra):  # noqa: F811
    x = add(client, "Notes.md", "# A\ntext")
    assert client.post(f"/api/v1/knowledge/{x['id']}/cases").status_code == 400
    y = add(client, "Jira.csv", table(*RADAR))
    stranger, _ = person("Stranger")
    assert stranger.post(f"/api/v1/knowledge/{y['id']}/cases").status_code == 404


def test_a_long_group_is_told_in_short(client, endpoint):  # noqa: F811
    many = [row(f"R-{i}", f"Radome radar blind {i}", "FrntRdr_Blind, frost, heater, radome, radar. "
                * 4, "The heater of the radome was off") for i in range(1, 51)]  # fmt: skip
    x = add(client, "Jira.csv", table(*many), domain="ADAS")
    assert cases(client, x)["problems"] == 1
    endpoint.says({**CASE, "fix_says": "", "tickets": [f"T{i}" for i in range(1, 34)]})
    found = find(client, x)
    told = endpoint.question()
    assert "T35: " in told and "T36: " not in told and told.count("Description: ") <= 35
    assert found["count"] == 48 and len(found["read"]) == 5, "nearly all belong to it"
    endpoint.says({**CASE, "fix_says": "", "tickets": ["T1"]})
    find(client, x)
    assert cases(client, x)["waiting"] == 1


@pytest.mark.parametrize("text, link", [
    ("see https://github.com/a/b/pull/12/files#diff-1.", "https://github.com/a/b/pull/12"),
    ("[x|https://github.com/a/b/commit/0a1b2c3d4e]", "https://github.com/a/b/commit/0a1b2c3d4e"),
    ("(https://bitbucket.org/a/b/pull-requests/7/title/diff)",
     "https://bitbucket.org/a/b/pull-requests/7"),
    ("https://me:pw@git.example.com:8443/projects/A/repos/b/commits/0a1b2c3",
     "https://git.example.com:8443/projects/A/repos/b/commits/0a1b2c3"),
    ("https://gitlab.example.com/a/b/-/merge_requests/3?tab=x",
     "https://gitlab.example.com/a/b/-/merge_requests/3?tab=x"),
])  # fmt: skip
def test_links_to_a_change_of_the_source_code(text, link):
    assert ticket_links.found_in([text]) == [link] and ticket_links.is_change(link)


def test_links_that_are_left_out():
    text = """https://jira.example.com/secure/attachment/1/a.txt https://jira.example.com/browse/A-1
    https://wiki.example.com/display/~ann.lee https://x.example.com/a.png https://example.com/
    https://bitbucket.example.com/users/ann/repos/x http://[broken https://a.example.com/ann@b.com"""
    assert ticket_links.found_in([text]) == []


def test_groups_without_an_ai():
    from ticket_groups_quality import measure

    found = json.loads(open("tests/ticket_groups.json").read())
    now = ticket_groups.ALIKE
    try:
        right, there = measure(found["problems"], found["single"], now)
    finally:
        ticket_groups.ALIKE = now
    assert right > 0.9 and there > 0.45


assert len(HEAD) == len(RADAR[0])
