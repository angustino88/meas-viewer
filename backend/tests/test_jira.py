"""Tickets of Jira for the assistant: the token, what is read, and what the AI gets"""

import logging

import pytest
from conftest import API
from fake_jira import ANN, BOB, TOKEN, change, comment
from sqlalchemy import select
from test_admin import root  # noqa: F401
from test_assistant import FINISH, action, ask, report, run, url
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import person

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import Base, JiraToken
from app.services import agent, evidence, jira_tokens, kept_analyses
from app.services.jira import key_of

URL = f"{API}/jira"


def enter(b, status=200, **body):
    r = b.put(f"{URL}/token", json={"token": TOKEN, **body})
    assert r.status_code == status, r.text
    return r.json()


def ticket(b, text="BRAKE-147", status=200):
    r = b.post(f"{URL}/ticket", json={"ticket": text})
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(jira_tokens, "in_cloud", lambda: True)


@pytest.fixture
def signed_in(client, endpoint, jira):
    enter(client)
    yield client
    client.delete(f"{URL}/token")


# ---------------------------------------------------------------- the settings and the token


@pytest.mark.parametrize(
    "address, good",
    [
        ("", True), ("https://example.atlassian.net", True),
        ("https://jira.example.com/jira", True),
        ("jira.example.com", False), ("ftp://jira.example.com", False),
        ("https://ann@jira.example.com", False), ("https://jira.example.com/?a=b", False),
    ],
)  # fmt: skip
def test_settings(address, good):
    s = Settings(jira_url=address, _env_file=None)
    if good:
        s.check_jira()
    else:
        with pytest.raises(RuntimeError, match="JIRA_URL"):
            s.check_jira()


def test_without_jira_or_an_ai_there_are_no_tickets(client, blf, endpoint, monkeypatch):
    assert client.get(URL).json()["available"] is False
    ticket(client, status=404)
    enter(client, 404)
    ask(client, blf["id"], 404, ticket="BRAKE-147")
    monkeypatch.setattr(get_settings(), "jira_url", "http://jira.example.com")
    assert client.get(URL).json()["allowed"] is False
    enter(client, 403)
    monkeypatch.setattr(get_settings(), "jira_url", "https://jira.example.com")
    assert client.get(URL).json()["allowed"] is True
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    assert client.get(URL).json()["available"] is False


def test_the_token_is_tried_and_encrypted(client, endpoint, jira, caplog):
    caplog.set_level(logging.DEBUG)
    ticket(client, status=409)
    jira.status = 401
    assert "refused your token" in enter(client, 502)["detail"]
    assert client.get(URL).json()["own"] is None, "one that does not work is not kept"
    jira.status = 200
    own = enter(client, token=f" Bearer {TOKEN}\n")["own"]
    assert (own["ending"], own["email"], own["outdated"]) == ("4711", "", False)
    assert jira.headers[-1]["Authorization"] == f"Bearer {TOKEN}"
    assert jira.asked[-1] == "/jira/rest/api/2/myself"
    with session_scope() as s:
        rows = [str(dict(r._mapping)) for t in Base.metadata.sorted_tables
                for r in s.execute(select(t))]  # fmt: skip
    assert not any(TOKEN in x for x in rows) and TOKEN not in caplog.text

    client.delete(f"{URL}/token")
    assert client.get(URL).json()["own"] is None
    enter(client, 400, token=" ")


def test_the_token_is_only_for_its_owner_and_address(root, endpoint, jira, monkeypatch):  # noqa: F811
    ann, bob = person("Ann")[0], person("Bob")[0]
    enter(ann)
    ticket(ann)
    ticket(bob, status=409)
    asked = len(jira.asked)
    monkeypatch.setattr(get_settings(), "jira_url", "https://other.example.com")
    assert ann.get(URL).json()["own"]["outdated"]
    assert "another address" in ticket(ann, status=409)["detail"]
    assert len(jira.asked) == asked
    ann.post(f"{API}/auth/logout")
    with session_scope() as s:
        assert s.scalars(select(JiraToken)).all() == []


def test_the_cloud_needs_the_email(client, endpoint, jira, cloud):
    assert "e-mail" in enter(client, 400)["detail"]
    assert enter(client, email="ann@example.com")["own"]["email"] == "ann@example.com"
    assert jira.headers[-1]["Authorization"].startswith("Basic ")
    t = ticket(client)
    assert t["changes"] == 2 and "Status: Open" not in t["text"]
    assert any("/changelog?" in x for x in jira.asked)
    client.delete(f"{URL}/token")


# ---------------------------------------------------------------- which ticket


