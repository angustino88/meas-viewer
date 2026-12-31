"""What makes the answers of the assistant better: the server looks at the obvious places first,
tests causes, and checks the answer, so that the AI can correct it"""

from pathlib import Path

import numpy as np
import pytest
from asammdf import MDF
from asammdf import Signal as MdfSignal
from conftest import API, upload_ready
from test_assistant import FINISH, action, ask, clean, report, run, step, url  # noqa: F401

from app.core.config import get_settings
from app.processing import said, said_time
from app.query import cause
from app.services import agent, report_check

S = 1_000_000_000
EXAMPLES = Path(__file__).parents[2] / "docs" / "example"


def times(*spans):
    return tuple(np.array(x, np.int64) * S // 10 for x in zip(*spans, strict=True)) if spans else (
        np.zeros(0, np.int64), np.zeros(0, np.int64))  # fmt: skip


# ---------------------------------------------------------------- how two things go together

EFFECT = (200, 240), (550, 590), (900, 940)  # tenths of a second


@pytest.mark.parametrize(
    ("causes", "state", "met"),
    [
        (EFFECT, "fits", 3),
        (((195, 241), (548, 600), (890, 940)), "fits", 3),
        (((202, 240), (552, 590), (902, 940)), "fits", 3),  # the bus sends it a bit later
        (((194, 234), (544, 584), (894, 934)), "fits", 3),  # each begins and ends 0.6 s before
        (((195, 202), (548, 551), (899, 905)), "starts", 3),
        (((150, 195), (500, 545), (850, 895)), "starts", 3),  # has just ended
        (((195, 241), (548, 600)), "partly", 2),
        (((195, 241),), "partly", 1),
        (((210, 240), (560, 590), (910, 940)), "no", 0),  # it follows, so it is no cause
        (((0, 1200),), "always", 3),
        ((), "no", 0),
    ],
)
def test_a_cause_is_there_when_its_effect_begins(causes, state, met):
    found = cause.test(times(*EFFECT), times(*causes), 120 * S)
    assert (found.state, found.effects, found.met) == (state, 3, met)
    assert len(found.missed) == 3 - met or state == "always"


def test_what_a_test_counts():
    found = cause.test(times(*EFFECT), times((195, 220), (545, 590), (890, 940), (1100, 1150)),
                       120 * S)  # fmt: skip
    assert found.causes == 4 and found.alone == 1 and found.begins_ns == -S // 2
    assert found.during == pytest.approx(100 / 120) and found.share == pytest.approx(170 / 1200)
    many = times(*((x, x + 5) for x in range(100, 1100, 100)))
    assert cause.test(many, times((95, 106)), 120 * S).state == "no", "1 of 10 is chance"
    # Only one of the effects is meant, and the cause was there each time.
    one = cause.test(times(*EFFECT), times((548, 590)), 120 * S, 50 * S, 60 * S)
    assert (one.state, one.effects, one.alone) == ("fits", 1, 0)
    assert cause.test(times(*EFFECT), times((1, 2)), 120 * S, 30 * S, 40 * S).state == "never"
    assert cause.test(times(), times((1, 2)), 120 * S).state == "never"


@pytest.mark.parametrize(
    ("early", "cycles", "order"),
    [(5, (0, 0), "before"), (0, (0, 0), "together"), (-2, (0, 0), "after"),
     (5, (8, 0), "together"), (-2, (0, 5), "together")],
)  # fmt: skip
def test_which_of_both_was_first(early, cycles, order):
    """`early` and `cycles` in tenths of a second"""
    causes = times(*((a - early, b) for a, b in EFFECT))
    found = cause.test(times(*EFFECT), causes, 120 * S, cycles=tuple(x * S // 10 for x in cycles))
    assert (found.state, found.order) == ("fits", order)


def test_an_effect_from_the_beginning():
    """Nobody has seen which of them began first."""
    both = cause.test(times((0, 300)), times((0, 300)), 120 * S)
    assert both.state == "fits" and both.begins_ns is None
    assert cause.test(times((0, 300)), times((0, 20)), 120 * S).state == "no"


# ---------------------------------------------------------------- what a text says


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("At 60 s, the camera fails.", 60, 60),
        ("At 66.5 s the speed falls. Why?", 66.5, 66.5),
        ("From 70 to 80 s, no lanes", 70, 80),
        ("Between 50 s and 54 s", 50, 54),
        ("Warum fällt der Druck bei 66,5 s?", 66.5, 66.5),
        ("Von 70 bis 80 Sekunden", 70, 80),
        ("在60秒时，ACC为什么关闭？", 60, 60),
        ("It is late by 3 s, at 20 s", 20, 20),
        ("Why does it fail for 3 s?", None, None),
        ("It ends 2 s later", None, None),
        ("Is it more than 3 s?", None, None),
        ("Is S3 5 sometimes?", None, None),
        ("At 500 s", None, None),  # the recording is shorter
        ("Why is the engine lamp on?", None, None),
    ],
)
def test_the_time_of_a_question(text, start, end):
    found = said_time.moment(text, 120 * S)
    assert found == (None if start is None else (start * S, end * S))


