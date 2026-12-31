"""The benchmark, with an AI that knows which steps to take. It takes its answers from the results
of the steps, so this also shows that the wanted answers are what is in the recordings."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app import benchmark_ai, benchmark_causes, benchmark_faults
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


def knows(endpoint):
    """An AI that takes the right steps, and answers with the last result"""

    def answer():
        rules, told = (x["content"] for x in endpoint.now.body["messages"])
        text = told.split("Question of the user:\n")[1].split("\n")[0]
        name = next(q.name for q in QUESTIONS if q.text == text)
        steps = STEPS[name]
        done = len(re.findall(r"^E\d+: ", told, re.MULTILINE))
        if "Now write the report" not in told:
            return steps[done] if done < len(steps) else action("finish")
        results = told.split("\n\nNow write the report")[0]
        lines = results.split("Result:\n")[-1].splitlines()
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


def test_questions_that_are_not_clear(endpoint):
    """The benchmark answers for the person. The cause is the one of a clear question."""
    same = {"ask-which-acc": "why-acc-off", "ask-which-braking": "why-weak-brakes",
            "ask-what-fails": "why-no-aeb", "ask-which-time": "why-camera"}  # fmt: skip
    clear = {q.name: q for q in QUESTIONS}
    for q in benchmark_ai.UNCLEAR:
        assert (q.recording, q.kind) == (clear[same[q.name]].recording, "ask")
        cause = {"title": PROOF[same[q.name]][1], "why": ""}
        assert is_right(q, "", [cause]) and not benchmark_ai._has(q.text + q.person, q.cause), q
    back = action("ask_user", questions=[{"question": "Which one?", "why": "", "choices": []}])
    title = "Front radar is misaligned"
    cause = {"title": title, "likelihood": "high", "why": "", "evidence": []}
    endpoint.says(back, action("finish"), {"summary": "It changes at 14 s.", "causes": []})
    endpoint.says(back, action("finish"), {"summary": title, "causes": [cause]})
    given = ("--only", "acc-active", "ask-which-acc", "--at-once", "1", "--asks")
    code, said = run(endpoint, *given, "--without-corrections")
    assert code == 0 and "Right: 1 of 2" in said, said
    assert "Asked back when the question was not clear: 1 of 1" in said, said
    assert "Asked back although it was clear: 1 of 1" in said, said
    after = [endpoint.question(n) for n in (1, 4)]
    assert "They do not know." in after[0] and "Not the fault that comes later." in after[1]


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
    endpoint.says(same, same, action("finish"), {"summary": "It changes at 14 s.", "causes": []})
    code, said = run(endpoint, "--only", "acc-active")
    assert code == 0 and "Right: 0 of 1 (0%)" in said, said
    assert re.search(r"^ +E1 Find signals: ACC\n +E2 Find signals$", said, re.M), said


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


# What the conditions of each made fault are, and a formula for its cause
EFFECTS = {
    "radar": (while_("FCW_Status", "=", "Fault"), "Radar_Blind == 1"),
    "camera": (while_("LKA_Status", "=", "Fault"), "Cam_Blocked == 1"),
    "battery": (while_("PowerLimited", "=", "Yes"), "BatteryTemp > 60"),
    "coolant": (while_("EngineWarningLamp", "=", "On"), "CoolantTemp > 115"),
    "wheel": (while_("ABS_Warning", "=", "Fault"), "WheelSpeedRL < 1"),
    "trunk": (while_("RCW_Status", "=", "Fault"), "TrunkOpen == 1"),
}


def finds_made_faults(endpoint, count, right=True):
    """It tests the cause, and the fault that is there at the same time."""
    made = {x.text: x.fault for x in benchmark_faults.plan(count)}

    def answer():
        rules, told = (x["content"] for x in endpoint.now.body["messages"])
        fault = made[told.split("Question of the user:\n")[1].split("\n")[0]]
        effect, cause = EFFECTS[fault]
        other = EFFECTS[benchmark_faults.FAULTS[fault].beside][1]
        words = " ".join([effect["signal"], cause.split()[0], other.split()[0]])
        steps = [
            action("find_signals", text=words),
            action("test_cause", conditions=[effect], text=cause),
            action("test_cause", conditions=[effect], text=other),
            action("finish"),
        ]
        if "Now write the report" not in told:
            return steps[len(re.findall(r"^E\d+: ", told, re.MULTILINE))]
        _, fits, wrong = re.split(r"^E\d+: ", told, flags=re.MULTILINE)[1:]
        assert "FITS: " in fits and "There at 3 of 3 effects" in fits, told
        assert "FITS ONLY PARTLY: " in wrong and "There at 1 of 3 effects" in wrong, told
        title = (cause if right else other).split()[0]
        title = title.replace("Speed", "").replace("Temp", "")
        return {"summary": "", "causes": [
            {"title": title, "likelihood": "high", "why": "", "evidence": ["E2"], "test": "E2"}
        ]}  # fmt: skip

    endpoint.says(*[answer] * 5 * count)


def test_made_faults_and_comparing_two_runs(endpoint, tmp_path):
    """The cause is there at all three times, and the other fault only at one of them."""
    file, given = tmp_path / "before.json", ("--made", "6", "--kind", "made")
    finds_made_faults(endpoint, 6, right=False)
    code, said = run(endpoint, *given, "--save", str(file), "--without-corrections")
    assert code == 0 and "Right: 0 of 6 (0%)" in said and file.is_file(), said
    assert "it would be between 0% and 39%" in said
    finds_made_faults(endpoint, 6)
    code, said = run(endpoint, *given, "--compare", str(file))
    assert code == 0 and "Right: 6 of 6 (100%)" in said, said
    assert "shown by a step with its signal: 6 of 6" in said, said
    assert "own-model, without first look, 0 corrections" in said
    assert "Right: 0 before, 6 now. 6 got better, 0 got worse" in said
    assert "with 3%. So it is a real difference." in said


def test_made_faults_are_the_same_each_time():
    plan = benchmark_faults.plan(benchmark_faults.MOST)
    assert plan[:7] == benchmark_faults.plan(7)
    assert len({x.name for x in plan}) == len(plan)
    assert max(b for x in plan for _, b, _ in x.changes) < 119
    for x, q in zip(plan, benchmark_ai.made_questions(plan), strict=True):
        assert q.kind == "made" and not benchmark_ai._has(q.text, q.cause), q.text
        other = benchmark_faults.FAULTS[benchmark_faults.FAULTS[x.fault].beside]
        assert not any(benchmark_ai._has(name, q.cause) for name in other.cause)


def test_hard_faults_have_a_known_answer_too():
    hard = benchmark_faults.hard(25)
    assert hard[:7] == benchmark_faults.hard(7) and len({x.name for x in hard}) == 25
    assert {x.kind for x in hard} == {*benchmark_faults.HARD}
    assert max(b for x in hard for _, b, _ in x.changes) < 119
    for x, q in zip(hard, benchmark_ai.made_questions(hard), strict=True):
        assert q.made == x.kind and q.unknown == (x.kind == "hidden")
        there = {name for *_, values in x.changes for name in values}
        if x.kind == "hidden":
            assert x.source is None and there.isdisjoint(benchmark_faults.FAULTS[x.fault].cause)
        else:
            assert x.source.cause.keys() <= there


def test_the_benchmark_of_the_causes(capfd):
    """It has a database and processes of its own, and never asks an AI."""
    given = ["--each", "1", "--kind", "innocent", "--least", "1"]
    assert benchmark_causes.main(given) == 0
    said = capfd.readouterr().out
    assert "or one of the first 3" in said and "1 of 1" in said, said


def test_a_cause_that_nobody_sees_is_reported():
    (made,) = benchmark_faults.hard(1)
    good = benchmark_causes.Looked(made, ("before", 2), 1, "fits", "together", ["together"], "no")
    bad = benchmark_causes.Looked(made, ("others", 1), None, "partly", "after", ["before"], "fits")
    assert good.first and good.fits and not bad.first and not bad.fits
    assert list(benchmark_causes.missed([good])) == []
    (line,) = benchmark_causes.missed([bad])
    assert "others 1, and its test says partly, after" in line
    assert sum(" 1 of 2 " in x for x in benchmark_causes.told([good, bad])) == 5


def test_what_is_luck():
    assert benchmark_ai.by_luck(0, 0) == benchmark_ai.by_luck(3, 3) == 1
    assert benchmark_ai.by_luck(5, 0) == 0.0625 and benchmark_ai.by_luck(0, 6) == 0.03125
    low, high = benchmark_ai.between(80, 100)
    assert (round(low, 2), round(high, 2)) == (0.71, 0.87)


def test_options_that_are_wrong():
    for given, why in (
        (["--only", "nothing"], "there is no question nothing"),
        (["--kind", "made"], "without --made or --hard"),
        (["--compare", "/nowhere.json"], "there is no file"),
    ):
        code, said = run(None, *given)
        assert code == 2 and why in said, said
