"""Tickets of Jira for the assistant: the token, what is read, and what the AI gets"""

import logging

import pytest
from conftest import API
from fake_jira import ANN, BOB, TOKEN, change, comment
from sqlalchemy import select
from test_admin import root  # noqa: F401
from test_assistant import FINISH, action, ask, report, run, url
from test_auth import entra, sign_in  # noqa: F401
from test_knowledge import add
from test_workspaces import person

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import AccessToken, Base
from app.services import access_tokens, evidence, kept_analyses
from app.services.jira import key_of
from app.services.ticket_people import People
from app.services.ticket_text import plain

URL, TOKENS = f"{API}/jira", f"{API}/tokens"


def enter(b, status=200, **body):
    address = get_settings().jira_url.rstrip("/")
    body = {"service": "jira", "address": address, "token": TOKEN, **body}
    r = b.put(TOKENS, json=body)
    assert r.status_code == status, r.text
    return r.json()


def forget(b):
    address = get_settings().jira_url.rstrip("/")
    r = b.delete(TOKENS, params={"service": "jira", "address": address})
    assert r.status_code == 204


def own(b):
    """The tokens for Jira, by the address"""
    found = b.get(TOKENS).json()["servers"]
    return {x["address"]: x["own"] for x in found if x["service"] == "jira"}


def tickets(b, *texts, status=200):
    r = b.post(f"{URL}/tickets", json={"tickets": texts})
    assert r.status_code == status, r.text
    return r.json()


def ticket(b, text="BRAKE-147", status=200):
    found = tickets(b, text, status=status)
    return found[0] if status == 200 else found


@pytest.fixture
def cloud(monkeypatch):
    in_cloud = property(lambda x: x.service == "jira")
    monkeypatch.setattr(access_tokens.Server, "in_cloud", in_cloud)


@pytest.fixture
def signed_in(client, endpoint, jira):
    enter(client)
    yield client
    forget(client)


# ---------------------------------------------------------------- the settings and the token


@pytest.mark.parametrize(
    "address, good",
    [
        ("", True), ("https://example.atlassian.net", True),
        ("https://jira.example.com/jira", True),
        ("jira.example.com", True), ("ftp://jira.example.com", False),
        ("https://a.example.com, https://b.example.com", True),
        ("https://a.example.com b.example.com", True), ("https://ann@jira.example.com", False),
        ("https://jira.example.com/?a=b", False), ('["https://a.example.com"]', True),
        ('["a.example.com", "ann@b.example.com"]', False), ("[https://a.example.com]", False),
        ('["https://a.example.com"', False), ("[1]", False),
    ],
)  # fmt: skip
def test_settings(address, good):
    s = Settings(jira_url=address, _env_file=None)
    if good:
        s.check_jira()
    else:
        with pytest.raises(RuntimeError, match="JIRA_URL"):
            s.check_jira()


@pytest.mark.parametrize("text", [
    '["https://a.example.com", "https://b.example.com/jira/"]',
    ' [ "https://a.example.com/" , "https://b.example.com/jira" ] ',
    "https://a.example.com https://b.example.com/jira/",
    "https://a.example.com,https://b.example.com/jira",
    '["a.example.com", "b.example.com/jira"]', "a.example.com b.example.com/jira/",
])  # fmt: skip
def test_several_addresses(text):
    s = Settings(jira_url=text, _env_file=None)
    s.check_jira()
    assert s.jira_urls == ["https://a.example.com", "https://b.example.com/jira"]


def test_a_port_and_a_jira_on_this_computer():
    s = Settings(jira_url='["jira.example.com:8443/jira", "http://localhost:8080"]', _env_file=None)
    s.check_jira()
    assert s.jira_urls == ["https://jira.example.com:8443/jira", "http://localhost:8080"]


def test_the_list_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("JIRA_URL", '["https://a.example.com", "https://b.example.com"]')
    assert len(Settings(_env_file=None).jira_urls) == 2


