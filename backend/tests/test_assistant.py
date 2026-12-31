"""The assistant, with an AI that answers what the test tells it to."""

import json
import re
import threading
from itertools import pairwise

import pytest
from conftest import API, signals_by_name, upload_ready, wait_for
from pydantic import TypeAdapter
from sqlalchemy import select
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import add, create, me, person, share

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Analysis, Knowledge, KnowledgePart, utcnow
from app.services import agent, agent_tools, ai, ai_signals, learned

QUESTION = "Why does the driver brake?"


def url(mid, *more):
    return "/".join([f"{API}/measurements/{mid}/ai/analyses", *more])


def ask(client, mid, status=201, **body):
    r = client.post(url(mid), json={"question": QUESTION, **body})
    assert r.status_code == status, r.text
    return r.json()


def step(client, mid, a):
    r = client.post(url(mid, a["id"], "next"))
    assert r.status_code == 200, r.text
    return r.json()


def run(client, mid, a):
    """Until there is an answer, as the browser does it"""

    def done():
        now = step(client, mid, a)
        return now if now["state"] != "running" else None

    return wait_for(done)


def action(name, **fields):
    return {"why": f"Because of {name}", "action": name, **fields}


def report(**fields):
    return {"summary": "The driver brakes.", **fields}


FINISH = action("finish")


def brake(value="Released", **more):
    return {"signal": "S1", "operator": "=", "value": value, **more}


@pytest.fixture
def one_step(client, blf, endpoint):
    """What the AI gets for one action, after it has found the signals with these words"""

    def do(words, *actions):
        endpoint.says(*([action("find_signals", text=words)] if words else []), *actions)
        endpoint.says(FINISH, report())
        return run(client, blf["id"], ask(client, blf["id"]))["steps"][1 if words else 0 :]

    return do


@pytest.fixture(autouse=True)
def clean(client, blf):
    yield
    for a in client.get(url(blf["id"])).json():
        assert client.delete(url(blf["id"], a["id"])).status_code == 204
    for x in client.get(f"{API}/knowledge").json():
        client.delete(f"{API}/knowledge/{x['id']}")


def test_an_analysis_from_the_question_to_the_report(client, blf, endpoint):
    rule = {"kind": "rule", "title": "Brake light", "text": "BrakeActive must be Pressed."}
    client.post(f"{API}/knowledge", json=rule)
    a = ask(client, blf["id"])
    assert (a["state"], a["steps"], a["mine"], a["by"]) == ("running", [], True, "Test")
    endpoint.says(
        action("search_knowledge", text="Bremse"),
        action("find_signals", text="brems speed"),
        action("find_events", conditions=[brake()], signals=["S2"]),
        FINISH,
        report(
            summary="S1 is pressed.",
            causes=[
                {"title": "Red light", "likelihood": "high", "evidence": ["E3 and E1", "E9"]},
                {"title": "No reason", "likelihood": "high", "evidence": []},
            ],
            advice=[{"kind": "test", "text": "Record S2 again", "evidence": ["E3"]}],
            offers=[
                {"kind": "signals", "title": "Look", "signals": ["S1"], "start_s": 1, "end_s": 99},
                {"kind": "events", "title": "Brakes", "conditions": [brake()], "least_s": 0.5},
                {"kind": "bookmark", "title": "Here", "start_s": 2, "end_s": None},
                {"kind": "formula", "title": "Twice", "formula": "S2 * 2", "unit": "km/h"},
                {"kind": "formula", "title": "Bad", "formula": "S2 *", "unit": ""},
                {"kind": "signals", "title": "Unknown", "signals": ["S99"]},
            ],
            open=["The pedal", ""],
        ),
    )
    a = run(client, blf["id"], a)
    assert a["state"] == "done" and a["error"] is None
    known, found, events = a["steps"]
    assert [x["id"] for x in a["steps"]] == ["E1", "E2", "E3"]
    assert known["sources"][0]["title"] == "Brake light" and "must be Pressed" in known["text"]
    ids = {n: x["id"] for (_, n), x in signals_by_name(client, blf["id"]).items()}
    assert found["signals"][:2] == [ids["BrakeActive"], ids["VehicleSpeed"]], found["text"]
    assert "S1|BrakeActive|VehicleMotion" in found["text"]
    assert events["detail"] == "BrakeActive = Released; VehicleSpeed"
    assert "BrakeActive = 0 (Released)" in events["text"] and events["ranges"]
    assert "S2 VehicleSpeed" in events["text"]

    r = a["result"]
    assert r["summary"] == "BrakeActive is pressed."
    assert r["causes"][0]["evidence"] == ["E3", "E1"] and r["causes"][0]["likelihood"] == "high"
    assert r["causes"][1]["likelihood"] == "low", "nothing shows it"
    assert r["advice"][0]["text"] == "Record VehicleSpeed again"
    look, search, mark, formula, *rest = r["offers"]  # what cannot work is left out
    assert rest == [] and r["open"] == ["The pedal"]
    assert look["end_ns"] == client.get(f"{API}/measurements/{blf['id']}").json()["duration_ns"]
    assert search["conditions"] == [{"signal": ids["BrakeActive"], "operator": "=", "value": 0.0}]
    assert search["least_ns"] == 500_000_000
    assert mark["start_ns"] == mark["end_ns"] == 2_000_000_000
    assert formula["inputs"] == {"S2": ids["VehicleSpeed"]}

    # The AI has got what the steps show, and never the name of the file.
    assert events["text"] in endpoint.question()
    assert not any("sample" in json.dumps(x["messages"][1]) for x in endpoint.asked[:3])
    assert client.get(url(blf["id"], a["id"])).json()["result"] == r
    # Another step after the end changes nothing.
    assert step(client, blf["id"], a)["steps"] == a["steps"]


