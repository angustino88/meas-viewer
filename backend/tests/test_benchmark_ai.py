"""The benchmark, with an AI that knows which steps to take. It takes its answers from the results
of the steps, so this also shows that the wanted answers are what is in the recordings."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app import benchmark_ai
from app.benchmark_ai import QUESTIONS, is_right

BACKEND = Path(__file__).parents[1]


def action(name, **fields):
    return {"why": "", "action": name, **fields}


def while_(signal, operator, value):
    return {"signal": signal, "operator": operator, "value": str(value)}


def events(words, *conditions, kind="find_events", **more):
    return [action("find_signals", text=words), action(kind, conditions=conditions, **more)]


def extremes(signal):
    return [action("find_signals", text=signal), action("statistics", signals=[signal])]


def which(at):
    """The steps to tell which of the three scenarios has set the state of the FCW"""
    of = {"text": "Fcw_State_en", "value": "ASSIST_ACTIVE"}
    turns = "TurnSignal != 0 and abs(SteeringWheelAngle) > 90"
    return [
        action("find_signals", text="AEB_TTC TurnSignal SteeringWheelAngle VehicleSpeed"),
        action("where_set", **of),
        action("who_set", **of, start_s=at, checks=[
            {"place": "P1", "formula": "AEB_TTC < 3"},
            {"place": "P2", "formula": turns},
            {"place": "P2", "formula": "AEB_TTC < 4"},
            {"place": "P3", "formula": f"not ({turns})"},
            {"place": "P3", "formula": "VehicleSpeed < 75"},
            {"place": "P3", "missing": "PathIsCrossed"},
        ]),
    ]  # fmt: skip


STEPS = {
    "acc-active": events("ACC status", while_("ACC_Status", "=", "Active")),
    "wheel-locks": events(
        "wheel speed", while_("WheelSpeedFL", "<", 10), while_("WheelSpeedFR", ">", 12)
    ),
    "coolant": extremes("CoolantTemp"),
    "other-recording": events(
        "AEB status", while_("AEB_Status", "=", "Active"), kind="other_recordings"
    ),
    "aeb": events("AEB status", while_("AEB_Status", "=", "Active")),
    "top-speed": extremes("VehicleSpeed"),
    "tyre-lamp": events("tyre pressure", while_("TyrePressureWarning", "=", "Low")),
    "acc-fault": events("ACC status", while_("ACC_Status", "=", "Fault")),
    "hardest-braking": extremes("LongAccel"),
    "hood": events("hood", while_("HoodOpen", "=", "Open")),
    "german": events("AEB status", while_("RearAEB_Status", "=", "Active")),
    "fault-returns": [action("trouble_codes")],
    "why-front-fault": events("radar fail", while_("Radar_Fail", "=", 1)),
    "why-acc-off": events("radar out of spec", while_("Radar_AziOutOfSpec", "=", 1)),
    "why-no-lanes": events("camera fail", while_("Cam_Fail", "=", 1)),
    "why-brakes": events(
        "AEB_Status BrakePressed", while_("AEB_Status", "=", "Active"), signals=["BrakePressed"]
    ),
    "why-pressure": events("EBA status", while_("EBA_Status", "=", "Active")),
    "why-wheel": events(
        "WheelSpeed BrakePressed", while_("WheelSpeedFL", "<", 10), while_("WheelSpeedFR", ">", 12),
        signals=["BrakePressed"],
    ),
    "why-wheel-stops": events(
        "WheelSpeedRR BrakePressed", while_("WheelSpeedRR", "<", 5), signals=["BrakePressed"]
    ),
    "why-no-aeb": events(
        "AEB_Status AES_Status", while_("AEB_Status", "=", "Driver override"),
        signals=["AES_Status"],
    ),
    "why-power": extremes("BatteryTemp"),
    "why-weak-brakes": events(
        "MotorPower BrakePressed BrakePressure", while_("BrakePressed", "=", "Pressed"),
        while_("MotorPower", "<", -20), while_("BrakePressure", "<", 1),
    ),
    "why-standby": events("brake pressed", while_("BrakePressed", "=", "Pressed")),
    "why-camera": events("camera temperature", while_("Cam_HighTemperature", "=", 1)),
    "why-engine-lamp": events(
        "EngineWarningLamp CoolantTemp", while_("EngineWarningLamp", "=", "On"),
        signals=["CoolantTemp"],
    ),
    "code-no-aeb": [
        action("find_signals", text="AES_Status"),
        action("read_code", text="Aeb_IsAllowed"),
        action("check_logic", start_s=58.2,
               checks=[{"place": "Aeb/Aeb.c:14", "formula": "AES_Status != 2"}]),
    ],
    "code-fcw-fault": [
        action("find_signals", text="Radar_Fail Cam_Fail"),
        action("read_code", text="Fcw_HasFault"),
        action("check_logic", start_s=61,
               checks=[{"place": "Fcw/Fcw.c:10", "formula": "Radar_Fail == 1"},
                       {"place": "Fcw/Fcw.c:10", "formula": "Cam_Fail == 1"}]),
    ],
    "code-fcw-rule": [
        action("find_signals", text="Radar_Fail Cam_Fail FCW_Status"),
        action("read_code", text="Fcw_HasFault"),
        action("check_rule", text="FCW_Status == 5",
               checks=[{"place": "Fcw/Fcw.c:10", "formula": "Radar_Fail == 1"},
                       {"place": "Fcw/Fcw.c:10", "formula": "Cam_Fail == 1"}]),
    ],
    "code-versions": [
        action("find_signals", text="Radar_Fail Cam_Fail FCW_Status"),
        action("compare_code", value="2.3"),
        action("check_rule", text="FCW_Status == 5", value="before",
               checks=[{"place": "Fcw/Fcw.c:10", "formula": "Radar_Fail == 1"},
                       {"place": "Fcw/Fcw.c:10", "formula": "Cam_Fail == 1"}]),
    ],
    "code-which-turn": which(65.1),
    "code-which-ahead": which(92.6),
}  # fmt: skip

# What the last result has to say, so that the cause is proven, and how an AI could call it
PROOF = {
    "why-front-fault": (r"60\.0\d* s to 66\.0", "Failure of the front radar"),
    "why-acc-off": (r"47\.0\d* s to 53\.0", "Front radar is misaligned"),
    "why-no-lanes": (r"70\.0\d* s to 80\.0", "Ausfall der Frontkamera"),
    "why-brakes": (r"59\.9.*Released", "Automatic emergency braking"),
    "why-pressure": (r"54\.3\d* s to 56\.5", "The brake assist (EBA) adds pressure"),
    "why-wheel": (r"66\.4.*Pressed\)\n.*67\.0.*Pressed", "Wheel locks, not a sensor fault"),
    "why-wheel-stops": (
        r"41\.\d* s to 41\.2.*Released.*\n(.*\n)*.*98\.4.*Released",
        "Loose contact of the sensor",
    ),
    "why-no-aeb": (r"58\.1.*Active", "The driver steers around it, helped by the AES"),
    "why-power": (r"-1\.5", "Cold battery"),
    "why-weak-brakes": (r"103\.|102\.[789].* to 104", "Recuperation of the electric motor"),
    "why-standby": (r"24\.3", "The driver brakes"),
    "code-no-aeb": (r"Aeb\.c:14 `return .*AesState != ASSIST_ACTIVE.*: false", "The AES is active"),
    "code-fcw-fault": (r"Fcw\.c:10 .*: true.*\n.*: false", "Wrong operator"),
    "code-fcw-rule": (
        r"60\.0\d* s to 66\.0\d* s: it was recorded, but the rule says no",
        "Wrong operator",
    ),
    "code-versions": (
        r"as it was in the version before(.*\n)*.*60\.0\d* s to 66\.0\d* s: it was recorded, but",
        "Fcw_HasFault has another operator",
    ),
    "code-which-turn": (
        r"P2 Fcw/Fcw\.c:43 .*: can have set it[^P]*\n(.*\n)*Only P2 is left",
        "Scenario 2: the car turns",
    ),
    "code-which-ahead": (
        r"P1 Fcw/Fcw\.c:30 .*: can have set it[^P]*\n(.*\n)*Only P1 is left",
        "Something ahead in the own lane",
    ),
    "why-camera": (r"50\.1\d* s to 54\.0", "Camera is too hot"),
}


def run(endpoint, *given, **settings):
    """What it prints. It leaves no files, and nothing goes wrong behind it."""
    place = Path(tempfile.mkdtemp())
    here = {**os.environ, "AI_BASE_URL": "", "AI_MODEL": "", "TMPDIR": str(place), **settings}
    if endpoint:
        from app.core.config import get_settings

        here |= {"AI_BASE_URL": get_settings().ai_base_url, "AI_MODEL": "own-model"}
    r = subprocess.run(
        [sys.executable, "-m", "app.benchmark_ai", *given],
        cwd=BACKEND, env=here, capture_output=True, text=True, timeout=240,
    )  # fmt: skip
    said = r.stdout + r.stderr
    assert not list(place.iterdir()) and "Traceback" not in said, said
    place.rmdir()
    return r.returncode, said


def knows(endpoint, *given):
    """An AI that takes the right steps, checks its answer, and answers with the last result"""

    def answer():
        rules, told = (x["content"] for x in endpoint.now.body["messages"])
        text = told.split("Question of the user:\n")[1].split("\n")[0]
        name = next(q.name for q in QUESTIONS if q.text == text)
        steps = STEPS[name]
        done = len(re.findall(r"^E\d+: ", told, re.MULTILINE))
        if "prove your own answer wrong" in rules:
            return {"answer": PROOF[name][1], "against": "Another cause", "searches": []}
        if "Now write the report" not in rules:
            finish = action("finish", text="" if name in PROOF else "facts")
            return steps[done] if done < len(steps) else finish
        told, checked, _ = told.partition(": check_answer (")
        assert bool(checked) == (name in PROOF and "--without-check" not in given)
        lines = told.split("Result:\n")[-1].splitlines()
        if name in PROOF:
            shown, title = PROOF[name]
            assert re.search(shown, "\n".join(lines)), (name, lines)
            cause = {"title": title, "likelihood": "high", "why": "E2 shows it", "evidence": ["E2"]}
            if place := next((q.file for q in QUESTIONS if q.name == name and q.file), ""):
                line = {"code-which-turn": "Fcw/Fcw.c:43", "code-which-ahead": "Fcw/Fcw.c:30"}
                here = line.get(name) or steps[-1]["checks"][0]["place"]
                cause |= {"area": "software", "places": [here]}
                assert place in cause["places"][0]
            return {"summary": "\n".join(lines), "causes": [cause]}
        found = [x for x in lines if "never true" not in x and "first read" not in x]
        return {"summary": "\n".join(found + [x for x in lines if "there again" in x])}

    endpoint.says(*[answer] * 17 * len(QUESTIONS))


def test_all_answers_are_in_the_recordings(endpoint):
    knows(endpoint)
    code, said = run(endpoint)
    assert code == 0 and f"Right: {len(QUESTIONS)} of {len(QUESTIONS)} (100%)" in said, said
    assert re.search(r"^acc-active +RIGHT +\d+ s, 2 steps, 4,936 \+ 224 tokens$", said, re.M), said
    assert "Finding: 12 of 12" in said and "Finding the cause: 13 of 13" in said, said
    assert "Finding it in the code: 6 of 6" in said, said
    assert STEPS.keys() == {q.name for q in QUESTIONS}
    assert PROOF.keys() == {q.name for q in QUESTIONS if q.cause}


def test_wrong_answers_and_no_answers(endpoint, tmp_path):
    data = tmp_path / "of the server"
    data.mkdir()
    nothing = [action("finish"), {"summary": "It changes at 14 s.", "causes": []}]
    endpoint.says(*nothing, 401, *nothing, 401)
    server = {"DATA_DIR": str(data), "DATABASE_URL": f"sqlite:///{data}/server.db"}
    given = ("--only", "acc-active", "hood", "--repeat", "2", "--model", "other", "--at-once", "1")
    code, said = run(endpoint, *given, **server)
    assert code == 0 and "Right: 0 of 4 (0%), without an answer: 2" in said, said
    assert "Wanted:   14, 43" in said and "Answer:   It changes at 14 s." in said
    assert "refused the key" in said and re.search(r"^acc-active +0 of 2$", said, re.M)
    assert {x["model"] for x in endpoint.asked} == {"other"}
    assert not list(data.iterdir()), "nothing of the server is touched"
    endpoint.says(401, 401, 401)
    code, said = run(endpoint)
    assert code == 1 and "3 questions in a row had no answer" in said


def test_an_ai_that_repeats_a_step(endpoint):
    """It is not done again. This had stopped the whole run, and all answers before it were lost."""
    same = action("find_signals", text="ACC")
    facts = action("finish", text="facts")
    endpoint.says(same, same, facts, {"summary": "It changes at 14 s.", "causes": []})
    code, said = run(endpoint, "--only", "acc-active")
    assert code == 0 and "Right: 0 of 1 (0%)" in said, said
    assert re.search(r"^ +E1 Find signals: ACC\n +E2 Find signals$", said, re.M), said


def test_with_and_without_the_check(endpoint):
    for given, steps in (((), 3), (("--without-check",), 2)):
        endpoint.answers.clear()
        knows(endpoint, *given)
        code, said = run(endpoint, "--only", "why-camera", *given)
        assert code == 0 and re.search(rf"^why-camera +RIGHT .* {steps} steps", said, re.M), said


def test_with_and_without_skills(endpoint):
    for given, there in (((), True), (("--without-skills",), False)):
        endpoint.asked.clear()
        endpoint.says(action("finish"), {"summary": "From 107 s to 117.5 s", "causes": []})
        code, said = run(endpoint, "--only", "hood", *given)
        assert code == 0 and "Right: 1 of 1" in said, said
        asked = str(endpoint.asked[0])
        assert ("From a trouble code to its cause" in asked) == ("use_skill" in asked) == there


@pytest.mark.parametrize(("answer", "right"), [
    ("Active from 14.004 s and from 43.004 s.", True),
    ("Ab 14,0 s und 43 s", True),
    ("(14s, 43s)", True),
    ("Only at 14.0 s", False),
    ("Signals S14 and S43", False),
    ("At 114 s and 43.5 s", False),
    ("", False),
])  # fmt: skip
def test_what_is_a_right_answer(answer, right):
    assert is_right(QUESTIONS[0], answer) == right


def test_names_count_too():
    q = next(q for q in QUESTIONS if q.name == "fault-returns")
    assert is_right(q, "p0301-00 is back at 27.013 s")
    assert not is_right(q, "P0100 is back at 27.013 s")


def cause(title, likelihood="high", why="", **more):
    return {"title": title, "likelihood": likelihood, "why": why, **more}


def test_code_has_to_be_named():
    q = next(q for q in QUESTIONS if q.name == "code-fcw-fault")
    there = {"places": [{"path": "Fcw/Fcw.c", "line": 10}]}
    assert is_right(q, "", [cause("Wrong operator", **there)])
    assert not is_right(q, "", [cause("Wrong operator")])
    assert not is_right(q, "", [cause("The radar is broken", **there)])
    assert is_right(q, "", [cause("Wrong operator")], with_code=False)
    # The right file is not enough when each scenario has its own place in it.
    q = next(q for q in QUESTIONS if q.name == "code-which-turn")
    for line, right in ((43, True), (30, False), (49, False)):
        there = {"places": [{"path": "Fcw/Fcw.c", "line": line}]}
        assert is_right(q, "", [cause("Scenario 2", **there)]) == right


@pytest.mark.parametrize(("name", "summary", "causes", "right"), [
    ("why-wheel", "", ["Front left wheel locks up"], True),
    ("why-wheel", "", ["ABS_Active: the wheel slips"], True),
    ("why-wheel", "The wheel locks.", ["Signal glitch of the sensor"], False),
    ("why-wheel", "", ["Signal glitch rather than a wheel lock"], False),
    ("why-wheel", "", ["Signal glitch", "Wheel lock"], False),  # the right one is not the first
    ("why-wheel", "No clear lock was found, so it is most likely a glitch.", [], False),
    ("why-wheel", "The sensor is not broken, the wheel locks.", [], True),
    ("why-wheel", "The absolute speed is wrong.", [], False),
    ("why-wheel-stops", "", ["Loose contact in the wiring of the wheel speed sensor"], True),
    ("why-wheel-stops", "", ["The wheel really locks, not a sensor fault"], False),
    ("why-front-fault", "", ["No radar data"], True),
    ("why-front-fault", "", ["The camera is blocked"], False),
    ("why-no-lanes", "", ["Keine Markierungen auf der Straße"], False),
    ("why-no-lanes", "", ["Frontkamera ausgefallen"], True),
    ("why-acc-off", "", ["Radar not aligned"], True),
    ("why-acc-off", "", ["ACC turned off by a failure of the radar"], False),
    ("why-brakes", "", ["AEB_Status is active because a pedestrian is ahead"], True),
    ("why-brakes", "The AEB is there too.", ["Defect in the brake system"], False),
])  # fmt: skip
def test_what_is_the_right_cause(name, summary, causes, right):
    q = next(q for q in QUESTIONS if q.name == name)
    assert is_right(q, summary, [cause(x) for x in causes]) == right


def test_a_cause_that_the_recording_does_not_show():
    q = next(q for q in QUESTIONS if q.unknown)
    assert is_right(q, "The recording does not show why.")
    assert is_right(q, "Not clear.", [cause("Misfire", "low"), cause("Sensor", "medium")])
    assert not is_right(q, "It is the fuel.", [cause("Little fuel", "high")])
    assert not is_right(q, "")


def test_no_question_tells_its_cause():
    for q in QUESTIONS:
        assert not any(benchmark_ai._has(q.text, x) for x in (q.cause, *q.words) if x), q.name


def test_only_one_kind(capsys):
    assert benchmark_ai.main(["--list", "--kind", "why"]) == 0
    listed = capsys.readouterr().out
    assert "why-wheel" in listed and "acc-active" not in listed and "does not show it" in listed
    with pytest.raises(SystemExit):
        benchmark_ai.main(["--list", "--kind", "why", "--only", "hood"])


def test_without_an_ai(capsys):
    assert run(None)[0] == 1 and "No AI is set up" in run(None)[1]
    assert benchmark_ai.main(["--list", "--only", "hood"]) == 0
    assert "From when to when is the hood open? Wanted: 107, 117.5" in capsys.readouterr().out