def test_without_jira_or_an_ai_there_are_no_tickets(client, blf, endpoint, monkeypatch):
    def allowed():
        assert client.get(URL).json()["available"] is True
        found = client.get(TOKENS).json()["servers"]
        return [x["allowed"] for x in found if x["service"] == "jira"]

    assert client.get(URL).json()["available"] is False and own(client) == {}
    ticket(client, status=404)
    enter(client, 404)
    ask(client, blf["id"], 404, tickets=["BRAKE-147"])
    monkeypatch.setattr(get_settings(), "jira_url", "http://jira.example.com")
    assert allowed() == [False]
    enter(client, 403)
    ticket(client, status=403)
    monkeypatch.setattr(get_settings(), "jira_url", "https://jira.example.com")
    assert allowed() == [True]
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    assert client.get(URL).json()["available"] is False and own(client) == {}


def test_the_token_is_tried_and_encrypted(client, endpoint, jira, caplog):
    caplog.set_level(logging.DEBUG)
    ticket(client, status=409)
    jira.status = 401
    assert "refused your token" in enter(client, 502)["detail"]
    assert list(own(client).values()) == [None], "one that does not work is not kept"
    jira.status = 200
    enter(client, token=f" Bearer {TOKEN}\n")
    (x,) = own(client).values()
    assert (x["ending"], x["email"], x["kept"], x["works"]) == ("4711", "", False, True)
    assert x["until"]
    assert jira.headers[-1]["Authorization"] == f"Bearer {TOKEN}"
    assert jira.asked[-1] == "/jira/rest/api/2/myself"
    with session_scope() as s:
        rows = [str(dict(r._mapping)) for t in Base.metadata.sorted_tables
                for r in s.execute(select(t))]  # fmt: skip
    assert not any(TOKEN in x for x in rows) and TOKEN not in caplog.text

    forget(client)
    assert list(own(client).values()) == [None]
    enter(client, 400, token=" ")


def test_the_token_is_only_for_its_owner_and_address(root, endpoint, jira, monkeypatch):  # noqa: F811
    ann, bob = person("Ann")[0], person("Bob")[0]
    enter(ann)
    ticket(ann)
    ticket(bob, status=409)
    asked, old = len(jira.asked), get_settings().jira_url.rstrip("/")
    monkeypatch.setattr(get_settings(), "jira_url", "https://other.example.com")
    there = own(ann)
    assert there["https://other.example.com"] is None
    assert there[old]["works"] is False, "it is still shown, to delete it"
    ticket(ann, status=409)
    assert len(jira.asked) == asked
    ann.post(f"{API}/auth/logout")
    with session_scope() as s:
        assert s.scalars(select(AccessToken)).all() == []


def test_the_cloud_needs_the_email(client, endpoint, jira, cloud):
    assert "e-mail" in enter(client, 400)["detail"]
    enter(client, email="ann@example.com")
    assert next(iter(own(client).values()))["email"] == "ann@example.com"
    assert jira.headers[-1]["Authorization"].startswith("Basic ")
    t = ticket(client)
    assert t["changes"] == 2 and "Status: Open" not in t["text"]
    assert any("/changelog?" in x for x in jira.asked)
    forget(client)


# ---------------------------------------------------------------- which ticket


@pytest.mark.parametrize(
    "text",
    [
        "BRAKE-147", " brake-147 ", "ＢＲＡＫＥ－１４７", "https://jira.example.com/jira/browse/BRAKE-147",
        "jira.example.com/browse/BRAKE-147?focusedCommentId=1",
        "https://jira.example.com/projects/BRAKE/issues/BRAKE-147?filter=allopenissues",
        "https://jira.example.com/software/projects/A-1/boards/1?selectedIssue=BRAKE-147",
    ],
)  # fmt: skip
def test_keys_and_links(text, monkeypatch):
    monkeypatch.setattr(get_settings(), "jira_url", "https://jira.example.com/jira")
    address = get_settings().jira_url if "example" in text else ""
    assert key_of(text) == (address, "BRAKE-147")