@pytest.mark.parametrize(
    "text",
    [
        "BRAKE-147", " brake-147 ", "https://jira.example.com/jira/browse/BRAKE-147",
        "jira.example.com/browse/BRAKE-147?focusedCommentId=1",
        "https://jira.example.com/projects/BRAKE/issues/BRAKE-147?filter=allopenissues",
        "https://jira.example.com/software/projects/A-1/boards/1?selectedIssue=BRAKE-147",
    ],
)  # fmt: skip
def test_keys_and_links(text, monkeypatch):
    monkeypatch.setattr(get_settings(), "jira_url", "https://jira.example.com/jira")
    assert key_of(text) == "BRAKE-147"


@pytest.mark.parametrize(
    "text",
    [
        "", "147", "BRAKE 147", "BRAKE-0", "../myself", "BRAKE-1/../../myself",
        "https://evil.example.com/browse/BRAKE-147", "https://jira.example.com:8443/browse/BRAKE-1",
        "https://jira.example.com/browse/", "http://[bad/BRAKE-1",
    ],
)  # fmt: skip
def test_what_is_no_ticket(client, signed_in, jira, text, monkeypatch):
    monkeypatch.setattr(jira_tokens, "address", lambda: "https://jira.example.com")
    monkeypatch.setattr(jira_tokens, "find", lambda *_: jira_tokens.Login("x"))
    asked = len(jira.asked)
    ticket(client, text, 400)
    assert len(jira.asked) == asked


# ---------------------------------------------------------------- what is read


def test_the_text_has_the_problem_the_history_and_the_comments(signed_in):
    t = ticket(signed_in)
    assert (t["key"], t["title"], t["status"], t["comments"], t["changes"]) == (
        "BRAKE-147", "Front left wheel locks in a hard stop", "In Progress", 3, 2,
    )  # fmt: skip
    assert t["url"].endswith("/jira/browse/BRAKE-147")
    text = t["text"]
    assert text.startswith("Ticket BRAKE-147: Front left wheel locks in a hard stop\nType: Bug.")
    assert "Description:\nIn a hard stop from about 70 km/h" in text and "\r" not in text
    assert "Conditions: Dry road" in text and "Rank" not in text
    assert "Affects versions: ESP 4.2" in text and "Fix versions" not in text
    assert "- relates to BRAKE-98 (Done): Wheel speed sensor has gaps" in text
    assert "- 2026-03-02 09:30, Reporter: status: Open → In Progress\n" in text
    assert "- 2026-03-03 10:20, Assignee:\nThe wheel speed sensor was replaced." in text
    assert text.index("History") < text.index("Comments") < text.index("the same at both front")


def test_people_and_names_of_files_are_not_in_it(signed_in, jira):
    text = ticket(signed_in)["text"]
    for name in ("Ann", "Bob", "Carla", "Example", "@", "customer_drive", "Tester", "[~"):
        assert name not in text, name
    assert "Assignee I have seen it too" in text and "Reporter (((e-mail" not in text
    assert "Person 1:" in text and "1 *.blf, 1 *.png" in text
    jira.issue["fields"] |= {"reporter": None, "assignee": None}
    assert "Ann" not in ticket(signed_in)["text"]


def test_comments_for_some_people_are_left_out(signed_in, jira):
    jira.comments += [
        comment("06T08:00", BOB, "Only for managers", visibility={"type": "role", "value": "x"}),
        comment("06T09:00", BOB, "Only inside", jsdPublic=False),
    ]
    t = ticket(signed_in)
    assert t["comments"] == 3 and "Only" not in t["text"]
    assert "left out" not in t["text"]


@pytest.mark.parametrize("in_the_cloud", [False, True])
def test_a_long_ticket_keeps_the_newest(signed_in, jira, monkeypatch, in_the_cloud):
    monkeypatch.setattr(jira_tokens, "in_cloud", lambda: in_the_cloud)
    jira.issue["fields"]["description"] = "word " * 20_000
    jira.comments = [comment("06T08:00", BOB, f"Comment {i} {'x' * 50}") for i in range(350)]
    jira.history = [change("06T08:00", ANN, ("status", str(i), "open")) for i in range(350)]
    t = ticket(signed_in)
    text = t["text"]
    assert len(text) <= get_settings().ai_list_chars // 4 + 20
    assert "Comment 349 " in text and "Comment 0 " not in text and "… (shortened)" in text
    assert f"({350 - t['comments']} are left out)" in text and t["comments"] > 10
    assert "status: 349 →" in text and "History (only the newest)" in text
    assert len(jira.asked) < 10


@pytest.mark.parametrize(
    "status, code, words",
    [
        (401, 502, "refused your token"), (302, 502, "refused your token"),
        (403, 502, "Jira refused this"), (404, 502, "no such ticket"),
        (429, 502, "too many requests"), (500, 502, "an error (500)"),
    ],
)  # fmt: skip
def test_errors_of_jira(signed_in, jira, caplog, status, code, words):
    jira.status = status
    detail = ticket(signed_in, status=code)["detail"]
    assert words in detail and "Secret" not in detail + caplog.text


