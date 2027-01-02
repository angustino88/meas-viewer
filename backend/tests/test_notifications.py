"""What is behind the bell, who is told what, and the e-mails."""

from datetime import timedelta

import pytest
from conftest import API
from fake_smtp import FakeSmtp
from pydantic import SecretStr
from test_admin import ADMIN, give, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_feedback import change, say, write
from test_root_ca import PEM, signed  # noqa: F401
from test_teams import (
    answer,
    answer_new,
    ask,
    ask_new,
    member,
    new_one,
    proxy,
    state,
    team_of,
    visitor,
    waiting,
)
from test_workspaces import WS, add, create, me, person, share

from app.core.config import Settings
from app.core.db import session_scope
from app.domain.models import MailState, Notification, User, utcnow
from app.services import mail, notifications
from app.services.notifications import Topic, send_waiting

pytestmark = pytest.mark.usefixtures("entra")
URL = f"{API}/notifications"


@pytest.fixture(autouse=True)
def empty(client):
    """Nothing of the tests before is sent, and no administrator of theirs is told anything."""
    with session_scope() as s:
        s.query(Notification).delete()
        s.query(User).update({"admin": False})


@pytest.fixture
def smtp(entra, monkeypatch):  # noqa: F811
    with FakeSmtp() as server:
        for name, value in {
            "email_host": "127.0.0.1", "email_port": server.port, "email_use_tls": False,
            "default_from_email": "Lab <meadas@example.com>", "public_url": "https://meadas.test/",
        }.items():  # fmt: skip
            monkeypatch.setattr(entra, name, value)
        yield server


def bell(b):
    r = b.get(URL)
    assert r.status_code == 200, r.text
    return r.json()


def unread(b):
    return [x["title"] for x in bell(b)["items"] if not x["read"]]


def later(**time):
    """As if this time has passed since everything was told"""
    with session_scope() as s:
        for x in s.query(Notification):
            x.created_at -= timedelta(**time)
            x.mail_at = x.mail_at and x.mail_at - timedelta(**time)


def deliver():
    later(minutes=2)
    return send_waiting()


def states(b):
    with session_scope() as s:
        rows = s.query(Notification).where(Notification.user_id == me(b))
        return [x.mail for x in rows.order_by(Notification.created_at)]


# ---------------------------------------------------------------- who is told what


def test_joining_a_team():
    (vic, _), (ann, _), (eve, _) = visitor(), person("Ann"), person("Eve")
    team = team_of(ann)
    (kim, _), (pia, _) = member("Kim", team, "manager"), member("Pia", team)
    title = "Vic requests to join Team Ann"
    ask(vic, team, "I look at brake tests")
    for b in (ann, kim):
        x = bell(b)["items"][0]
        link = f"#/team/{team}"
        assert (x["title"], x["text"], x["link"]) == (title, "I look at brake tests", link)
        assert x["topic"] == "teams"
    assert unread(eve) == unread(pia) == unread(vic) == []

    # One answers, and there is nothing left to do for all.
    answer(ann, team, waiting(ann, team)[0], False, "Please write more.")
    assert unread(ann) == unread(kim) == []
    x = bell(vic)["items"][0]
    assert x["title"] == "Your request to join Team Ann was declined"
    assert x["text"] == "Please write more." and x["link"] == "#/team"

    # The question comes back, once, and goes when it is withdrawn.
    ask(vic, team)
    assert unread(kim) == [title]
    vic.delete(f"{API}/teams/requests")
    assert unread(kim) == []

    # A proxy hears about it too, and the manager about the answer.
    proxy(ann, team, me(ann), me(pia))
    assert unread(pia) == ["You are the proxy for Ann in Team Ann"]
    assert unread(kim) == ["Pia is the proxy for Ann in Team Ann"]
    ask(vic, team)
    assert unread(pia)[0] == title
    answer(pia, team, waiting(pia, team)[0], True)
    assert unread(ann) == ["Pia approved the request of Vic for you"]
    assert unread(vic) == ["You are now a member of Team Ann"]
    vic.put(f"{API}/teams/requests/seen")  # closed on the page with all files
    assert unread(vic) == []
    ann.delete(f"{API}/teams/{team}/people/{me(ann)}/proxy")
    assert unread(pia) == []

    vic.delete(f"{API}/teams/{team}/people/{me(vic)}")
    assert "Vic has left Team Ann" in unread(kim)