@pytest.mark.parametrize(
    "text",
    [
        "", "147", "BRAKE 147", "BRAKE-0", "../myself", "BRAKE-1/../../myself",
        "https://evil.example.com/browse/BRAKE-147", "https://jira.example.com:8443/browse/BRAKE-1",
        "https://jira.example.com/browse/", "http://[bad/BRAKE-1",
    ],
)  # fmt: skip
def test_what_is_no_ticket(client, signed_in, jira, text, monkeypatch):
    monkeypatch.setattr(get_settings(), "jira_url", "https://jira.example.com")
    login = access_tokens.Login(access_tokens.servers("jira")[0], "x")
    monkeypatch.setattr(access_tokens, "for_jira", lambda *_: [login])
    asked = len(jira.asked)
    ticket(client, text, 400)
    assert len(jira.asked) == asked


def test_several_jira(client, endpoint, jira, monkeypatch):
    first = get_settings().jira_url.rstrip("/")
    port = first.rpartition(":")[2].partition("/")[0]
    second = f"http://localhost:{port}/other"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setattr(get_settings(), "jira_url", f"{first}/ {second}")
    enter(client, address=second)
    assert ticket(client)["url"] == f"{second}/browse/BRAKE-147", "the only one with a token"
    assert "/other/rest/" in jira.asked[-1]
    asked = len(jira.asked)
    assert "Enter your token for 127.0.0.1" in ticket(
        client, f"{first}/browse/BRAKE-147", 409)["detail"]  # fmt: skip
    assert len(jira.asked) == asked
    enter(client, address=first)
    assert "Enter the link" in ticket(client, status=400)["detail"]
    found = tickets(client, f"{first}/browse/BRAKE-147", f"{second}/browse/BRAKE-98")
    assert [x["url"].partition("/browse")[0] for x in found] == [first, second]
    assert found[0]["others"][0]["url"] == f"{first}/browse/BRAKE-98"
    same = [f"{x}/browse/BRAKE-98" for x in (first, second)]
    assert "Two Jira" in tickets(client, *same, status=400)["detail"]
    for x in (first, second):
        client.delete(TOKENS, params={"service": "jira", "address": x})


def test_several_jira_on_one_server(client, endpoint, jira, monkeypatch):
    """Only their paths are different, so people have to see these too."""
    host = get_settings().jira_url.removeprefix("http://").partition("/")[0]
    first, second = (f"http://{host}/{x}" for x in ("server01", "server02"))
    monkeypatch.setattr(get_settings(), "jira_url", f"{first}/ {second}/")
    shown = [x["host"] for x in client.get(TOKENS).json()["servers"] if x["service"] == "jira"]
    assert shown[:2] == [f"{host}/server01", f"{host}/server02"]
    enter(client, address=second)
    assert jira.asked[-1] == "/server02/rest/api/2/myself"
    assert own(client)[first] is None and own(client)[second]["works"]
    link = f"{first}/browse/BRAKE-147"
    assert f"Enter your token for {host}/server01 first" in ticket(client, link, 409)["detail"]
    enter(client, address=first)
    for x in (first, second):
        assert ticket(client, f"{x}/browse/BRAKE-147")["url"] == f"{x}/browse/BRAKE-147"
    # Of no Jira in the settings, so none of them is asked instead
    asked = len(jira.asked)
    for x in ("server03/", "server010/", ""):
        said = ticket(client, f"http://{host}/{x}browse/BRAKE-147", 400)["detail"]
        assert f"{host}/server01 and {host}/server02" in said
    assert len(jira.asked) == asked
    for x in (first, second):
        client.delete(TOKENS, params={"service": "jira", "address": x})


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
    in_cloud = property(lambda x: in_the_cloud and x.service == "jira")
    monkeypatch.setattr(access_tokens.Server, "in_cloud", in_cloud)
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


# ---------------------------------------------------------------- what makes a text clear


@pytest.mark.parametrize(
    "written, clear",
    [
        ("h2. What *happens*\n----\n{color:#ff0000}It locks{color}", "What *happens*\n\nIt locks"),
        ("See !customer.png|thumbnail! and [^customer_x.blf]", "See (picture) and (attached file)"),
        ("[the test|https://example.com/a] [https://example.com/b|https://example.com/b|smart-link]",
         "the test https://example.com/b"),
        ("bq. It locks\nNo", "> It locks\nNo"), ("{quote}a\nb{quote}No", "\n> a\n> b\nNo"),
        ("{panel:title=x}Text{panel} {*}bold{*}", "Text bold"),
        # What looks similar and matters
        ("Speed [0|255] != 3.50! and x[1]", "Speed [0|255] != 3.50! and x[1]"),
        ("{code:c}if (a != b.c!) x[0|1] = {color};{code}", "\nif (a != b.c!) x[0|1] = {color};\n"),
        ("{noformat} never ends", "{noformat} never ends"),
    ],
)  # fmt: skip
def test_marks_of_jira_are_left_out(written, clear):
    assert plain(written) == clear


