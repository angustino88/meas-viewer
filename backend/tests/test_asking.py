"""The assistant asks the user back."""

from datetime import timedelta

import pytest
from test_admin import root  # noqa: F401
from test_agent_runs import ann, change, listed, read, server, until  # noqa: F401
from test_assistant import FINISH, action, ask, report, run, step, url
from test_auth import entra  # noqa: F401
from test_workspaces import person, share

from app.core.db import session_scope
from app.domain.models import Analysis, utcnow
from app.services import agent, agent_runs, asking

WHICH = {
    "question": "Which stop do you mean?",
    "why": "S1 changes twice",
    "choices": ["At 12.3 s", "At 47.1 s", "I don't know", "At 12.3 s", " "],
}
SHOULD = {"question": "What should have happened?", "why": "The knowledge has no limit"}


def back(*questions):
    return action(asking.ACTION, questions=list(questions or [WHICH]))


def answer(client, mid, a, answers=None, status=200, of=None):
    body = {"step": of or a["steps"][-1]["id"], "answers": answers}
    r = client.post(url(mid, a["id"], "answers"), json=body)
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture
def mid(client, blf):
    yield blf["id"]
    for a in client.get(url(blf["id"])).json():
        client.delete(url(blf["id"], a["id"]))


def test_a_person_answers(client, mid, endpoint):
    endpoint.says(action("find_signals", text="brake"), back(WHICH, SHOULD))
    a = run(client, mid, ask(client, mid))
    assert a["state"] == "asking" and a["steps"][-1]["title"] == "Ask back"
    asked = a["steps"][-1]
    first, second = asked["questions"]
    assert first["choices"] == ["At 12.3 s", "At 47.1 s"], "the form always has the others"
    assert "S1" not in first["why"] and first["answer"] is None and second["choices"] == []
    assert asked["until"] and asked["state"] == "waiting"
    most = a["most_steps"]

    assert step(client, mid, a)["wait"] and len(endpoint.asked) == 2, "nobody works on it"
    answer(client, mid, a, ["one"], 400)
    ask(client, mid, 409, after=a["id"])
    endpoint.says(FINISH, report(assumed=["It is the first one"]))
    now = answer(client, mid, a, ["At 47.1 s", None])
    assert now["state"] == "running" and now["steps"][-1]["detail"] == "1 of 2 answered"
    now = run(client, mid, now)
    text = now["steps"][-1]["text"]
    assert "Answer: At 47.1 s" in text and "Answer: They do not know." in text
    assert text in endpoint.question(
        2
    ) and "You cannot ask the user any more." in endpoint.question(2)
    assert "`assumed`" in endpoint.asked[-1]["messages"][0]["content"] + endpoint.question()
    assert now["result"]["assumed"] == ["It is the first one"]
    assert now["most_steps"] == most, "to ask costs no step"
    answer(client, mid, now, ["late"] * 2, 409)


def test_going_on_without_an_answer(client, mid, endpoint):
    endpoint.says(back(), FINISH, report())
    a = run(client, mid, ask(client, mid))
    now = run(client, mid, answer(client, mid, a))
    assert now["steps"][-1]["skipped"] and "without this" in now["steps"][-1]["text"]
    assert now["result"]["assumed"] == ["Nobody has answered: “Which stop do you mean?”"]


def test_only_when_it_is_wanted(client, mid, endpoint):
    endpoint.says(FINISH, report())
    run(client, mid, ask(client, mid, asking="never"))
    assert asking.ACTION not in str(endpoint.asked)
    endpoint.says(back(), FINISH, report())  # although it cannot
    a = run(client, mid, ask(client, mid, asking="never"))
    assert a["state"] == "done" and "cannot ask the user now" in a["steps"][0]["text"]


def test_one_round_when_needed(client, mid, endpoint):
    endpoint.says(back(), back(SHOULD), FINISH, report())
    a = run(client, mid, ask(client, mid))
    done = run(client, mid, answer(client, mid, a, ["At 12.3 s"]))
    assert done["state"] == "done" and sum(bool(x["questions"]) for x in done["steps"]) == 1