def test_a_new_team(root):  # noqa: F811
    (vic, _), (ann, _) = visitor(), person("Ann")
    ask_new(vic, "Steering", "4711", "All about it")
    (x,) = bell(root)["items"]
    assert x["title"] == "Vic requests the new team Steering" and x["link"] == "#/admin"
    assert x["text"] == "Cost center 4711. All about it" and unread(ann) == []
    answer_new(root, new_one(root, "Steering"), True)
    assert unread(root) == [] and unread(vic) == ["You are now a member of Steering"]
    team = state(vic)["team"]["id"]
    vic.put(f"{API}/teams/{team}", json={"name": "Steering", "cost_center": "4812"})
    (x,) = (x for x in bell(root)["items"] if not x["read"])
    assert x["title"] == "The cost center of Steering has changed"
    assert x["text"] == "Vic changed it from 4711 to 4812."


def test_nobody_is_told_what_they_did_themselves(root):  # noqa: F811
    ann, _ = person("Ann")
    give(root, me(ann), True)
    assert unread(ann) == ["You are now an administrator"]
    ann.put(f"{URL}/read", json={})
    give(ann, me(ann), False)
    assert unread(ann) == []
    give(root, me(ann), True)
    give(root, me(ann), False)
    assert unread(ann)[0] == "You are no longer an administrator"


def test_sharing(samples):
    (ann, _), (bob, bobs) = person("Ann"), person("Bob")
    w = create(ann, "Brakes")
    share(ann, w, bobs)
    x = bell(bob)["items"][0]
    assert (x["title"], x["link"]) == ("Ann shares “Brakes” with you", f"#/w/{w}")
    share(ann, w, bobs, can_edit=True)  # not again for another right
    assert len(bell(bob)["items"]) == 1
    bob.put(f"{WS}/{w}/seen")
    assert unread(bob) == []

    # Removed before it was opened
    ann.delete(f"{WS}/{w}/members/{me(bob)}")
    share(ann, w, bobs)
    assert len(unread(bob)) == 1
    ann.delete(f"{WS}/{w}/members/{me(bob)}")
    assert unread(bob) == []


def test_asking_for_access(samples):
    (ann, _), (bob, bobs) = person("Ann"), person("Bob")
    w = create(ann, "Brakes")
    m = add(ann, samples, w).rpartition("/")[2]
    for _ in range(2):
        assert bob.post(f"{API}/access-requests", json={"measurement_id": m}).status_code == 202
    [x] = bell(ann)["items"]
    assert "Bob requests access to" in x["title"] and x["text"] == "To open sample.asc."
    share(ann, w, bobs)
    assert unread(ann) == [] and len(unread(bob)) == 1
    bob.post(f"{API}/access-requests", json={"measurement_id": m})
    assert unread(ann) == []

    # A question about a workspace that is gone leads nowhere.
    more = create(ann, "Old")
    carla, _ = person("Carla")
    carla.post(f"{API}/access-requests", json={"workspace_id": more})
    assert len(unread(ann)) == 1
    ann.delete(f"{WS}/{more}")
    assert unread(ann) == []


def test_asking_for_my_workspace():
    """There is nothing to agree to, so the person hears how to share it."""
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    r = bob.post(f"{API}/access-requests", json={"workspace_id": me(ann)})
    assert r.status_code == 202 and ann.get(f"{API}/access-requests").json() == []
    (x,) = bell(ann)["items"]
    assert x["title"] == "Bob requests access to “My workspace”" and "move it" in x["text"]