def test_of_a_long_log_the_important_lines_stay():
    log = [f"{n} speed 50" for n in range(500)]
    log[200] = "200 ABS fault: sensor FL lost"
    text = plain("Before\n{noformat}\n" + "\n".join(log) + "\n{noformat}\nAfter")
    assert "200 ABS fault: sensor FL lost\n… (293 lines left out)\n494 speed" in text
    assert text.startswith("Before\n\n0 speed") and text.endswith("499 speed 50\n\nAfter")
    assert len(text.split("\n")) < 25


def test_nothing_is_told_twice(signed_in, jira):
    long = "The left wheel locks at 70 km/h, and the driver feels it. " * 6
    robot = {"accountId": "bot", "displayName": "Build Robot", "accountType": "app"}
    jira.comments = [
        comment("06T08:00", ANN, long),
        comment("06T09:00", BOB, f"{{quote}}{long}{{quote}}\nNot with my car."),
        comment("06T10:00", robot, "Build 4711 of a1b2c3 is good"),
        comment("06T11:00", robot, "Build 4712 of d4e5f6 is good"),
        comment("06T12:00", ANN, "Good at 50 km/h"), comment("06T13:00", ANN, "Good at 70 km/h"),
        comment("06T14:00", BOB, "Any news?"), comment("06T15:00", ANN, "any  news?"),
    ]  # fmt: skip
    t = ticket(signed_in)
    text = t["text"]
    assert text.count("and the driver feels it") < 9 and "Not with my car." in text
    assert "4711" not in text and "Build 4712" in text
    assert "Good at 50 km/h" in text and "Good at 70 km/h" in text
    assert "Any news?" not in text and "any news?" in text.replace("  ", " ")
    assert t["comments"] == 6 and "left out" not in text


def test_without_what_the_project_is_about(signed_in, jira):
    jira.about = 403, ""
    text = ticket(signed_in)["text"]
    assert "Project: Brakes of Model A" in text and "About the project" not in text


# ---------------------------------------------------------------- Chinese and Japanese


@pytest.mark.parametrize(
    "shown, written, without",
    [
        ("王小明", "王小明已更换传感器，问题仍然存在。", "Person 1已更换传感器，问题仍然存在。"),
        ("王小明 (Wang Xiaoming)", "请Wang Xiaoming确认，王小明在", "请Person 1确认，Person 1在"),
        ("Wang Xiaoming 王小明", "王小明: OK", "Person 1: OK"),
        ("田中 太郎", "田中太郎と田中　太郎", "Person 1とPerson 1"),
        ("田中 太郎", "田中さんは田中市", "Person 1さんは田中市"),
        ("Tanaka Taro/田中太郎", "田中太郎が確認", "Person 1が確認"),
        ("Example, Max (Brake Control)", "Max Example: Brake Control", "Person 1: Brake Control"),
        ("王小明（制动部）", "制动部的王小明", "制动部的Person 1"),
        ("品質保証部", "品質保証部が確認", "品質保証部が確認"),
        ("Max", "Max. speed, Max", "Max. speed, Max"),
        ("Ann Example", "Joann Example, Ann Examples", "Joann Example, Ann Examples"),
        ("X", "请联系wang@example.com确认故障", "请联系(e-mail address)确认故障"),
    ],
)  # fmt: skip
def test_names_in_any_script(shown, written, without):
    people = People()
    people.add({"accountId": "1", "displayName": shown})
    assert people.without(written) == without


