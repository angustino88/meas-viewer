"""Before the report, the assistant tries to prove its own answer wrong."""

import re
import threading

from sqlalchemy import select
from test_assistant import API, FINISH, QUESTION, action, ask, report, run

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Analysis, utcnow
from app.services import agent

DONE = action("finish")  # without "facts", so the question asks for a reason
AGAINST = "The pedal is not pressed at this time."
BRAKES = {"title": "The driver presses the pedal", "likelihood": "high", "evidence": ["E1", "E2"]}


def doubt(*words, answer="The driver presses the pedal"):
    searches = [{"text": x, "why": f"Is there {x}?"} for x in words]
    return {"answer": answer, "against": AGAINST, "searches": searches}


def asked(endpoint, seen):
    return [[x["content"] for x in y["messages"][:2]] for y in endpoint.asked[seen:]]


def test_it_checks_its_answer(client, blf, endpoint):
    seen = len(endpoint.asked)
    endpoint.says(
        action("find_signals", text="brake", notes="It is the pedal."),
        DONE,
        doubt("gear", "Brake", "sunroof heating", " "),
        action("find_signals", text="speed"),
        DONE,
        report(causes=[BRAKES]),
    )
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done", a["error"]
    first, check, more_of_it = a["steps"]
    assert (check["id"], check["title"], check["check"]) == ("E2", "Check the answer", True)
    assert check["detail"] == "“The driver presses the pedal”" and AGAINST in check["why"]
    assert not first["check"] and not more_of_it["check"]

    # It has said that something is missing, so this is searched for. What it knows is not.
    gear, roof = check["text"].split("\n\n")
    assert gear.startswith("Search for “gear”. Is there gear?") and "Gear" in gear.split("\n")[2]
    assert "Search for “sunroof heating”" in roof and "None of the" in roof
    assert check["signals"]

    rules = [x[0] for x in asked(endpoint, seen)]
    checking = ["Do not defend the answer" in x for x in rules]
    assert checking == [False, False, False, True, True, False]
    assert "try to prove your own answer wrong" in rules[2] and "Now write the report" in rules[5]
    told = asked(endpoint, seen)[3][1]
    assert "E2: check_answer (“The driver presses the pedal”)" in told and AGAINST in told
    assert re.search(r"Signals so far: .*Gear", told) and "It is the pedal." in told

    # What it has thought is no evidence.
    assert a["result"]["causes"][0]["evidence"] == ["E1"]
    steps = client.get(f"{API}/knowledge/answers/{a['id']}/steps").json()["steps"]
    assert [x["id"] for x in steps] == ["E1", "E3"]