RESULTS = (
    "S3 WheelSpeedFL [km/h]: min 29.6872 at 65.012 s, max 52 at 66.31 s\n1. 60.02 s to 66 s",
    "S4 AEB_Status: Fault 61.3% of the time; torque -33.21 Nm, 12,500 samples of 0x501",
)


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ("It falls to 29.7 km/h at 65.0 s", []),
        ("Es fällt auf 29,69 km/h", []),
        ("It lasts 5.98 s", []),  # the difference of two times
        ("It lasts 5980 ms", []),
        ("Fault for 61% of the time, with 33.2 Nm", []),
        ("In 12500 samples of 0x501", []),
        ("3 times, on 2 wheels", []),  # these count something
        ("It falls to 47.3 km/h at 65.0 s", ["47.3 km/h"]),
        ("At 71.25 s, and again at 71.25 s", ["71.25 s"]),
        ("AEB_Status is Fault, as aeb_status says", []),
        ("ESP_Status is Fault", ["ESP_Status"]),
    ],
)
def test_numbers_and_names_that_nobody_has_measured(text, missing):
    assert said.unknown_names(text, RESULTS) + said.unknown_numbers(text, RESULTS) == missing


def draft(*kinds):
    return {"result": {"n": len(kinds)}, "found": [
        {"kind": k, "text": k, "word": k if k == "nowhere" else ""} for k in kinds]}  # fmt: skip


def test_when_another_try_is_worth_it():
    assert not report_check.again([draft()], 2)
    assert report_check.again([draft("not_tested")], 2)
    assert not report_check.again([draft("not_tested")], 0)
    # The recording may not have what a test needs, so this is said only once.
    assert not report_check.again([draft("not_tested", "nowhere"), draft("not_tested")], 2)
    assert report_check.again([draft("no_cause", "nowhere"), draft("no_cause")], 2)
    assert not report_check.again([draft("nowhere"), draft("nowhere")], 2), "it is not better"
    assert not report_check.again([draft("no_cause", "nowhere"), draft("no_cause")], 1)
    assert not report_check.again([draft("later", "nowhere"), draft("later")], 2)
    assert report_check.needs_steps(draft("later")["found"])
    # The best one counts, not the last one.
    found = report_check.best([draft("nowhere", "place"), draft("no_cause"), draft("no_proof")])
    assert found == {"n": 2, "unproved": ["nowhere"]}


# ---------------------------------------------------------------- the assistant


def drive(path):
    """A pump fails three times, and 0.3 s later the pressure is too low. That is what a lamp says.
    A door is open once, by chance at the same time. The lamp is also on at the beginning."""
    t = np.arange(0, 120, 0.01)

    def during(*spans):
        found = np.zeros(len(t), "uint8")
        for a, b in spans:
            found[(t >= a) & (t < b)] = 1
        return found

    def states(name, values, *texts):
        rows = {k: v for n, x in enumerate(texts) for k, v in ((f"val_{n}", n), (f"text_{n}", x))}
        return MdfSignal(values, t, name=name, conversion=rows | {"default": b"?"})

    pump = during((20, 24), (55, 59), (90, 94))
    low = during((20.3, 24.3), (55.3, 59.3), (90.3, 94.3))
    mdf = MDF(version="4.10")
    mdf.append(
        [
            states("Pump_State", pump, b"On", b"Failed"),
            states("Oil_Lamp", low | during((0, 3)), b"Off", b"On"),
            states("Door_State", during((54, 60)), b"Closed", b"Open"),
            MdfSignal(np.where(low, 0.8, 4.0), t, name="Oil_Pressure", unit="bar"),
        ],
        acq_name="Engine",
    )  # fmt: skip
    mdf.save(path, overwrite=True)
    return path


