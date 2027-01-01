"""Exports of Jira: many tickets in one table, which become a part of the knowledge."""

import csv
import io

import pytest
from test_assistant import action, clean, one_step  # noqa: F401
from test_knowledge import URL, add

from app.core.db import session_scope
from app.decoders import documents
from app.domain.models import Knowledge
from app.knowledge import entries
from app.services import ticket_export

HEAD = ["Summary", "Issue key", "Issue id", "Issue Type", "Status", "Resolution", "Assignee",
        "Reporter", "Created", "Component/s", "Component/s", "Description",
        "Custom field (Root Cause)", "Comment", "Comment"]  # fmt: skip


def row(key, title, text="", cause="", *comments, kind="Bug", resolution="Fixed"):
    said = [*comments, "", ""][:2]
    return [title, key, "1", kind, "Closed", resolution, "Ann Lee", "Bob Ray", "02/Jan/26",
            "Radar", "Body", text, cause, *said]  # fmt: skip


BLIND = row(
    "VEH-1", "Radar blind after a cold start",
    "{color:red}FrntRdr_Blind{color} is 1 for 40 s. Ann Lee has seen it, ann@example.com",
    "The heater of the radome was off",
    "05/Jan/26 9:12 AM;ann.lee;Could be ice.", "06/Jan/26 9:12 AM;bob;Fixed; see software 3.4",
)  # fmt: skip


def table(*rows, head=HEAD):
    text = io.StringIO()
    csv.writer(text).writerows([head, *rows])
    return text.getvalue()


def read(content):
    return documents.read("a.csv", content.encode(), ticket_export.read)


def test_a_ticket_is_no_requirement_and_has_no_names():
    found = read(table(BLIND, row("VEH-2", "Wiper runs on", resolution="")))
    assert (found.table, found.tickets, found.solved) == (None, 2, 1)
    assert [x.text for x in found.pieces] == [
        "VEH-1: Radar blind after a cold start",
        "Issue Type: Bug · Resolution: Fixed · Status: Closed · Component/s: Radar, Body · "
        "Root Cause: The heater of the radome was off",
        "Description: FrntRdr_Blind is 1 for 40 s. Person 1 has seen it, (e-mail address)",
        "Comment: Could be ice.", "Comment: Fixed; see software 3.4",
        "VEH-2: Wiper runs on",
        "Issue Type: Bug · Resolution: none yet · Status: Closed · Component/s: Radar, Body",
    ]  # fmt: skip


@pytest.mark.parametrize("head", [
    ["Zusammenfassung", "Vorgangsschlüssel", "Vorgangstyp", "Lösung", "Beschreibung"],
    ["概要", "问题关键字", "问题类型", "解决结果", "描述"],
    ["要約", "課題キー", "課題タイプ", "解決状況", "説明"],
    ["Summary", "Key", "Work type", "Resolution", "Description"],
])  # fmt: skip
def test_the_names_of_the_columns_in_other_languages(head):
    found = read(table(["Radar", "A_1-7", "Bug", "Fixed", "It is blind"], head=head))
    assert (found.tickets, found.solved, found.pieces[0].text) == (1, 1, "A_1-7: Radar")


def test_requirements_in_jira_stay_requirements():
    found = read(table(*(row(f"R-{i}", "T", "The lamp is on", kind="Requirement") for i in "123")))
    assert found.tickets == 0 and [x.id for x in found.table.requirements] == ["R-1", "R-2", "R-3"]
    assert read("ID,Text\nR-1,The lamp is on\n").table


def test_long_comments_are_cut_and_the_newest_ones_stay():
    many = [f"05/Jan/26 9:12 AM;a;{x * 3000}" for x in "xyz"]
    head = [*HEAD, "Comment"]
    found = read(table([*BLIND[:-2], *many], head=head))
    told = [x.text for x in found.pieces if x.text.startswith("Comment")]
    assert [x[9] for x in told] == ["y", "z"] and "shortened" in told[0]
    assert sum(map(len, told)) < ticket_export.MOST_SAID + 100


ROWS = [row(f"VEH-{i}", f"Radar blind {i}", "It is blind") for i in range(1, 9)]


def details(client, x):
    return client.get(f"/api/v1/knowledge/{x['id']}").json()


def test_a_newer_export_replaces_one_with_the_same_tickets(client):
    first = add(client, "Jira.csv", table(*ROWS))
    assert first["details"]["tickets"] == first["details"]["solved"] == 8
    # Only those of the last week: the others are not in it, so both stay.
    week = add(client, "Jira.csv", table(*ROWS[6:], row("VEH-20", "New")))
    assert "replaces" not in week["details"] and not details(client, first)["outdated"]
    changed = [row("VEH-1", "Radar blind, new title"), *ROWS[1:], row("VEH-9", "Door")]
    now = add(client, "Jira.csv", table(*changed))
    assert now["details"]["replaces"] == {"new": 1, "changed": 1, "removed": 0}
    assert details(client, first)["outdated"]


def test_the_search_and_the_assistant_find_tickets(client, one_step):  # noqa: F811
    x = add(client, "Jira.csv", table(BLIND, *ROWS[1:]))
    hits = client.get(f"{URL}/search", params={"text": "VEH-1"}).json()
    assert hits[0]["heading"].startswith("VEH-1: ")
    with session_scope() as s:
        place = s.get_one(Knowledge, x["id"]).workspace_id
        assert not entries.has_requirements(s, place)
        assert len(entries.search(s, place, "radar blind", 5)) == 5, "each is another problem"
    (step,) = one_step("", action("search_knowledge", text="FrntRdr_Blind"))
    assert "ticket “VEH-1: Radar blind after a cold start”" in step["text"]
    assert "The heater of the radome was off" in step["text"]
    assert "Check with this recording whether it is the same problem" in step["text"]