def test_people_read_the_names_of_the_signals(client, blf, endpoint):
    of_s1 = doubt(answer="S1 is true, and S99 too") | {"against": "S1\nis wrong"}
    endpoint.says(action("find_signals", text="brake"), DONE, of_s1, DONE, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    name = a["steps"][0]["text"].splitlines()[1].split("|")[1]
    assert a["steps"][1]["detail"] == f"“{name} is true, and S99 too”"
    assert a["steps"][1]["why"] == f"What would show that it is wrong: {name} is wrong"


def test_only_when_there_is_something_to_check(client, blf, endpoint):
    look = action("find_signals", text="brake")
    for given, count in (
        ((look, FINISH, report()), 3),  # it asks only for facts
        ((look, DONE, {"answer": " "}, report()), 4),
        ((look, DONE, "Hm", "I do not know", report()), 5),  # a small model
        ((DONE, report()), 2),  # it has looked at nothing
    ):
        seen = len(endpoint.asked)
        endpoint.says(*given)
        a = run(client, blf["id"], ask(client, blf["id"]))
        assert a["state"] == "done" and not any(x["check"] for x in a["steps"]), a["error"]
        assert len(endpoint.asked) - seen == count and not endpoint.answers


def test_some_steps_are_kept_for_the_check(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(agent, "MOST_STEPS", 2 + agent.FOR_THE_CHECK)
    look = [action("find_signals", text=x) for x in ("brake", "gear", "speed", "door", "lamp")]
    endpoint.says(*look[:2], doubt(), *look[2:], report(causes=[BRAKES]))
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and not endpoint.answers, a["error"]
    assert len(a["steps"]) == a["most_steps"] == 5 + 1, "the check does not cost one"
    assert a["steps"][2]["text"] == "No other signals are needed for the check."


def test_a_question_for_facts_goes_on_after_nine_steps(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(agent, "MOST_STEPS", 1 + agent.FOR_THE_CHECK)
    look = [action("find_signals", text=x) for x in ("brake", "gear", "speed")]
    endpoint.says(look[0], {"answer": ""}, *look[1:], DONE, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and not endpoint.answers, a["error"]
    assert len(a["steps"]) == 3 and a["most_steps"] == 4, "it is asked only once"


def test_repeated_steps_before_it_do_not_end_the_check(client, blf, endpoint):
    same, other = action("find_signals", text="brake"), action("find_signals", text="gear")
    endpoint.says(same, same, same, doubt(), other, DONE, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and not endpoint.answers, a["error"]
    assert [x["check"] for x in a["steps"]] == [False] * 3 + [True, False]


def test_an_answer_from_what_is_known_is_not_checked_again(client, blf, endpoint):
    endpoint.says(action("find_signals", text="brake"), DONE, doubt("gear"), DONE, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    seen = len(endpoint.asked)
    endpoint.says(DONE, report())
    b = run(client, blf["id"], ask(client, blf["id"], question="And when?", after=a["id"]))
    assert b["state"] == "done" and not b["steps"] and not endpoint.answers
    assert "Check the answer" in asked(endpoint, seen)[0][1]


def test_without_the_check(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(agent, "CHECKS", False)
    endpoint.says(action("find_signals", text="brake"), DONE, report())
    a = run(client, blf["id"], ask(client, blf["id"], question=QUESTION))
    assert a["state"] == "done" and len(a["steps"]) == 1 and not endpoint.answers


def test_it_compares_the_two_most_likely_causes(client, blf, endpoint):
    seen = len(endpoint.asked)
    two = doubt("gear") | {"other": "The AEB\nbrakes, see S1"}
    endpoint.says(action("find_signals", text="brake"), DONE, two, DONE, report(causes=[BRAKES]))
    a = run(client, blf["id"], ask(client, blf["id"]))
    name = a["steps"][0]["text"].splitlines()[1].split("|")[1]
    detail = f"“The driver presses the pedal” or “The AEB brakes, see {name}”"
    assert a["steps"][1]["detail"] == detail
    choose, report_of = asked(endpoint, seen)[-2:]
    assert detail in choose[1] and "decide between these two" in choose[0]
    assert detail in report_of[1] and "Compare both with all results" in report_of[0]


def test_a_slow_answer_does_not_end_it(client, blf, endpoint, monkeypatch):
    """One answer of many was too late, and all the steps before it were lost."""
    monkeypatch.setattr(get_settings(), "ai_timeout", 0.5)
    late = threading.Event()
    slow = lambda: late.wait(3) and DONE  # noqa: E731
    look = action("find_signals", text="brake")
    endpoint.says(look, slow, DONE, slow, slow, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(a["steps"]) == 1, "it goes on without the check"
    endpoint.says(look, slow, slow)
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "failed" and "too long to answer" in a["error"]
    late.set()


def test_the_report_has_more_time(client, blf, endpoint, monkeypatch):
    """It is much longer than the other answers, and a second try takes as long as the first."""
    monkeypatch.setattr(get_settings(), "ai_timeout", 0.5)
    wait = threading.Event()
    seen, busy = len(endpoint.asked), []

    def long():
        with session_scope() as s:
            busy.append(s.scalar(select(Analysis.busy_until).where(Analysis.busy_until > utcnow())))
        wait.wait(1)
        return report()

    endpoint.says(action("find_signals", text="brake"), action("finish", text="facts"), long)
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(endpoint.asked) == seen + 3
    left = (busy[0] - utcnow()).total_seconds()
    assert left > 2 * agent.FOR_THE_REPORT, "nobody else may begin the same step meanwhile"