def test_until_the_problem_is_clear(client, mid, endpoint):
    more = [WHICH | {"question": f"Question {n}?"} for n in range(asking.ROUNDS)]
    endpoint.says(*[back(x, SHOULD) for x in more], FINISH, report())
    a = run(client, mid, ask(client, mid, asking="first"))
    assert f"Begin with {asking.ACTION}" in endpoint.question()
    for n in range(asking.ROUNDS):
        assert a["state"] == "asking" and len(a["steps"][-1]["questions"]) == 1
        a = run(client, mid, answer(client, mid, a, [f"answer {n}"]))
    assert a["state"] == "done" and len(a["steps"]) == asking.ROUNDS
    assert "You cannot ask the user any more." in endpoint.question(-2)

    endpoint.says(FINISH, report())  # the next one is not asked first again
    b = run(client, mid, ask(client, mid, after=a["id"], asking="first"))
    assert b["state"] == "done"
    with session_scope() as s:
        assert s.get_one(Analysis, b["id"]).context["asking"] == "needed"


def test_no_question_at_all_and_no_evidence(client, mid, endpoint):
    cause = {"title": "A leak", "likelihood": "high", "why": "It is so", "evidence": ["E2"]}
    endpoint.says(back({"question": " "}), FINISH, report(causes=[cause]), report(causes=[cause]))
    a = run(client, mid, ask(client, mid))
    assert a["state"] == "done" and "no question" in a["steps"][0]["text"]
    endpoint.answers.clear()
    endpoint.says(back(), FINISH, *[report(causes=[cause | {"evidence": ["E1"]}])] * 3)
    a = run(client, mid, ask(client, mid))
    a = run(client, mid, answer(client, mid, a, ["At 12.3 s"]))
    assert a["result"]["causes"][0]["evidence"] == [], "a person has said it, nothing has shown it"
    endpoint.answers.clear()


def test_stopping_while_it_asks(client, mid, endpoint):
    endpoint.says(back())
    a = run(client, mid, ask(client, mid))
    assert client.post(url(mid, a["id"], "stop")).json()["state"] == "stopped"
    answer(client, mid, a, ["x"], 409)
    again = client.post(url(mid, a["id"], "continue")).json()
    assert again["state"] == "asking" and again["steps"][-1]["until"] > a["steps"][-1]["until"]


def test_the_first_look_goes_to_the_time_that_the_person_names():
    a = Analysis(question="Why did it stop?", context={"start_ns": None, "end_ns": None})
    m = type("M", (), {"duration_ns": 10**11})
    a.steps = []
    assert agent._moment(a, m) is None
    a.steps = [{"action": asking.ACTION, "questions": [WHICH | {"answer": "At 47.1 s"}]}]
    assert agent._moment(a, m) == (47_100_000_000, 47_100_000_000)


def test_what_can_be_asked_when():
    first, needed = asking.Mode.FIRST, asking.Mode.NEEDED
    own = [{"action": "statistics"}] * asking.EARLY
    look = [{"action": "trouble_codes", "given": True}] * 9
    skipped = [{"action": asking.ACTION, "skipped": True}]
    assert asking.must(first, look, ()) and not asking.must(first, own, ())
    assert asking.possible(first, look, ()) and not asking.possible(first, own, ())
    assert asking.possible(needed, own, ()) and not asking.possible(first, skipped, ())
    assert asking.mode_of({"asking": "first"}, True) == asking.mode_of({}, False) == "never"


@pytest.mark.usefixtures("entra")
class TestWithoutABrowser:
    def test_a_person_answers(self, ann, root, server):  # noqa: F811
        b, space, mid = ann
        server.says(back())
        a = until(b, mid, ask(b, mid), "asking")
        (row,) = listed(root, space, mid)
        assert row["asks"] and not row["paused"]
        bob, name = person("Bob")
        share(b, space, name)
        assert read(bob, mid, a)["steps"][-1]["questions"], "others can see what it has asked"
        answer(bob, mid, a, ["x"], 403)
        agent_runs.pick_up()
        assert read(b, mid, a)["state"] == "asking"
        server.says(FINISH, report())
        assert answer(b, mid, a, ["At 12.3 s"])["background"]
        until(b, mid, a)

    def test_nobody_answers(self, ann, server):  # noqa: F811
        b, _, mid = ann
        server.says(back())
        a = until(b, mid, ask(b, mid), "asking")
        past = utcnow() - asking.WAIT - timedelta(seconds=1)
        steps = [*a["steps"][:-1], a["steps"][-1] | {"until": past.isoformat()}]
        change(a, updated_at=past, steps=steps)
        server.says(FINISH, report())
        agent_runs.pick_up()
        now = until(b, mid, a)
        assert "Nobody has answered in time" in now["steps"][-1]["text"]
        assert now["result"]["assumed"]