def test_a_ticket_in_chinese(signed_in, jira):
    robot = {"accountId": "bot", "displayName": "Robot", "accountType": "app"}
    log = [f"{n} 正常" for n in range(100)]
    log[50] = "50 左前轮速传感器故障"
    jira.issue["fields"] |= {
        "summary": "急刹车时左前轮抱死",
        "description": "{noformat}" + "\n".join(log) + "{noformat}",
    }  # fmt: skip
    jira.comments = [
        comment("06T08:00", robot, "构建4711成功"), comment("06T09:00", robot, "构建4712失败"),
    ]  # fmt: skip
    t = ticket(signed_in)
    assert t["title"] == "急刹车时左前轮抱死" and "50 左前轮速传感器故障" in t["text"]
    assert "构建4711成功" in t["text"] and "构建4712失败" in t["text"]


# ---------------------------------------------------------------- several tickets


def test_several_tickets(signed_in, jira):
    a, b = tickets(signed_in, "BRAKE-147", "brake-98", "BRAKE-147")
    assert (a["key"], b["key"]) == ("BRAKE-147", "BRAKE-98")
    assert a["others"] == [
        {"key": "BRAKE-98", "url": b["url"], "title": b["title"], "status": "Done"}
    ]
    assert b["others"][0]["key"] == "BRAKE-147"
    assert a["text"] == ticket(signed_in)["text"], "there is room for both"
    assert "About the project: The brakes" in a["text"] and "About the project" not in b["text"]
    assert "Project: Brakes of Model A (Chassis)" in b["text"]
    assert (a["stage"], b["stage"]) == ("doing", "done")
    jira.issue["fields"]["status"] = {"name": "Open", "statusCategory": {"key": "undefined"}}
    assert ticket(signed_in)["stage"] == ""
    detail = tickets(signed_in, "BRAKE-147", "BRAKE-5", status=502)["detail"]
    assert detail.startswith("BRAKE-5: There is no such ticket")
    tickets(signed_in, "A-1", "A-2", "A-3", "A-4", status=422)
    tickets(signed_in, status=422)


def test_tickets_that_are_only_named(signed_in, jira):
    jira.issue["fields"]["description"] = (
        "Like BRAKE-12和BRAKE-98, see ISO-26262, BRAKE-147, BRAKE-0"
    )
    jira.comments = [
        comment("06T08:00", BOB, "Now BRAKE-13. And BRAKE-12 again, not XBRAKE-14 or BRAKE-15-a"),
        comment("06T09:00", BOB, "BRAKE-16", visibility={"type": "role", "value": "x"}),
    ]
    assert [x["key"] for x in ticket(signed_in)["others"]] == ["BRAKE-98", "BRAKE-12", "BRAKE-13"]


def test_they_share_the_room(signed_in, jira):
    jira.about = 200, ""
    alone = tickets(signed_in, "BRAKE-98")[0]["text"]
    jira.issue["fields"]["description"] = "word " * 20_000
    jira.comments = [comment("06T08:00", BOB, f"Comment {i} {'x' * 50}") for i in range(200)]
    long, short = tickets(signed_in, "BRAKE-147", "BRAKE-98")
    most = get_settings().ai_list_chars // 4
    assert short["text"] == alone, "a short one stays complete"
    assert most * 0.8 < len(long["text"]) + len(short["text"]) < most + 40


def test_a_name_from_another_ticket(signed_in, jira):
    issue = jira.others["BRAKE-98"][0]
    issue["fields"]["description"] = "Dora Example knows more."
    jira.issue["fields"]["reporter"] = {"name": "dora", "displayName": "Dora Example"}
    assert "somebody knows more." in tickets(signed_in, "BRAKE-147", "BRAKE-98")[1]["text"]


def test_a_question_about_several(signed_in, blf, endpoint):
    client, mid = signed_in, blf["id"]
    a = ask(client, mid, tickets=["BRAKE-147", "BRAKE-98"])
    assert [(x["id"], x["detail"]) for x in a["steps"]] == [("E1", "BRAKE-147"), ("E2", "BRAKE-98")]
    assert a["most_steps"] == 14 and [x["ticket"]["stage"] for x in a["steps"]] == ["doing", "done"]
    row = next(x for x in client.get(url(mid)).json() if x["id"] == a["id"])
    assert row["tickets"] == a["tickets"]
    endpoint.says(action("find_signals", text="brake"), FINISH, report())
    a = run(client, mid, a)
    assert a["state"] == "done" and a["steps"][2]["id"] == "E3"
    b = ask(client, mid, after=a["id"], question="Are you sure?")
    assert b["tickets"] == a["tickets"] and b["steps"] == []
    endpoint.says(FINISH, report())
    run(client, mid, b)
    for x in endpoint.asked:
        said = x["messages"][1]["content"]
        assert said.count("The wheel speed sensor was replaced") == 1
        assert said.count("The plug of the sensor had water in it") == 1
        assert "several tickets" in x["messages"][0]["content"]


