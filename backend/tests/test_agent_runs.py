"""The assistant works without a browser."""

import signal
import threading
import time
from datetime import timedelta

import pytest
from conftest import API, wait_for
from sqlalchemy import update
from test_admin import root  # noqa: F401
from test_ai_tokens import save
from test_assistant import FINISH, action, ask, report, step, url
from test_auth import entra  # noqa: F401
from test_workspaces import add, create, person, share

from app.agent import runner, runs
from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Analysis, User, utcnow

pytestmark = pytest.mark.usefixtures("entra")


@pytest.fixture
def server(monkeypatch, endpoint):
    monkeypatch.setattr(get_settings(), "ai_background", 2)
    monkeypatch.setattr(runner, "SOON", 0.05)
    yield endpoint
    wait_for(lambda: not runner._here)


@pytest.fixture
def ann(samples):
    """Her browser, a workspace, and a recording in it"""
    b, _ = person("Ann")
    space = create(b, "Brakes")
    return b, space, add(b, samples, space).rsplit("/", 1)[-1]


def read(b, mid, a):
    return b.get(url(mid, a["id"])).json()


def until(b, mid, a, state="done"):
    def there():
        now = read(b, mid, a)
        return now if now["state"] == state else None

    return wait_for(there)


def change(a, **values):
    with session_scope() as s:
        s.execute(update(Analysis).where(Analysis.id == a["id"]).values(**values))


def listed(b, space, mid):
    rows = b.get(f"{API}/measurements", params={"also": space}).json()
    return next(x for x in rows if x["id"] == mid)["working"]


def slow(answer, seconds=0.4):
    def do():
        time.sleep(seconds)
        return answer

    return do


def test_an_answer_without_a_browser(ann, root, server):  # noqa: F811
    b, space, mid = ann
    server.says(action("find_signals", text="speed"), slow(FINISH), report())
    a = ask(b, mid)
    assert a["background"] and not a["paused"]

    def second():
        rows = listed(root, space, mid)
        return rows if rows and rows[0]["step"] == 2 else None

    (row,) = wait_for(second)  # an administrator sees how far it is
    assert row["by"] == "Ann" and row["most_steps"] == 12 and not row["paused"]
    now = until(b, mid, a)  # nobody has asked for a step
    assert [x["title"] for x in now["steps"]] == ["Find signals"]
    assert now["result"]["summary"] == "The driver brakes."
    assert listed(root, space, mid) == []


def test_who_sees_that_it_works(ann, root, endpoint):  # noqa: F811
    b, space, mid = ann
    ask(b, mid)
    (bob, name), (eve, _) = person("Bob"), person("Eve")
    share(b, space, name)
    b.patch(f"{API}/measurements/{mid}", json={"shared": True})
    assert len(listed(bob, None, mid)) == len(listed(root, space, mid)) == 1
    assert listed(eve, None, mid) == [], "she can only open the recording"
    # Else it is in the list of everybody in the next tests.
    b.patch(f"{API}/measurements/{mid}", json={"shared": False})


def test_stopping_and_going_on(ann, server):
    b, _, mid = ann
    server.says(slow(action("find_signals", text="speed")))
    a = ask(b, mid)
    wait_for(lambda: server.asked)
    assert b.post(url(mid, a["id"], "stop")).json()["state"] == "stopped"
    wait_for(lambda: not runner._here)
    assert read(b, mid, a)["steps"] == [] and len(server.asked) == 1
    server.says(FINISH, report())
    assert b.post(url(mid, a["id"], "continue")).json()["background"]
    until(b, mid, a)


def test_an_own_token_needs_the_browser(ann, server):
    b, space, mid = ann
    server.says("OK")
    save(b, token="own-token-of-ann-1234")
    a = ask(b, mid)
    assert not a["background"] and not a["paused"]
    runner.pick_up()
    assert not runner._here
    change(a, updated_at=utcnow() - timedelta(minutes=2))
    runner.pick_up()
    assert not runner._here, "the server cannot open the token, and must not use its own"
    assert read(b, mid, a)["paused"] and listed(b, space, mid)[0]["paused"]
    server.says(action("find_signals", text="speed"))
    assert not step(b, mid, a)["paused"]
    assert server.headers[-1]["Authorization"] == "Bearer own-token-of-ann-1234"
    # With the token of the server, it goes on without her.
    b.post(url(mid, a["id"], "stop"))
    b.put(f"{API}/ai/token/used", json={"used": False})
    server.says(FINISH, report())
    assert b.post(url(mid, a["id"], "continue")).json()["background"]
    until(b, mid, a)
    assert server.headers[-1]["Authorization"] == "Bearer secret"


def lost(b, mid, monkeypatch, **values):
    """A question of a server that is not there any more"""
    with monkeypatch.context() as x:
        x.setattr(runner, "begin", lambda a: None)
        a = ask(b, mid)
    change(a, updated_at=utcnow() - timedelta(minutes=5), **values)
    return a