LAMP = [{"signal": "Oil_Lamp", "operator": "=", "value": "On"}]
TEST = {"conditions": LAMP, "start_s": 10, "end_s": 119}


@pytest.fixture
def oil(client, tmp_path):
    mid = upload_ready(client, drive(tmp_path / "oil.mf4"))["id"]
    yield mid
    client.delete(f"{API}/measurements/{mid}")


@pytest.fixture
def better(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_first_look", True)
    monkeypatch.setattr(get_settings(), "ai_corrections", 2)


def because(title, *evidence, test="", why="It is there each time.", likelihood="high"):
    return report(
        summary="The lamp is on because of it.",
        causes=[{"title": title, "likelihood": likelihood, "why": why,
                 "evidence": list(evidence), "test": test}],
    )  # fmt: skip


def told(endpoint, n=-1):
    return "\n".join(x["content"] for x in endpoint.asked[n]["messages"])


def test_causes_are_tested(client, oil, endpoint):
    endpoint.says(
        action("find_signals", text="pump door lamp"),
        action("test_cause", text="Pump_State == 1", **TEST),
        action("test_cause", text="Door_State == 1", **TEST),
        action("test_cause", text="Pump_State == 1", conditions=LAMP),
        action("test_cause", text="Oil_Lamp == 1", conditions=LAMP),
        action("test_cause", conditions=LAMP),
        action("test_cause", text="Pump_State == 1", conditions=[{**LAMP[0], "value": "7"}]),
        FINISH,
        because("The pump", "E2", test="E2"),
    )
    a = run(client, oil, ask(client, oil))
    _, pump, door, broad, itself, nothing, never = a["steps"]
    assert pump["title"] == "Test a cause"
    assert pump["detail"] == "Pump_State == 1 as the cause of Oil_Lamp = On; 10 s to 119 s"
    x = pump["cause"]
    assert (x["state"], x["met"], x["effects"], x["alone"]) == ("fits", 3, 3, 0)
    assert x["begins_ns"] == -300_000_000 and "It begins 0.3 s before the effect" in pump["text"]
    assert "another effect of the same cause" in pump["text"] and len(pump["signals"]) == 2
    assert x["order"] == "before" and "This is clearly before, as a cause does." in pump["text"]
    assert door["cause"]["state"] == "partly" and "There at 1 of 3 effects" in door["text"]
    assert [round(y["start_ns"] / S, 1) for y in door["ranges"]] == [20.3, 90.3]
    assert broad["cause"]["state"] == "partly" and "Effects without it: 0 s to 3 s" in broad["text"]
    assert "the same signals" in itself["text"] and itself["cause"] is None
    assert "needs a formula" in nothing["text"] and never["cause"]["state"] == "never"
    (cause_,) = a["result"]["causes"]
    assert (cause_["test"], cause_["tested"], cause_["likelihood"]) == ("E2", "fits", "high")
    assert a["result"]["unproved"] == []


@pytest.mark.parametrize(
    ("test", "likelihood"), [("E2", "low"), ("E3", "medium"), ("E4", "medium"), ("", "high")]
)
def test_a_cause_that_does_not_fit_is_not_likely(client, oil, endpoint, test, likelihood):
    endpoint.says(
        action("find_signals", text="lamp pump door"),
        action("test_cause", text="Door_State == 1", conditions=LAMP, start_s=80),
        action("test_cause", text="Pump_State == 1", conditions=LAMP),
        action("test_cause", text="Door_State == 1", **TEST),
        FINISH,
        because("The door", "E1", test=test),
    )
    (x,) = run(client, oil, ask(client, oil))["result"]["causes"]
    assert x["likelihood"] == likelihood and x["evidence"] == ["E1", *filter(None, [test])]


def test_a_skill_that_begins_with_what_the_server_has_done(client, blf, endpoint, better):
    """Such a step is there already, but this does not mean that the AI knows nothing else to do."""
    mid, question = blf["id"], "Why are messages missing?"
    bus, codes = action("bus_findings"), action("trouble_codes")
    endpoint.says(bus, codes, action("find_signals", text="brake"), FINISH, report(causes=[]))
    steps = run(client, mid, ask(client, mid, question=question))["steps"]
    assert [x["action"] for x in steps if x.get("given")] == ["trouble_codes", "bus_findings"]
    assert ["done this before" in x["text"] for x in steps[2:]] == [True, True, False]
    # But not again and again
    endpoint.says(bus, bus, bus, report(causes=[]))
    steps = run(client, mid, ask(client, mid, question=question))["steps"]
    assert len(steps) == 5 and all("done this before" in x["text"] for x in steps[2:])


def test_the_server_looks_first(client, oil, endpoint, better, monkeypatch):
    monkeypatch.setattr(agent, "MOST_STEPS", 1)
    endpoint.says(action("find_signals", text="pump"), report(causes=[]))
    a = run(client, oil, ask(client, oil, question="At 55.3 s, the oil lamp comes on. Why?"))
    looked, found = a["steps"]
    assert looked["given"] and looked["title"] == "What changed" and not found["given"]
    assert "Pump_State" in looked["text"] and "54.8 s to 56.3 s" in looked["detail"]
    assert a["most_steps"] == 2 and len(endpoint.asked) == 2, "it costs no step and no request"
    assert "E1: what_changed" in told(endpoint, 0) and "S3 Oil_Pressure" in told(endpoint, 0)

    # The conversation has it already.
    endpoint.says(action("find_signals", text="door"), report(causes=[]))
    more = run(client, oil, ask(client, oil, question="And at 90.3 s?", after=a["id"]))
    assert [x["title"] for x in more["steps"]] == ["Find signals"]


def test_there_is_not_always_something_to_look_at(client, oil, endpoint, better, monkeypatch):
    def titles(**more):
        endpoint.says(FINISH, report(causes=[]))
        return [x["title"] for x in run(client, oil, ask(client, oil, **more))["steps"]]

    assert titles(question="Why is the lamp on?") == []
    # What a person looks at, if it is short enough to be a moment
    assert titles(question="Why?", start_ns=54 * S, end_ns=57 * S) == ["What changed"]
    assert titles(question="Why?", start_ns=10 * S, end_ns=110 * S) == []
    assert titles(question="Why is it on at 0.4 s?") == []
    # Without a result, it is no step, and the AI can still do it.
    monkeypatch.setattr("app.services.agent_tools.MOST_COMPARED", 2)
    assert titles(question="Why is it on at 55.3 s?") == []


def test_the_bus_is_looked_at_first(client, endpoint, better):
    mid = upload_ready(client, EXAMPLES / "diagnostics.blf")["id"]
    endpoint.says(FINISH, report(causes=[]))
    a = run(client, mid, ask(client, mid, question="Why is it so?"))
    assert [x["title"] for x in a["steps"]] == ["Trouble codes", "Bus health"]
    client.delete(f"{API}/measurements/{mid}")


def test_a_wrong_cause_is_corrected(client, oil, endpoint, better):
    endpoint.says(
        action("find_signals", text="lamp pump door"),
        FINISH,
        because("The door is open", "E1"),
        action("test_cause", text="Door_State == 1", **TEST),
        action("test_cause", text="Pump_State == 1", **TEST),
        FINISH,
        because("The pump fails", "E3", test="E3"),
    )
    a = ask(client, oil)
    for _ in range(4):  # the first two are for the check of the sensors, which finds nothing
        a = step(client, oil, a)
    assert a["state"] == "running" and a["corrects"] and a["result"] is None
    a = run(client, oil, a)
    assert [x["title"] for x in a["result"]["causes"]] == ["The pump fails"]
    assert not a["corrects"] and len(a["steps"]) == 3
    again = told(endpoint, 3)
    assert "Cause 1, high: The door is open. It is there each time. (E1)" in again
    assert "was not tested with test_cause" in again and "use finish at once" in again
    assert "Write the whole report again" in told(endpoint)
    assert client.get(url(oil, a["id"])).json()["most_steps"] == 4


@pytest.mark.parametrize("tested", [True, False])
def test_another_effect_is_not_the_cause(client, oil, endpoint, better, tested):
    """The pressure and the lamp begin together. The pump fails before both."""
    alone = [{"signal": "Oil_Lamp", "operator": "=", "value": "On"},
             {"signal": "Oil_Pressure", "operator": "<", "value": "3"}]  # fmt: skip
    test = {"conditions": alone, "start_s": 10, "end_s": 119}
    pressure = action("test_cause", text="Oil_Pressure < 2", **test)
    # Known from an own test, or from what goes with the effect
    known = [action("test_cause", text="Pump_State == 1", **test) if tested else
             action("what_goes_with", conditions=alone)]  # fmt: skip
    endpoint.says(
        action("find_signals", text="lamp pump pressure"), pressure, *known, FINISH,
        because("The pressure is low", "E2", test="E2"),
        FINISH,
        because("The pump fails", "E3", test="E3" if tested else ""),
    )  # fmt: skip
    a = run(client, oil, ask(client, oil))
    assert a["steps"][1]["cause"]["order"] == "together"
    assert "nobody can tell which was first" in a["steps"][1]["text"]
    again = told(endpoint, -2)
    assert "begins at the same time as its effect, as E2 shows" in again
    assert "clearly before the effect each time: Pump_State" in again and "(E3)" in again
    assert a["result"]["causes"][0]["title"] == "The pump fails"
    assert a["result"]["causes"][0]["order"] == ("before" if tested else "")


def test_numbers_are_corrected_without_more_steps(client, oil, endpoint, better):
    tested = [
        action("find_signals", text="lamp pump pressure"),
        action("test_cause", text="Pump_State == 1", **TEST),
        action("statistics", signals=["Oil_Pressure"]),
        FINISH,
    ]
    wrong = because("The pump", "E2", test="E2", why="It is 1.7 bar, as Oil_Temp says.")
    still = because("The pump", "E2", test="E2", why="It is 1.7 bar.")
    right = because("The pump", "E2", "E3", test="E2", why="It is only 0.8 bar.")
    endpoint.says(*tested, wrong, still, right)
    a = run(client, oil, ask(client, oil))
    assert a["result"]["causes"][0]["why"] == "It is only 0.8 bar." and not a["result"]["unproved"]
    assert "Cause 1 has “1.7 bar”, which is in no step." in told(endpoint)
    assert "“Oil_Temp”" in told(endpoint, -2) and "“Oil_Temp”" not in told(endpoint)

    # People see what the AI could not correct, and it is not asked for ever.
    before = len(endpoint.asked)
    endpoint.says(*tested, still, still)
    a = run(client, oil, ask(client, oil))
    assert a["result"]["unproved"] == ["1.7 bar"] and len(endpoint.asked) == before + 6


def test_an_answer_is_not_lost_when_the_ai_fails(client, oil, endpoint, better):
    endpoint.says(
        action("find_signals", text="lamp pump door"), FINISH, because("The pump", "E1"), 500, 500
    )
    a = run(client, oil, ask(client, oil))
    assert a["state"] == "done" and a["result"]["causes"][0]["title"] == "The pump"


def test_a_stopped_correction_goes_on(client, oil, endpoint, better):
    endpoint.says(action("find_signals", text="lamp pump door"), FINISH, because("The door", "E1"))
    a = ask(client, oil)
    for _ in range(2):
        a = step(client, oil, a)
    assert client.post(url(oil, a["id"], "stop")).json()["state"] == "stopped"
    endpoint.says(
        action("test_cause", text="Pump_State == 1", **TEST), FINISH,
        because("The pump", "E2", test="E2"),
    )  # fmt: skip
    a = client.post(url(oil, a["id"], "continue")).json()
    assert run(client, oil, a)["result"]["causes"][0]["title"] == "The pump"