@pytest.mark.parametrize("said", [b"<html>Sign in</html>", {}, {"fields": 5, "key": "A-1"}])
def test_answers_that_cannot_be_read(signed_in, jira, said):
    jira.said = said
    assert "cannot be read" in ticket(signed_in, status=502)["detail"]


# ---------------------------------------------------------------- the assistant


def test_the_assistant_begins_with_the_ticket(signed_in, blf, endpoint, jira):
    client, mid = signed_in, blf["id"]
    a = ask(client, mid, ticket="BRAKE-147")
    assert a["ticket"]["key"] == "BRAKE-147" and a["ticket"]["title"].startswith("Front left")
    first = a["steps"][0]
    assert (first["id"], first["title"], first["detail"]) == (
        "E1", "Read the ticket", "BRAKE-147",
    )  # fmt: skip
    assert first["text"] == ticket(client)["text"] and a["most_steps"] == 13
    asked = len(jira.asked)
    client.delete(f"{URL}/token")  # it is not needed any more

    endpoint.says(
        action("find_signals", text="brake"),
        FINISH,
        report(causes=[{"title": "Tire", "likelihood": "high", "evidence": ["E1"]},
                       {"title": "Brake", "likelihood": "high", "evidence": ["E1", "E2"]}]),
    )  # fmt: skip
    a = run(client, mid, a)
    assert a["state"] == "done", a["error"]
    assert len(jira.asked) == asked
    for x in endpoint.asked:
        said = x["messages"][1]["content"]
        assert said.count("The wheel speed sensor was replaced") == 1
        assert "The ticket, from E1:\nTicket BRAKE-147" in said
        assert "Actions left before the report: 13" not in said
        assert "belongs to a ticket in Jira" in x["messages"][0]["content"]
        assert "read_ticket" not in x["messages"][0]["content"]
    assert "Actions left before the report: 12" in endpoint.question(0)
    tire, brake = a["result"]["causes"]
    assert (tire["likelihood"], tire["evidence"]) == ("low", []), "a ticket is no proof"
    assert brake["evidence"] == ["E2"]

    # The next question still knows it, and one without a ticket gets no rules for it.
    b = ask(client, mid, after=a["id"], question="Are you sure?")
    assert b["ticket"]["key"] == "BRAKE-147" and b["steps"] == []
    endpoint.says(FINISH, report())
    run(client, mid, b)
    assert endpoint.question().count("The wheel speed sensor was replaced") == 1
    assert "belongs to a ticket" in endpoint.asked[-1]["messages"][0]["content"]
    c = ask(client, mid)
    assert c["ticket"] is None
    endpoint.says(FINISH, report())
    run(client, mid, c)
    assert "ticket" not in endpoint.asked[-1]["messages"][0]["content"].lower()


def test_a_long_ticket_is_never_shortened_for_the_ai(signed_in, blf, endpoint, jira, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 8000)
    jira.issue["fields"]["description"] = "The end of it is important. " * 200
    a = ask(signed_in, blf["id"], ticket="BRAKE-147")
    endpoint.says(*(action("find_signals", text=x) for x in ("a", "e", "i", "o")), FINISH, report())
    a = run(signed_in, blf["id"], a)
    assert a["steps"][0]["text"] in endpoint.question()


def test_with_a_skill(signed_in, blf, endpoint):
    skill = signed_in.get(f"{API}/skills").json()["skills"][0]["id"]
    a = ask(signed_in, blf["id"], ticket="BRAKE-147", skill=skill)
    endpoint.says(FINISH, report())
    a = run(signed_in, blf["id"], a)
    assert [x["title"] for x in a["steps"]] == ["Read the ticket", "Use a skill"]
    assert [x["id"] for x in a["steps"]] == ["E1", "E2"]


def test_no_question_without_the_ticket(signed_in, blf, jira):
    before = signed_in.get(url(blf["id"])).json()
    jira.status = 404
    assert "no such ticket" in ask(signed_in, blf["id"], 502, ticket="BRAKE-1")["detail"]
    assert signed_in.get(url(blf["id"])).json() == before


def test_not_where_everybody_could_read_it(signed_in, blf, jira, monkeypatch):
    workspace = signed_in.get(f"{API}/measurements/{blf['id']}").json()["workspace_id"]
    monkeypatch.setattr(agent, "EXAMPLES", workspace)
    asked = len(jira.asked)
    detail = ask(signed_in, blf["id"], 403, ticket="BRAKE-147")["detail"]
    assert "Everybody on this server" in detail and len(jira.asked) == asked


def test_the_step_is_not_kept_in_a_case():
    step = {"id": "E1", "state": "done", "text": "Ticket", "sources": [], "ticket": {"key": "A-1"}}
    talk = type("Talk", (), {"steps": [step, step | {"id": "E2", "ticket": None}]})
    assert [x["id"] for x in evidence.usable([talk])] == ["E2"]
    assert "ticket" in kept_analyses.OF_STEP