# ---------------------------------------------------------------- the issues in a ticket


def issues(b, *texts, status=200):
    r = b.post(f"{URL}/issues", json={"tickets": texts})
    assert r.status_code == status, r.text
    return r.json()


def said(*rows):
    return {"issues": [{"ticket": t, "title": x, "solved": y} for t, x, y in rows]}


def test_the_ai_lists_the_issues(signed_in, endpoint):
    lamp = "The brake lamp stays on"
    endpoint.says(said(("", " The pedal\nvibrates ", None), ("X-1", lamp, "true"), ("", "", False),
                       ("", "the pedal vibrates", False), ("", "long " * 100, False)))  # fmt: skip
    found = issues(signed_in, "BRAKE-152")
    assert found[:2] == [
        {"ticket": "BRAKE-152", "title": "The pedal vibrates", "solved": False},
        {"ticket": "BRAKE-152", "title": lamp, "solved": True},
    ]
    assert len(found) == 3 and len(found[2]["title"]) <= 140
    assert endpoint.question() == ticket(signed_in, "BRAKE-152")["text"], "what the form shows"


def test_the_issues_of_several_tickets(signed_in, endpoint):
    rows = [("brake-98", "The speed is 0", True), ("BRAKE-147", "The wheel locks", False)]
    endpoint.says(said(*rows, ("BRAKE-5", "Of no ticket", False)))
    found = issues(signed_in, "BRAKE-147", "BRAKE-98")
    assert [x["ticket"] for x in found] == ["BRAKE-98", "BRAKE-147"]
    endpoint.says(said(*(("BRAKE-98", f"Issue {i}", False) for i in range(30))))
    assert len(issues(signed_in, "BRAKE-147", "BRAKE-98")) == 10


def test_a_ticket_without_issues(signed_in, endpoint):
    endpoint.says({"issues": None})
    assert issues(signed_in, "BRAKE-152") == []
    endpoint.says("What?", said(("", "It locks", False)))
    assert len(issues(signed_in, "BRAKE-152")) == 1, "it is asked a second time"


def test_no_issues_without_a_token_or_an_ai(client, endpoint, jira, monkeypatch):
    issues(client, "BRAKE-152", status=409)
    issues(client, status=422)
    enter(client)
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    issues(client, "BRAKE-152", status=404)
    assert not endpoint.asked and not any("BRAKE-152" in x for x in jira.asked)
    forget(client)


# ---------------------------------------------------------------- the assistant


def test_the_assistant_begins_with_the_ticket(signed_in, blf, endpoint, jira):
    client, mid = signed_in, blf["id"]
    a = ask(client, mid, tickets=["BRAKE-147"])
    assert [x["key"] for x in a["tickets"]] == ["BRAKE-147"]
    assert a["tickets"][0]["title"].startswith("Front left")
    first = a["steps"][0]
    assert (first["id"], first["title"], first["detail"]) == (
        "E1", "Read the ticket", "BRAKE-147",
    )  # fmt: skip
    assert first["text"] == ticket(client)["text"] and a["most_steps"] == 13
    asked = len(jira.asked)
    forget(client)  # it is not needed any more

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
        assert "E1: read_ticket (BRAKE-147)" in said and "Result:\nTicket BRAKE-147" in said
        assert "Actions left before the report: 13" not in said
        assert "belongs to a ticket in Jira" in x["messages"][0]["content"]
        assert "several problems" in x["messages"][0]["content"]
        assert "read_ticket" not in x["messages"][0]["content"]
    assert "Actions left before the report: 12" in endpoint.question(0)
    tire, brake = a["result"]["causes"]
    assert (tire["likelihood"], tire["evidence"]) == ("low", []), "a ticket is no proof"
    assert brake["evidence"] == ["E2"]

    # The next question still knows it, and one without a ticket gets no rules for it.
    b = ask(client, mid, after=a["id"], question="Are you sure?")
    assert b["tickets"] == a["tickets"] and b["steps"] == []
    endpoint.says(FINISH, report())
    run(client, mid, b)
    assert endpoint.question().count("The wheel speed sensor was replaced") == 1
    assert "belongs to a ticket" in endpoint.asked[-1]["messages"][0]["content"]
    c = ask(client, mid)
    assert c["tickets"] == []
    endpoint.says(FINISH, report())
    run(client, mid, c)
    assert "ticket" not in endpoint.asked[-1]["messages"][0]["content"].lower()