def test_a_workspace_from_another_team(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    w = create(ann, "Brakes")
    r = root.put(f"{ADMIN}/workspaces/{w}/team", json={"team_id": team_of(bob)})
    assert r.status_code == 200, r.text
    assert unread(bob) == ["Root transferred “Brakes” to Team Bob"]


def test_feedback(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    give(root, me(bob), True)
    bob.put(f"{URL}/read", json={})
    f = write(ann, "No curves")
    n = f["number"]
    assert unread(root) == unread(bob) == [f"Ann has sent #{n}: No curves"]
    assert bell(root)["items"][0]["link"] == f"#/feedback/board/{n}"
    say(root, f, "Which file? A secret one")
    assert unread(root) == unread(bob) == []  # it was answered
    x = bell(ann)["items"][0]
    assert x["title"] == f"There is an answer to your request #{n}: No curves"
    assert x["link"] == f"#/feedback/{n}" and "secret" not in str(x)
    ann.put(f"{API}/feedback/{f['id']}/seen")
    assert unread(ann) == []

    # From now on only the one who works on it
    change(root, f, assigned_to_id=me(bob))
    say(ann, f, "This one")
    assert unread(root) == [] and unread(bob) == [f"Ann has answered in #{n}: No curves"]
    bob.put(f"{API}/feedback/{f['id']}/seen")
    assert unread(bob) == []
    change(bob, f, state="done")
    assert unread(ann) == [f"Done: your request #{n}: No curves"]
    bob.delete(f"{API}/feedback/{f['id']}")
    assert bell(ann)["items"] == []


# ---------------------------------------------------------------- the list


def tell(b, about="x", title="Title", **more):
    with session_scope() as s:
        notifications.tell(s, [s.get(User, me(b))], Topic.WORKSPACES, about, title, **more)


def test_the_list_is_only_for_the_person():
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    for i in range(notifications.MOST + 2):
        tell(ann, f"a{i}", f"Title {i}")
    shown = bell(ann)
    assert shown["unread"] == notifications.MOST + 2 and len(shown["items"]) == notifications.MOST
    assert bell(bob)["items"] == [] and bell(bob)["unread"] == 0
    ids = [shown["items"][0]["id"]]
    assert bob.put(f"{URL}/read", json={"ids": ids}).status_code == 204
    assert bell(ann)["unread"] == notifications.MOST + 2
    ann.put(f"{URL}/read", json={"ids": ids})
    assert bell(ann)["unread"] == notifications.MOST + 1 and bell(ann)["items"][0]["read"]
    ann.put(f"{URL}/read", json={})
    assert bell(ann)["unread"] == 0


def test_the_same_is_only_there_once():
    ann, _ = person("Ann")
    tell(ann, title="One")
    tell(ann, title="Two" * 200)
    [x] = bell(ann)["items"]
    assert x["title"].startswith("TwoTwo") and len(x["title"]) == 300
    ann.put(f"{URL}/read", json={})
    tell(ann, title="Three")
    assert [x["title"][:3] for x in bell(ann)["items"]] == ["Thr", "Two"]


def test_old_ones_go():
    ann, _ = person("Ann")
    tell(ann, "old")
    later(days=91)
    tell(ann, "new")
    with session_scope() as s:
        notifications.forget_old(s)
    assert len(bell(ann)["items"]) == 1


# ---------------------------------------------------------------- e-mails


def test_without_a_mail_server_there_are_no_mails(root):  # noqa: F811
    ann, _ = person("Ann")
    tell(ann)
    assert states(ann) == ["none"] and send_waiting() == 0
    assert bell(ann)["mail"]["address"] is None
    assert root.get(f"{ADMIN}/mail").json() == {"sender": None, "problems": 0}
    assert root.post(f"{ADMIN}/mail/test").status_code == 409


def test_an_email(smtp):
    ann, name = person("Ann")
    tell(ann, title="Bob & Co share\r\n“Brakes”", text="<b>One</b>\n.two", link="#/w/1")
    assert send_waiting() == 0  # it is given a minute to be read in the tool
    assert deliver() == 1 and send_waiting() == 0
    [m] = smtp.mails
    assert m["To"] == name and m["From"] == "Lab <meadas@example.com>"
    assert m["Subject"] == "[MEADAS] Bob & Co share “Brakes”"
    assert m["Auto-Submitted"] == "auto-generated"
    assert m["Message-ID"].endswith("@example.com>")
    bodies = (m.get_body((x,)).get_content() for x in ("plain", "html"))
    plain, page = (x.replace("\r\n", "\n") for x in bodies)
    assert "https://meadas.test/#/w/1" in plain and "<b>One</b>\n.two" in plain
    assert "https://meadas.test/#/w/1" in page and "&lt;b&gt;One" in page and "Bob &amp; Co" in page
    assert states(ann) == ["sent"]


def test_what_was_read_or_is_not_wanted_is_not_sent(smtp):
    ann, name = person("Ann")
    assert bell(ann)["mail"] == {
        "address": name, "topics": {"teams": True, "workspaces": True, "feedback": True},
    }  # fmt: skip
    tell(ann, "read")
    ann.put(f"{URL}/read", json={})
    assert deliver() == 0

    tell(ann, "off after it")
    ann.put(f"{URL}/mail", json={"topic": "workspaces", "wanted": False})
    assert deliver() == 0 and bell(ann)["mail"]["topics"]["workspaces"] is False
    tell(ann, "off")
    assert deliver() == 0 and len(unread(ann)) == 2  # they are still behind the bell
    ann.put(f"{URL}/mail", json={"topic": "workspaces", "wanted": True})
    tell(ann, "on")
    assert deliver() == 1 and len(smtp.mails) == 1
    assert ann.put(f"{URL}/mail", json={"topic": "x", "wanted": True}).status_code == 422


def test_not_too_many_about_the_same(smtp):
    ann, _ = person("Ann")
    for _ in range(3):
        tell(ann)
        deliver()
        ann.put(f"{URL}/read", json={})
    assert len(smtp.mails) == 1 and len(bell(ann)["items"]) == 3
    later(hours=1)
    tell(ann)
    assert deliver() == 1


def test_what_is_still_unread_does_not_stop_the_next_email(smtp):
    ann, _ = person("Ann")
    tell(ann, title="One")
    assert deliver() == 1
    tell(ann, title="Two")  # within the hour
    assert deliver() == 0 and unread(ann) == ["Two"]
    later(hours=1)
    tell(ann, title="Three")
    tell(ann, title="Four")  # it waits already
    assert deliver() == 1 and unread(ann) == ["Four"]
    assert [m["Subject"] for m in smtp.mails] == ["[MEADAS] One", "[MEADAS] Four"]
    assert len({m["Message-ID"] for m in smtp.mails}) == 2


def test_unread_from_before_the_mail_server(entra, request):  # noqa: F811
    ann, _ = person("Ann")
    tell(ann, title="One")
    assert states(ann) == ["none"]
    request.getfixturevalue("smtp")
    tell(ann, title="Two")
    assert deliver() == 1 and unread(ann) == ["Two"] and states(ann) == ["sent"]


def test_the_address(smtp):
    ann = sign_in("Ann", preferred_username="ann@corp.internal.net", email=" ann@example.com ")
    assert bell(ann)["mail"]["address"] == "ann@example.com"
    bob = sign_in("Bob", preferred_username="bob@example.com", email="not an address")
    assert bell(bob)["mail"]["address"] == "bob@example.com"
    for x in ("", None, "a", "a@b", "a@b.c d", "a b@c.de", "A <a@b.de>", "a@b.de,c@d.de"):
        assert not mail.is_address(x), x
    assert not mail.is_address("a\n@b.de")
    assert mail.is_address("ann.o'hara+1@mail.example.com")


def test_a_mail_server_that_is_down(smtp, entra, monkeypatch, root, caplog):  # noqa: F811
    (ann, name), (bob, _) = person("Ann"), person("Bob")
    monkeypatch.setattr(entra, "email_port", 1)
    tell(ann)
    tell(bob)
    assert deliver() == 0
    assert root.get(f"{ADMIN}/mail").json()["problems"] == 1  # the second was not even tried
    r = root.post(f"{ADMIN}/mail/test")
    assert r.status_code == 502 and "cannot be reached" in r.json()["detail"]

    monkeypatch.setattr(entra, "email_port", smtp.port)
    assert send_waiting() == 1  # Bob
    later(hours=1)
    assert send_waiting() == 1 and states(ann) == ["sent"]
    assert root.get(f"{ADMIN}/mail").json() == {"sender": "Lab <meadas@example.com>", "problems": 0}
    assert name not in caplog.text


def test_giving_up(smtp, root, caplog):  # noqa: F811
    ann, name = person("Ann")
    smtp.refuse = "450 later"
    tell(ann)
    with session_scope() as s:
        s.query(Notification).update({"mail_at": utcnow()})
    for _ in range(len(notifications.AGAIN) + 1):
        assert states(ann) == ["waiting"] and send_waiting() == 0
        with session_scope() as s:
            s.query(Notification).update({"mail_at": utcnow()})
    assert states(ann) == ["failed"]
    smtp.refuse = "550 no such person"  # for ever
    tell(ann, "other")
    assert deliver() == 0 and set(states(ann)) == {"failed"}
    assert root.get(f"{ADMIN}/mail").json()["problems"] == 2
    assert name not in caplog.text


def test_too_old_and_people_who_left(smtp, monkeypatch):
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    tell(ann)
    tell(bob)
    with session_scope() as s:
        s.get(User, me(bob)).active = False
        ids = {x.user_id: x.id for x in s.query(Notification)}
    assert deliver() == 1
    tell(ann, "old")
    later(days=3)
    assert send_waiting() == 0
    with session_scope() as s:
        assert {x.mail for x in s.query(Notification)} == {MailState.SENT, MailState.NONE}
    assert len(ids) == 2


def test_only_one_worker_sends_it(smtp):
    ann, _ = person("Ann")
    tell(ann)
    later(minutes=2)
    with session_scope() as s:
        [x] = [x.id for x in s.query(Notification)]
    assert notifications._take(x)[0] == 1
    assert send_waiting() == 0  # another one has it, or has disappeared with it
    later(minutes=11)
    assert send_waiting() == 1


def test_the_test_of_an_administrator(smtp, root):  # noqa: F811
    assert root.post(f"{ADMIN}/mail/test").status_code == 204
    assert smtp.mails[0]["Subject"] == "[MEADAS] Test of Meadas"
    ann, _ = person("Ann")
    assert ann.post(f"{ADMIN}/mail/test").status_code == 403


def test_encrypted_from_the_start(smtp, entra, monkeypatch, signed, tmp_path):  # noqa: F811
    context, root_certificate = signed
    smtp.socket = context.wrap_socket(smtp.socket, server_side=True)
    monkeypatch.setattr(entra, "email_host", "localhost")
    monkeypatch.setattr(entra, "email_use_ssl", True)
    test = mail.Mail("1", "ann@example.com", "Test", "Test", "", "#/")
    with pytest.raises(mail.MailFailed, match="(?i)certificate"):
        mail.send(test)  # nobody trusts this server
    assert not smtp.mails
    file = tmp_path / "root.crt"
    file.write_bytes(root_certificate.public_bytes(PEM))
    monkeypatch.setattr(entra, "ca_file", file)
    mail.send(test)
    assert [m["To"] for m in smtp.mails] == ["ann@example.com"]


def test_the_settings():
    good = {
        "email_host": "mail.example.com", "default_from_email": "Meadas <a@example.com>",
        "public_url": "https://meadas.example.com",
    }  # fmt: skip
    Settings(**good).check_mail()
    Settings(**good, email_host_user="a", email_host_password=SecretStr("b")).check_mail()
    ssl = {"email_use_tls": False, "email_use_ssl": True}
    Settings(**good, **ssl, email_host_user="a", email_host_password=SecretStr("b")).check_mail()
    Settings().check_mail()
    for wrong, what in (
        ({"default_from_email": ""}, "DEFAULT_FROM_EMAIL"),
        ({"public_url": "meadas.example.com"}, "PUBLIC_URL"),
        ({"email_host_user": "a", "email_use_tls": False}, "EMAIL_USE_TLS"),
        ({"email_use_tls": True, "email_use_ssl": True}, "Only one of"),
    ):
        with pytest.raises(RuntimeError, match=what):
            Settings(**{**good, **wrong}).check_mail()