def test_what_the_user_looks_at(client, blf, endpoint):
    ids = {n: x["id"] for (_, n), x in signals_by_name(client, blf["id"]).items()}
    where = {"signals": [ids["Gear"], ids["EngineTorque"]], "start_ns": 10**9, "end_ns": 3 * 10**9}
    endpoint.says(action("statistics", signals=["S1", "S2"]), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"], **where))
    assert "S1 Gear, S2 EngineTorque [Nm]" in endpoint.question(0)
    assert "from 1 s to 3 s" in endpoint.question(0)
    text = a["steps"][0]["text"]
    assert "S1 Gear: share of the samples: " in text and "%" in text
    assert "S2 EngineTorque [Nm]: min " in text and "standard deviation" in text


def test_only_what_the_ai_may_see(client, blf, endpoint):
    ids = {n: x["id"] for (_, n), x in signals_by_name(client, blf["id"]).items()}
    endpoint.says(
        action("find_signals", text="speed torque brake"), action("bus_findings"), FINISH, report()
    )
    a = ask(client, blf["id"], where="Engine*", signals=[ids["Gear"], ids["EngineSpeed"]])
    a = run(client, blf["id"], a)
    asked = " ".join(endpoint.question(i) for i in range(4))
    assert "EngineTorque" in asked and "EngineSpeed" in asked
    for hidden in ("Gear", "VehicleSpeed", "BrakeActive", "VehicleMotion", "Steering"):
        assert hidden not in asked
    # Else it says that the DBC file is missing.
    assert a["where"] == "Engine*" and "signals of this recording" in endpoint.question(0)
    assert "Findings by kind: " in a["steps"][1]["text"]
    assert "hides other messages" in a["steps"][1]["text"]


def test_a_limit_that_hides_the_wanted_signal(client, blf, endpoint):
    endpoint.says(action("find_signals", text="gear"), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"], where="Engine*"))
    told = a["steps"][0]["text"]
    assert told.startswith("None of the") and "“Look only in” has to be changed" in told
    # The names in it can be confidential.
    assert "Engine*" not in endpoint.question(0)
    endpoint.says(action("find_signals", text="xylophone"), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["where"] == "" and "Look only in" not in endpoint.question()


def test_a_limit_from_another_recording(client, blf, endpoint):
    r = client.post(url(blf["id"]), json={"question": QUESTION, "where": "ESP*, Nothing"})
    assert r.status_code == 400 and "“Look only in” is “ESP*, Nothing”" in r.json()["detail"]
    assert endpoint.asked == [] and client.get(url(blf["id"])).json() == []


def test_when_the_status_of_the_acc_changes(client, endpoint):
    """The sample recording, with the findings that the AI has taken for a missing DBC file"""
    from pathlib import Path

    folder = Path(__file__).parents[2] / "docs" / "example"
    mid = upload_ready(client, folder / "vehicle.blf")["id"]
    files = f"{API}/measurements/{mid}/databases"
    for x in client.get(files).json():  # attached by itself, after another test had the same ID
        client.delete(f"{files}/{x['id']}")
    dbc = client.post(
        f"{API}/databases", files={"file": ("vehicle.dbc", (folder / "vehicle.dbc").read_bytes())}
    )
    body = {"database_id": dbc.json()["id"], "can_channel": 1}
    assert client.post(files, json=body).status_code == 201
    active = {"signal": "ACC_Status", "operator": "=", "value": "Active"}
    endpoint.says(
        action("find_signals", text="ACC status"),
        action("find_events", conditions=[active]),
        *(action("bus_findings"), FINISH, report()),
    )
    found, events, bus = run(client, mid, ask(client, mid))["steps"]
    assert "|ACC_Status|ACC_Info|" in found["text"] and "1=Standby, 2=Active" in found["text"]
    assert [round(x["start_ns"] / 1e9, 1) for x in events["ranges"]] == [14.0, 43.0]
    assert "invalid 416" in bus["text"]
    # Findings about hidden messages are not counted either.
    endpoint.says(action("bus_findings"), FINISH, report())
    (bus,) = run(client, mid, ask(client, mid, where="ACC_Info"))["steps"]
    assert bus["text"].startswith("Findings by kind: invalid 1\n") and "hides other" in bus["text"]
    client.delete(f"{API}/measurements/{mid}")


def test_a_formula_instead_of_a_signal(one_step):
    twice, plain, less, same, state = one_step(
        "speed",
        action("statistics", signals=["2 * VehicleSpeed", "S1"]),
        action("statistics", signals=["S1 - VehicleSpeed"]),
        action("find_events", signals=["S1 + 1"], conditions=[
            {"signal": "S1", "operator": "<", "value": "S1 * 2 - 40"}]),
        action("find_events", conditions=[{"signal": "S1 * 2 - S1", "operator": "=",
                                           "value": "S1"}]),
        action("statistics", signals=["S1 > 20"]),
    )  # fmt: skip
    doubled, single = (
        [float(x) for x in re.findall(r"(?:min|max) (\S+) at", line)]
        for line in twice["text"].splitlines()
    )
    assert doubled == [2 * x for x in single] and "2 * VehicleSpeed: min" in twice["text"]
    assert len(twice["signals"]) == 1, "only signals that the graph can show"
    assert plain["text"].startswith("S1 VehicleSpeed"), "a name with its short one is no formula"
    assert "Searched: VehicleSpeed - (VehicleSpeed * 2 - 40) < 0" in less["text"]
    assert less["detail"] == "VehicleSpeed < VehicleSpeed * 2 - 40; VehicleSpeed + 1"
    assert less["ranges"] and less["search"] is None, "a pattern of a case has no formulas"
    assert "; VehicleSpeed + 1 " in less["text"] and "True 1 times" in same["text"]
    assert "(true) " in state["text"] and "(false) " in state["text"]


def test_wrong_formulas_are_told_to_the_ai(one_step):
    steps = one_step(
        "speed",
        action("statistics", signals=["S1 - S99"]),
        action("statistics", signals=["abs(S1"]),
        action("statistics", signals=["S1 - foo(S1) * S2"]),
        action("find_events", conditions=[{"signal": "S1", "operator": "<", "value": "S99"}]),
    )
    told = [x["text"] for x in steps]
    assert "no signal “S99”" in told[0] and "is not complete" in told[1]
    assert "no function foo" in told[2] and "no state “S99”" in told[3]


def test_formulas_in_other_recordings_and_proposals(client, blf, samples, endpoint):
    upload_ready(client, samples / "sample.mf4")
    faster = [{"signal": "VehicleSpeed * 2", "operator": ">=", "value": "VehicleSpeed"}]
    endpoint.says(
        action("find_signals", text="vehicle speed"),
        action("other_recordings", conditions=faster),
        FINISH,
        report(offers=[{"kind": "events", "title": "Not possible", "conditions": faster}]),
    )
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert "true 1 times" in a["steps"][1]["text"], a["steps"][1]["text"]
    assert a["result"]["offers"] == []
    from app.api.deps import get_storage

    assert not list(get_storage().tmp.glob("assistant-*"))


def test_when_states_change(one_step):
    changes, part = one_step(
        "brake speed",
        action("state_changes", signals=["BrakeActive", "VehicleSpeed", "VehicleSpeed > 20"]),
        action("state_changes", signals=["BrakeActive"], start_s=1, end_s=1.5),
    )
    brakes, speed, fast = changes["text"].splitlines()
    assert "S1 BrakeActive: " in brakes and "0 (Released) from " in brakes
    assert "has no states" in speed and "VehicleSpeed > 20: changes" in fast
    assert part["text"].count(" from ") == 1 and "from 1 s" in part["text"]
    assert part["detail"] == "BrakeActive; 1 s to 1.5 s"


@pytest.fixture(scope="module")
def drive(client):
    from pathlib import Path

    folder = Path(__file__).parents[2] / "docs" / "example"
    mid = upload_ready(client, folder / "vehicle.blf")["id"]
    files = f"{API}/measurements/{mid}/databases"
    if not client.get(files).json():
        content = (folder / "vehicle.dbc").read_bytes()
        dbc = client.post(f"{API}/databases", files={"file": ("vehicle.dbc", content)})
        body = {"database_id": dbc.json()["id"], "can_channel": 1}
        assert client.post(files, json=body).status_code == 201
    yield mid
    client.delete(f"{API}/measurements/{mid}")


def test_what_has_changed_at_a_moment(client, drive, endpoint):
    """The radar becomes blind, and all functions that need it stop. The AI has not asked for it."""
    endpoint.says(
        action("what_changed", start_s=86),
        action("what_changed", text="camera temperature", start_s=50, end_s=50.5),
        action("what_changed"),
        action("find_signals", text="WheelSpeedFL VehicleSpeed"),
        action("find_events", conditions=[
            {"signal": "WheelSpeedFL", "operator": "<", "value": "VehicleSpeed - 8"}]),
        *(FINISH, report()),
    )  # fmt: skip
    a = run(client, drive, ask(client, drive))
    blind, hot, nothing, _, locked = a["steps"]
    assert blind["detail"] == "86 s to the end" or blind["detail"] == "86 s to 87 s"
    lines = blind["text"].splitlines()
    assert lines[0].startswith("86 s to 87 s, compared with 85 s to 86 s.")
    status = next(x for x in lines if "ACC_Status" in x)
    assert "before 1 (Standby); 4 (Not available) from 86.054 s" in status
    moved = lines[lines.index(next(x for x in lines if x.startswith("Values"))) + 1]
    assert "Radar_Blind (RadarHeader): before 0; then 0 to 1" in moved
    assert "Object_" not in blind["text"].split("Of numbered signals")[0]
    assert "Cam_HighTemperature" in hot["text"] and "ACC_Status" not in hot["text"]
    assert "needs `start_s`" in nothing["text"]
    assert [round(x["start_ns"] / 1e9, 1) for x in locked["ranges"]] == [66.4, 67.1]


def test_too_many_signals_to_compare(one_step, monkeypatch):
    monkeypatch.setattr(agent_tools, "MOST_COMPARED", 2)
    all_, some = one_step(
        "", action("what_changed", start_s=2), action("what_changed", start_s=2, text="speed")
    )
    assert "too many to compare" in all_["text"] and "compared with" in some["text"]


def test_the_ai_gets_its_notes_back(client, blf, endpoint):
    endpoint.says(
        {**action("find_signals", text="speed"), "notes": "1. The pedal is stuck."},
        {**action("bus_findings"), "notes": "2. It is the driver."},
        *(FINISH, report()),
    )
    a = run(client, blf["id"], ask(client, blf["id"]))
    asked = [x["messages"][1]["content"] for x in endpoint.asked]
    assert "Your notes so far" not in asked[0] and "The pedal is stuck." in asked[1]
    assert "It is the driver." in asked[-1] and "The pedal is stuck." not in asked[-1]
    assert a["state"] == "done"


def test_statistics_of_a_part(one_step):
    (whole, part) = one_step(
        "speed",
        action("statistics", signals=["VehicleSpeed"]),
        action("statistics", signals=["S1"], start_s="2 s", end_s=4),
    )
    assert "VehicleSpeed" in whole["text"] and whole["ranges"] == []
    assert part["ranges"] == [{"start_ns": 2 * 10**9, "end_ns": 4 * 10**9}]
    assert part["detail"].endswith("2 s to 4 s") and part["text"] != whole["text"]


def test_mistakes_are_told_to_the_ai(one_step):
    steps = one_step(
        "brake",
        action("find_events", conditions=[brake("Flying")]),
        action("find_events", conditions=[{"signal": "S77", "operator": "=", "value": "1"}]),
        action("find_events", conditions=[{**brake(), "operator": "~"}]),
        action("statistics", signals=["S1"], start_s=9, end_s=1),
        action("find_events", conditions=[{**brake(), "operator": "=="}]),
        action("dance"),
        action("find_signals", text="xylophone"),
    )
    told = [x["text"] for x in steps]
    assert "no state “Flying”" in told[0] and "no signal “S77”" in told[1]
    assert "no operator" in told[2] and "before its start" in told[3]
    assert "True " in told[4]
    assert "no action “dance”" in told[5] and "None of the" in told[6]


def test_the_bus_and_the_diagnostics(one_step):
    bus, codes = one_step("", action("bus_findings"), action("trouble_codes"))
    assert bus["text"].startswith("Findings by kind: ")
    assert "diagnostic messages" in codes["text"]


def test_trouble_codes_and_findings(client, samples, endpoint, tmp_path):
    from pathlib import Path

    folder = Path(__file__).parents[2] / "docs" / "example"
    mid = upload_ready(client, folder / "diagnostics.blf")["id"]
    endpoint.says(action("trouble_codes"), action("bus_findings"), FINISH, report())
    codes, bus = run(client, mid, ask(client, mid))["steps"]
    assert "had a fault" in codes["text"] and "ECU 0x" in codes["text"] and codes["ranges"]
    assert "status 0x" in codes["text"]
    assert bus["state"] == "done"


def test_other_recordings_have_no_names_for_the_ai(client, blf, samples, endpoint):
    other = upload_ready(client, samples / "sample.mf4")
    endpoint.says(
        action("find_signals", text="vehicle speed"),
        action("other_recordings", conditions=[{"signal": "VehicleSpeed", "operator": ">=",
                                                "value": "0"}]),
        FINISH,
        report(summary="Also in R1."),
    )  # fmt: skip
    a = run(client, blf["id"], ask(client, blf["id"]))
    found = a["steps"][1]
    names = {x["name"]: x for x in found["recordings"]}
    mine = next(k for k, x in names.items() if x["id"] == other["id"])
    assert f"{mine} (" in found["text"]
    line = next(x for x in found["text"].splitlines() if x.startswith(mine))
    assert "true 1 times" in line, line
    assert not any(x["filename"] in found["text"] for x in names.values())
    assert a["result"]["summary"] == f"Also in {names['R1']['filename']}."


def test_only_some_of_many_recordings_are_searched(client, blf, samples, one_step, monkeypatch):
    monkeypatch.setattr(agent_tools, "MOST_RECORDINGS", 1)
    newest = [upload_ready(client, samples / "sample.mf4")["id"] for _ in range(2)][1]
    (found,) = one_step("vehicle speed", action("other_recordings", conditions=[
        {"signal": "VehicleSpeed", "operator": ">=", "value": "0"}]))  # fmt: skip
    assert [x["id"] for x in found["recordings"]] == [newest]
    assert "Only the newest 1 of them" in found["text"]


def test_recordings_of_the_same_folder_are_searched_first(
    client, blf, samples, one_step, monkeypatch
):
    monkeypatch.setattr(agent_tools, "MOST_RECORDINGS", 2)
    near, newest = [upload_ready(client, samples / "sample.mf4")["id"] for _ in range(2)]
    place = client.post(f"{API}/folders", json={"name": "Customer 7"}).json()["id"]
    for x in (blf["id"], near):
        client.patch(f"{API}/measurements/{x}", json={"folder_id": place})
    (found,) = one_step("vehicle speed", action("other_recordings", conditions=[
        {"signal": "VehicleSpeed", "operator": ">=", "value": "0"}]))  # fmt: skip
    client.delete(f"{API}/folders/{place}")
    assert [x["id"] for x in found["recordings"]] == [near, newest]
    text = found["text"]
    assert "Only 2 of them were searched, those most like this one first:" in text
    first, second = text.splitlines()[-2:]
    assert first.startswith("R1 (") and "long, same folder): true" in first
    assert second.startswith("R2 (") and "folder" not in second and "Customer" not in text


def test_an_mf4_file(client, mf4, endpoint):
    endpoint.says(
        action("find_signals", text="knock"),
        action("statistics", signals=["S1"]),
        FINISH,
        report(offers=[{"kind": "signals", "title": "See", "signals": ["S1"]}]),
    )
    a = run(client, mf4["id"], ask(client, mf4["id"]))
    assert "KnockSensor [V]: min" in a["steps"][1]["text"]
    assert len(a["result"]["offers"]) == 1
    client.delete(url(mf4["id"], a["id"]))


def test_it_ends_when_it_only_repeats_itself(client, blf, endpoint):
    same = action("find_signals", text="brake")
    endpoint.says(same, same, same, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(a["steps"]) == 3
    assert "see E1" in a["steps"][1]["text"]


def test_it_ends_after_all_steps(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(agent, "MOST_STEPS", 2)
    endpoint.says(*(action("find_signals", text=x) for x in ("brake", "gear")), report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(a["steps"]) == a["most_steps"] == 2


def test_answers_that_cannot_be_read(client, blf, endpoint):
    endpoint.says("What?", FINISH, report())
    assert run(client, blf["id"], ask(client, blf["id"]))["state"] == "done"
    endpoint.says("What?", "I do not know")
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "failed" and "cannot be read" in a["error"]
    endpoint.says(500, 500)
    assert client.post(url(blf["id"], a["id"], "continue")).json()["state"] == "running"
    assert "error (500)" in run(client, blf["id"], a)["error"]
    # Small models leave out fields, or fill them with null.
    client.post(url(blf["id"], a["id"], "continue"))
    empty = {"action": "find_signals", "text": "brake", "signals": None, "conditions": None}
    endpoint.says(empty, {"action": "finish"}, {"summary": "Yes.", "causes": None})
    a = run(client, blf["id"], a)
    assert a["state"] == "done" and a["result"]["causes"] == [] and a["error"] is None


@pytest.mark.parametrize(
    "text",
    [
        '{"action": "statistics", "signals": "S1"}',
        '{"action": "statistics", "signals": "[\\"S1\\"]"}',
        '{"action": "statistics", "notes": "first\nsecond", "signals": ["S1"]}',
        'I look at {S1}: {"action": "statistics", "signals": ["S1"]} Then I see {what} it is.',
        '{"action": "statistics", "signals": ["S1"]}\n{"action": "finish"}',
    ],
)
def test_answers_that_are_nearly_right(client, blf, endpoint, text):
    """Each of them has cost a second question."""
    endpoint.says(action("find_signals", text="brake"), text, FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert [x["title"] for x in a["steps"]] == ["Find signals", "Statistics"]
    assert "samples" in a["steps"][1]["text"] and len(endpoint.asked) == 4


def test_a_list_in_one_text():
    texts = TypeAdapter(agent.Texts).validate_python
    assert texts("S1, S2") == texts('["S1", "S2"]') == ["S1", "S2"]
    assert texts("S1 - S2") == ["S1 - S2"], "a formula"
    assert texts("") == texts(None) == [] and texts("[bar]") == ["[bar]"]


def test_the_ai_is_told_what_was_wrong(client, blf, endpoint, caplog):
    wrong = {"action": "statistics", "conditions": ["secret"]}
    endpoint.says(wrong, FINISH, "secret", report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done"
    assert "could not be read" not in endpoint.question(0)
    assert "could not be read: conditions.0: Input should be" in endpoint.question(1)
    assert "could not be read: no JSON in 6 characters" in endpoint.question(3)
    assert "conditions.0: Input should be" in caplog.text and "a second time" in caplog.text
    assert "secret" not in caplog.text, "what the AI writes can be from the recording"


def test_a_slow_answer_does_not_end_it(client, blf, endpoint, monkeypatch):
    """One answer of many was too late, and all the steps before it were lost."""
    monkeypatch.setattr(get_settings(), "ai_timeout", 0.5)
    late = threading.Event()
    slow = lambda: late.wait(3) and FINISH  # noqa: E731
    look = action("find_signals", text="brake")
    endpoint.says(look, slow, FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(a["steps"]) == 1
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

    endpoint.says(action("find_signals", text="brake"), FINISH, long)
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["state"] == "done" and len(endpoint.asked) == seen + 3
    left = (busy[0] - utcnow()).total_seconds()
    assert left > 2 * agent.FOR_THE_REPORT, "nobody else may begin the same step meanwhile"


def test_older_answers_with_a_check(client, blf, endpoint):
    """They have a step "Check the answer", with what the AI has thought. It is no evidence."""
    endpoint.says(action("find_signals", text="brake"), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    with session_scope() as s:
        x = s.get(Analysis, a["id"])
        asked = {**x.steps[0]["asked"], "action": "check_answer", "text": "The pedal"}
        new = {"id": "E2", "action": "check_answer", "title": "Check the answer", "check": True}
        x.steps = [*x.steps, x.steps[0] | new | {"asked": asked, "detail": "“The pedal”"}]
    shown = client.get(url(blf["id"], a["id"])).json()["steps"]
    assert [(x["id"], x["title"]) for x in shown] == [
        ("E1", "Find signals"), ("E2", "Check the answer"),
    ]  # fmt: skip
    steps = client.get(f"{API}/knowledge/answers/{a['id']}/steps").json()["steps"]
    assert [x["id"] for x in steps] == ["E1"]

    cause = {"title": "The pedal", "likelihood": "high", "evidence": ["E1", "E2"]}
    endpoint.says(FINISH, report(causes=[cause]))
    b = run(client, blf["id"], ask(client, blf["id"], question="And why?", after=a["id"]))
    assert b["state"] == "done" and b["result"]["causes"][0]["evidence"] == ["E1"]
    assert "check_answer" not in str(agent.possible(True, True, True))


def test_stopping_while_the_ai_thinks(client, blf, endpoint):
    a = ask(client, blf["id"])

    def slow():
        # Another request does not ask the AI a second time.
        assert step(client, blf["id"], a)["wait"]
        assert client.post(url(blf["id"], a["id"], "stop")).json()["state"] == "stopped"
        return action("find_signals", text="brake")

    endpoint.says(slow)
    now = step(client, blf["id"], a)
    assert (now["state"], now["steps"]) == ("stopped", [])
    assert len(endpoint.asked) == 1
    step(client, blf["id"], a)
    assert len(endpoint.asked) == 1
    client.post(url(blf["id"], a["id"], "continue"))
    endpoint.says(FINISH, report())
    assert run(client, blf["id"], a)["state"] == "done"


def test_deleting_while_the_ai_thinks(client, blf, endpoint):
    a = ask(client, blf["id"])
    endpoint.says(lambda: client.delete(url(blf["id"], a["id"])) and FINISH, report())
    assert client.post(url(blf["id"], a["id"], "next")).status_code == 404


def test_a_busy_ai_is_asked_again(client, blf, endpoint, monkeypatch):
    import threading

    monkeypatch.setattr(ai, "_free", threading.BoundedSemaphore(1))
    a = ask(client, blf["id"])
    with ai._free:
        now = step(client, blf["id"], a)
    assert now["state"] == "running" and now["wait"]


def test_long_results_have_room(client, blf, endpoint, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 5000)
    for i in range(6):
        text = "Brake " + f"number{i} " * 100
        client.post(f"{API}/knowledge", json={"kind": "rule", "title": f"R{i}", "text": text})
    words = ("brake", "brake number1", "brake number2", "brake number3", "brake number4")
    endpoint.says(*(action("search_knowledge", text=x) for x in words), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert all("cut off" in x["text"] for x in a["steps"])
    assert len(endpoint.question().partition("Now write the report")[0]) < 8000


def test_an_endpoint_only_has_to_read_what_is_new(client, blf, endpoint):
    """Most of them keep what they have read, up to the first letter that is different."""
    shown = next(x["id"] for x in signals_by_name(client, blf["id"]).values())
    endpoint.says(LOOK, *(action("find_signals", text=x, notes=x) for x in ("brake", "speed")),
                  FINISH, report())  # fmt: skip
    a = run(client, blf["id"], ask(client, blf["id"], signals=[shown]))
    rules, asked = zip(*([y["content"] for y in x["messages"]] for x in endpoint.asked[-5:]),
                       strict=True)  # fmt: skip
    assert len({*rules}) == 1, "also for the report, and when the knowledge is empty"
    first = [x.partition("Steps so far:")[0] for x in asked]
    assert len({*first}) == 1 and "Signals in the graph of the user: S1 " in first[0]
    for n, x in enumerate(a["steps"]):
        until = asked[n + 1].index(x["text"]) + len(x["text"])
        assert all(y.startswith(asked[n + 1][:until]) for y in asked[n + 1 :])
    assert "Your notes so far:\nspeed" in asked[-1] and "\nbrake\n" not in asked[-1]
    assert "Now write the report" in asked[-1] and "Now write the report" not in asked[-2]
    assert "Actions left" in asked[-2] and "Actions left" not in asked[-1]


def test_old_results_are_shortened_seldom_and_stay_so():
    def shortened(count, room=10_000, size=2000):
        steps = [{"id": f"E{i}", "text": "x" * size} for i in range(1, count + 1)]
        return sorted(agent._shortened(steps, room), key=lambda x: int(x[1:]))

    assert shortened(5) == [] and shortened(1, room=1000) == ["E1"]
    each = [shortened(n) for n in range(1, 12)]
    assert all(b[: len(a)] == a for a, b in pairwise(each)), "one that was shortened stays so"
    assert each[5] == ["E1", "E2", "E3", "E4"] == each[6], "several at once, and then none"
    whole = [
        {"id": "E1", "text": "x" * 9000, "ticket": {"key": "A-1"}},
        {"id": "E2", "text": "x" * 5500},
    ]
    assert agent._shortened(whole, 10_000) == {"E2"}, "a ticket is never shortened"


def test_questions_that_are_refused(client, blf, endpoint, monkeypatch):
    assert "Enter a question" in ask(client, blf["id"], 400, question=" ")["detail"]
    monkeypatch.setattr(agent, "MOST", 0)
    assert "Delete one" in ask(client, blf["id"], 409)["detail"]
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    assert "No AI" in ask(client, blf["id"], 404)["detail"]


@pytest.mark.usefixtures("entra")
def test_who_can_see_and_change_it(samples, endpoint):
    (ann, _), (bob, bobs), (eve, _) = person("Ann"), person("Bob"), person("Eve")
    space = create(ann, "Cars")
    m = add(ann, samples, space)
    mid = m.rsplit("/", 1)[-1]
    where = {"workspace": space}
    x = ann.post(f"{API}/knowledge", json={"kind": "rule", "title": "Secret", "text": "Brake",
                                                "sharing": "local"},
                 params=where).json()  # fmt: skip
    a = ask(ann, mid)
    for path in (url(mid), url(mid, a["id"]), f"{API}/knowledge/{x['id']}"):
        assert bob.get(path).status_code == 404
    assert bob.get(f"{API}/knowledge", params=where).status_code == 404

    share(ann, space, bobs)
    assert bob.get(url(mid)).json()[0]["mine"] is False
    assert bob.get(f"{API}/knowledge", params=where).json()[0]["title"] == "Secret"
    for path in ("next", "stop", "continue"):
        assert bob.post(url(mid, a["id"], path)).status_code == 403
    assert bob.delete(url(mid, a["id"])).status_code == 403
    assert bob.delete(f"{API}/knowledge/{x['id']}").status_code == 403
    body = {"kind": "rule", "title": "x", "text": "y"}
    assert bob.post(f"{API}/knowledge", json=body, params=where).status_code == 403

    # Everyone can open the recording now, but not what else is in the workspace.
    assert ann.patch(m, json={"shared": True}).status_code == 200
    assert eve.get(url(mid)).json() == []
    assert eve.get(url(mid, a["id"])).status_code == 404
    endpoint.says(action("search_knowledge", text="brake"), FINISH, report())
    told = run(eve, mid, ask(eve, mid))["steps"][0]["text"]
    assert "cannot open the knowledge" in told and "Secret" not in endpoint.question()
    assert len(ann.get(url(mid)).json()) == 2 and len(eve.get(url(mid)).json()) == 1
    ann.patch(m, json={"shared": False})


@pytest.mark.usefixtures("entra")
def test_visitors_can_read_but_not_ask(samples, endpoint):
    visitor = sign_in("Vic", role=None)
    mid = add(visitor, samples).rsplit("/", 1)[-1]
    assert "Only members" in ask(visitor, mid, 403)["detail"]
    assert visitor.get(url(mid)).json() == []


def test_the_knowledge_goes_with_its_workspace(root):  # noqa: F811
    (ann, _), (bob, bobs) = person("Ann"), person("Bob")
    rule = {"kind": "rule", "title": "Rule", "text": "Brake"}
    x = ann.post(f"{API}/knowledge", json=rule).json()
    first = me(ann)
    share(ann, first, bobs)
    space = root.put(f"{ADMIN}/workspaces/{first}/owner", json={"username": bobs}).json()["id"]
    assert ann.get(f"{API}/knowledge").json() == []
    (moved,) = bob.get(f"{API}/knowledge", params={"workspace": space}).json()
    assert moved["id"] == x["id"]
    # Deleting it for good deletes the knowledge too.
    assert bob.delete(f"{API}/workspaces/{space}").status_code == 202
    assert bob.delete(f"{API}/trash/workspaces/{space}").status_code == 202

    def gone():
        with session_scope() as s:
            parts = select(KnowledgePart).where(KnowledgePart.knowledge_id == x["id"])
            return s.get(Knowledge, x["id"]) is None and s.scalar(parts) is None

    wait_for(gone)


def test_only_the_fitting_learned_names_help(client, blf):
    """ "Wheel speed" does not mean everything that people have confirmed about speeds."""
    rest = {"key": "", "kind": "input", "meaning_group": "", "meaning_unit": "", "details": {}}
    rest |= {"group": "VehicleMotion", "source": "CAN 1", "unit": "", "updated_at": utcnow()}
    known = [
        learned.Entry(meaning="wheel_speed_fl", name="Gear", right=1, **rest),
        learned.Entry(meaning="engine_speed", name="LongAccel", right=1, **rest),
    ]
    with session_scope() as s:
        found, _ = ai_signals.by_words(s, blf["id"], "wheel speed", "", 10, known)
        names = [x.name for x, _ in found]
    assert "Gear" in names and "LongAccel" not in names


def test_only_the_knowledge_of_the_chosen_tags_is_used(client, blf, endpoint):
    for title, tag in (("Old", "Release 3"), ("New", "Release 4")):
        rule = {"kind": "rule", "title": title, "text": f"Brake limit of {title}", "tags": [tag]}
        client.post(f"{API}/knowledge", json=rule)
    a = ask(client, blf["id"], tags=["release 4"])
    assert a["tags"] == ["release 4"]
    endpoint.says(action("search_knowledge", text="brake"), FINISH, report())
    done = step(client, blf["id"], a)
    text = done["steps"][0]["text"]
    assert "“New” (Release 4)" in text and "Old" not in text


def cause(client, mid, a, number=0, status=200, **body):
    r = client.put(url(mid, a["id"], "causes", str(number)), json={"ruled_out": True, **body})
    assert r.status_code == status, r.text
    return r.json()


def open_questions(client, **where):
    r = client.get(f"{API}/knowledge/questions", params=where)
    assert r.status_code == 200, r.text
    return r.json()


CAUSES = [
    {"title": "Worn tire", "likelihood": "high", "evidence": ["E1"]},
    {"title": "Wet road", "likelihood": "low", "evidence": []},
]
LOOK = action("search_knowledge", text="brake light")


def test_an_empty_knowledge_is_searched_only_once(client, blf, endpoint):
    """With one, it has looked up to three times, and each took one of its steps."""

    def offered(i):
        body = endpoint.asked[seen + i]
        names = body["response_format"]["json_schema"]["schema"]["properties"]["action"]["enum"]
        return "search_knowledge" in names, "is still empty" in body["messages"][1]["content"]

    seen = len(endpoint.asked)
    endpoint.says(LOOK, FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert "still empty, so other words do not help" in a["steps"][0]["text"]
    assert [offered(0), offered(1)] == [(True, False), (False, True)]
    # An entry for another vehicle does not help here either, one without tags does.
    for tags, there in ((["V2"], False), ([], True)):
        rule = {"kind": "rule", "title": "Tyres", "text": "They need air.", "tags": tags}
        assert client.post(f"{API}/knowledge", json=rule).status_code == 201
        seen = len(endpoint.asked)
        endpoint.says(LOOK, FINISH, report())
        a = run(client, blf["id"], ask(client, blf["id"], tags=["V1"]))
        assert ("Try other ones" in a["steps"][0]["text"]) == there
        assert offered(1) == (there, not there)


def test_causes_that_were_wrong(client, blf, endpoint):
    rule = {"kind": "rule", "title": "Brake light", "text": "BrakeActive must be Pressed."}
    client.post(f"{API}/knowledge", json=rule)
    mid = blf["id"]
    a = ask(client, mid)
    cause(client, mid, a, status=404)  # there is no answer yet
    endpoint.says(LOOK, FINISH, report(causes=CAUSES))
    a = run(client, mid, a)
    assert a["ruled_out"] == {} and open_questions(client) == [], "the knowledge has helped"
    cause(client, mid, a, 2, status=404)
    a = cause(client, mid, a, note=" It was\nnew ")
    assert a["ruled_out"]["0"]["by"] == "Test" and a["ruled_out"]["0"]["note"] == "It was\nnew"
    assert open_questions(client) == [], "the other one can still be right"
    cause(client, mid, a, 1)
    (x,) = open_questions(client)
    assert (x["id"], x["measurement_id"], x["question"]) == (a["id"], mid, QUESTION)
    assert x["why"] == "wrong" and x["searched"] == ["brake light"]
    assert x["ruled_out"] == ["Worn tire (It was\nnew)", "Wet road"]

    # The next question about this recording knows it, in the steps and for the answer.
    endpoint.says(FINISH, report())
    run(client, mid, ask(client, mid))
    for sent in endpoint.asked[-2:]:
        told = sent["messages"][1]["content"]
        assert "ruled out for this recording:\n- Worn tire (It was new)\n- Wet road" in told
    # But not when the AI may only see other signals than before.
    endpoint.says(FINISH, report())
    run(client, mid, ask(client, mid, where="CAN 1"))
    assert "Worn tire" not in endpoint.question()

    assert cause(client, mid, a, 1, ruled_out=False)["ruled_out"].keys() == {"0"}
    assert open_questions(client) == []


def test_what_the_knowledge_could_not_answer(client, blf, endpoint):
    rule = {"kind": "rule", "title": "Brake light", "text": "BrakeActive must be Pressed."}
    client.post(f"{API}/knowledge", json=rule)
    mid, no_proof = blf["id"], [{**CAUSES[0], "evidence": []}]

    def asked(*said):
        endpoint.says(*said)
        return run(client, mid, ask(client, mid))["id"]

    asked(LOOK, FINISH, report())  # it only asks for facts, and there were some
    asked(FINISH, report(causes=no_proof))  # it has not looked
    assert open_questions(client) == []
    unused = asked(LOOK, FINISH, report(causes=no_proof))
    # The second search is the same, so it is only told once.
    endpoint.says(*[action("search_knowledge", text="xylophone")] * 2, FINISH, report())
    nothing = run(client, mid, ask(client, mid, tags=["Release 4"]))["id"]
    found = open_questions(client)
    assert [x["id"] for x in found] == [nothing, unused]
    assert [x["why"] for x in found] == ["nothing", "nothing"]
    assert found[0]["searched"] == ["xylophone"]
    assert [x["tags"] for x in found] == [["Release 4"], []]

    # A case for it answers the question, and so does closing it.
    case = {
        "kind": "case",
        "title": "Xylophone",
        "symptom": "A",
        "cause": "B",
        "analysis_id": nothing,
    }
    assert client.post(f"{API}/knowledge", json=case).status_code == 201
    assert [x["id"] for x in open_questions(client)] == [unused]
    assert client.post(f"{API}/knowledge/questions/{unused}/close").status_code == 204
    assert open_questions(client) == []
    # It comes back when people find out that the answer was wrong.
    cause(client, mid, {"id": unused})
    assert [x["why"] for x in open_questions(client)] == ["wrong"]


@pytest.mark.usefixtures("entra")
def test_who_can_say_what_was_wrong(samples, endpoint):
    (ann, _), (bob, bobs), (eve, _) = person("Ann"), person("Bob"), person("Eve")
    space = create(ann, "Cars")
    m = add(ann, samples, space)
    mid, where = m.rsplit("/", 1)[-1], {"workspace": space}
    endpoint.says(LOOK, FINISH, report(causes=CAUSES[:1]))
    a = run(ann, mid, ask(ann, mid))
    done = f"{API}/knowledge/questions/{a['id']}/close"
    assert bob.get(f"{API}/knowledge/questions", params=where).status_code == 404
    cause(bob, mid, a, status=404)

    share(ann, space, bobs)
    assert len(open_questions(bob, **where)) == 1
    cause(bob, mid, a, status=403)
    assert bob.post(done, params=where).status_code == 403
    # From another workspace, nothing happens to it.
    assert bob.post(done).status_code == 204
    assert ann.post(done).status_code == 204
    assert len(open_questions(ann, **where)) == 1
    cause(ann, mid, a, note="Secret")

    # Who only sees the recording does not learn what was said about it, and leaves no question.
    assert ann.patch(m, json={"shared": True}).status_code == 200
    endpoint.says(LOOK, FINISH, report(causes=CAUSES[:1]))
    other = run(eve, mid, ask(eve, mid))
    assert "Secret" not in json.dumps(endpoint.asked[-3:])
    cause(eve, mid, other, status=403)
    assert [x["id"] for x in open_questions(ann, **where)] == [a["id"]]
    # In the trash, a recording takes its questions with it.
    assert ann.delete(m).status_code in (202, 204)
    assert open_questions(ann, **where) == []