def test_a_long_ticket_is_never_shortened_for_the_ai(signed_in, blf, endpoint, jira, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 8000)
    jira.issue["fields"]["description"] = "The end of it is important. " * 200
    a = ask(signed_in, blf["id"], tickets=["BRAKE-147"])
    endpoint.says(*(action("find_signals", text=x) for x in ("a", "e", "i", "o")), FINISH, report())
    a = run(signed_in, blf["id"], a)
    assert a["steps"][0]["text"] in endpoint.question()


def test_with_a_skill(signed_in, blf, endpoint):
    skill = signed_in.get(f"{API}/skills").json()["skills"][0]["id"]
    a = ask(signed_in, blf["id"], tickets=["BRAKE-147"], skill=skill)
    endpoint.says(FINISH, report())
    a = run(signed_in, blf["id"], a)
    assert [x["title"] for x in a["steps"]] == ["Read the ticket", "Use a skill"]
    assert [x["id"] for x in a["steps"]] == ["E1", "E2"]


def test_requirements_that_the_ticket_names(signed_in, blf, endpoint, jira):
    rows = "ID,Text\nBRK-7,The horn shall sound.\nBRK-8,The front wheel shall never lock.\n"
    x = add(signed_in, "Brake.csv", rows.encode())
    try:
        jira.issue["fields"]["description"] = "It is against BRK-7."
        a = ask(signed_in, blf["id"], tickets=["BRAKE-147"])
        endpoint.says(FINISH, report())
        a = run(signed_in, blf["id"], a)
        assert [(x["id"], x["detail"]) for x in a["steps"]] == [
            ("E1", "BRAKE-147"),
            ("E2", "BRK-7"),
        ]
        assert a["most_steps"] == 14
        jira.issue["fields"]["description"] = "It locks."
        a = ask(signed_in, blf["id"], tickets=["BRAKE-147"], question="Why?")
        endpoint.says(FINISH, report())
        assert run(signed_in, blf["id"], a)["steps"][1]["detail"] == "BRK-8", "by its title"
    finally:
        signed_in.delete(f"{API}/knowledge/{x['id']}")


def test_no_question_without_the_ticket(signed_in, blf, jira):
    before = signed_in.get(url(blf["id"])).json()
    jira.status = 404
    assert "no such ticket" in ask(signed_in, blf["id"], 502, tickets=["BRAKE-1"])["detail"]
    assert signed_in.get(url(blf["id"])).json() == before


def test_not_where_everybody_could_read_it(signed_in, blf, jira, monkeypatch):
    workspace = signed_in.get(f"{API}/measurements/{blf['id']}").json()["workspace_id"]
    monkeypatch.setattr("app.agent.runs.EXAMPLES", workspace)
    asked = len(jira.asked)
    detail = ask(signed_in, blf["id"], 403, tickets=["BRAKE-147"])["detail"]
    assert "Everybody on this server" in detail and len(jira.asked) == asked


def test_the_step_is_not_kept_in_a_case():
    step = {"id": "E1", "state": "done", "text": "Ticket", "sources": [], "ticket": {"key": "A-1"}}
    talk = type("Talk", (), {"steps": [step, step | {"id": "E2", "ticket": None}]})
    assert [x["id"] for x in evidence.usable([talk])] == ["E2"]
    assert "ticket" in kept_analyses.OF_STEP
