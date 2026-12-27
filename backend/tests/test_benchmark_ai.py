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


def events(words, *conditions, kind="find_events"):
    return [action("find_signals", text=words), action(kind, conditions=conditions)]


def extremes(signal):
    return [action("find_signals", text=signal), action("statistics", signals=[signal])]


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
        steps = STEPS[next(q.name for q in QUESTIONS if q.text == text)]
        done = len(re.findall(r"^E\d+: ", told, re.MULTILINE))
        if "Now write the report" not in rules:
            return steps[done] if done < len(steps) else action("finish")
        lines = told.split("Result:\n")[-1].splitlines()
        found = [x for x in lines if "never true" not in x and "first read" not in x]
        return {"summary": "\n".join(found + [x for x in lines if "there again" in x])}

    endpoint.says(*[answer] * 13 * len(QUESTIONS))


def test_all_answers_are_in_the_recordings(endpoint):
    knows(endpoint)
    code, said = run(endpoint)
    assert code == 0 and f"Right: {len(QUESTIONS)} of {len(QUESTIONS)} (100%)" in said, said
    assert re.search(r"^acc-active +RIGHT +\d+ s, 2 steps, 4,936 \+ 224 tokens$", said, re.M), said
    assert STEPS.keys() == {q.name for q in QUESTIONS}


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


def test_without_an_ai(capsys):
    assert run(None)[0] == 1 and "No AI is set up" in run(None)[1]
    assert benchmark_ai.main(["--list", "--only", "hood"]) == 0
    assert "From when to when is the hood open? Wanted: 107, 117.5" in capsys.readouterr().out