def test_after_a_restart(ann, server, monkeypatch):
    b, _, mid = ann
    a = lost(b, mid, monkeypatch, busy_until=utcnow() + timedelta(minutes=1))
    runner.pick_up()
    assert not runner._here, "another process works on it"
    change(a, busy_until=utcnow() - timedelta(seconds=1))
    server.says(FINISH, report())
    runner.pick_up()
    until(b, mid, a)


def test_a_question_that_stops_the_server(ann, server, monkeypatch):
    b, _, mid = ann
    a = lost(b, mid, monkeypatch)
    monkeypatch.setattr(runner, "_take", lambda i: None)
    for _ in range(runner.MOST_LOST):
        assert read(b, mid, a)["state"] == "running"
        past = utcnow() - timedelta(minutes=5)
        change(a, busy_until=past, updated_at=past)
        runner.pick_up()
    now = read(b, mid, a)
    assert now["state"] == "failed" and "stopped several times" in now["error"]
    assert server.asked == []


def test_a_planned_stop_gives_the_step_back(ann, server):
    b, _, mid = ann
    server.says(slow(action("find_signals", text="speed")), FINISH, report())
    a = ask(b, mid)
    wait_for(lambda: server.asked)
    runner.leave()
    with session_scope() as s:
        assert s.get_one(Analysis, a["id"]).busy_until is None
    until(b, mid, a)


@pytest.mark.parametrize("what", ["access", "team", "account", "recording"])
def test_what_has_changed_since_the_question(ann, server, monkeypatch, what):
    b, space, mid = ann
    bob, name = person("Bob")
    share(b, space, name)
    a = lost(bob, mid, monkeypatch)
    with session_scope() as s:
        bobs = s.get_one(User, s.get_one(Analysis, a["id"]).user_id)
        if what == "team":
            bobs.in_team.until = utcnow()
        if what == "account":
            bobs.active = False
        bobs_id = bobs.id
    if what == "access":
        assert b.delete(f"{API}/workspaces/{space}/members/{bobs_id}").status_code == 204
    if what == "recording":
        b.delete(f"{API}/measurements/{mid}")
    runner.pick_up()

    def ended():
        with session_scope() as s:
            x = s.get_one(Analysis, a["id"])
            return x.error if x.state == "failed" else None

    words = {"access": "no longer has access", "team": "Join a team first",
             "account": "no longer sign in", "recording": "was deleted"}  # fmt: skip
    assert words[what] in wait_for(ended)
    assert server.asked == [], "nothing was sent"


def test_all_questions_go_on_side_by_side(ann, server):
    b, _, mid = ann
    server.says(*[slow(FINISH, 0.1) for _ in range(5)])

    def any_answer():
        told = server.now.body["messages"][1]["content"]
        return report() if "Now write the report" in told else FINISH

    server.answers[:] = [any_answer] * 10
    asked = [ask(b, mid, question=f"Question {i}?") for i in range(5)]
    for a in asked:
        until(b, mid, a)
    assert len(server.asked) == 10, "each step only once"


def test_the_number_of_the_step():
    def at(*states):
        return runs.step_now(
            Analysis(steps=[{"action": "", "state": x} for x in states], context={})
        )

    assert (at(), at("waiting"), at("done"), at("done", "waiting")) == (1, 1, 2, 2)
    assert at(*["done"] * 12) == 12


def test_in_a_container_of_its_own(ann, server, monkeypatch):
    b, _, mid = ann
    monkeypatch.setattr(get_settings(), "assistant_containers", 2)
    server.says(FINISH, report())
    a = ask(b, mid)
    assert a["background"] and not a["paused"], "nobody has to keep the browser open"
    runner.pick_up(timedelta(0))
    assert not runner.here() and not runner._here, "the API does not work on it"
    assert read(b, mid, a)["state"] == "running" and not server.asked
    monkeypatch.setattr(runner, "_alone", True)  # from here on, this is the container
    runner.pick_up()
    assert not runner._here, "it can also be that somebody works on it"
    runner.pick_up(timedelta(0))
    until(b, mid, a)


def test_the_program(monkeypatch, tmp_path):
    """It stops when it is asked to, and says that it lives as long as it does not."""
    monkeypatch.setattr(runner, "ALIVE", tmp_path / "alive")
    monkeypatch.setattr(runner, "_alone", False)
    monkeypatch.setattr(runner, "NOW", 0.01)
    handlers = {}
    monkeypatch.setattr(runner.signal, "signal", handlers.__setitem__)
    program = threading.Thread(target=runner.main)
    program.start()
    wait_for(runner.ALIVE.exists)
    assert program.is_alive()
    handlers[signal.SIGTERM]()
    program.join(10)
    assert not program.is_alive()
