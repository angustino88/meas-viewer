"""The AI endpoint is a small server here, which answers what the test tells it to."""

import json
import threading

import can
import numpy as np
import pytest
from asammdf import MDF, Source
from asammdf import Signal as MdfSignal
from conftest import API, signals_by_name, upload_ready, wait_for
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from app import check_ai
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.domain.models import AiWay
from app.llm import ai, ai_usage
from app.services import ai_signals, usage
from app.services.errors import ServiceError
from app.services.matching import Row

TARGETS = range(1, 7)
DBC = """VERSION ""
BU_: ECU
BO_ 100 FZ_01: 8 ECU
 SG_ KBI_angez : 0|16@1+ (0.01,0) [0|655] "km/h" ECU
 SG_ PsiPunkt : 16|16@1- (0.01,0) [-300|300] "deg/s" ECU
 SG_ tmot : 32|8@1+ (1,-40) [-40|215] "degC" ECU
 SG_ Fahrstufe : 40|4@1+ (1,0) [0|15] "" ECU
 SG_ LG_Breite : 44|10@1+ (0.0001,0) [0|1] "deg" ECU

""" + "\n".join(
    f"BO_ {200 + n} Ziel_{n:02}: 8 ECU\n"
    f' SG_ Z{n:02}_lx : 0|16@1+ (0.01,0) [0|655] "m" ECU\n'
    f' SG_ Z{n:02}_ly : 16|16@1- (0.01,0) [-300|300] "m" ECU\n'
    f' SG_ Z{n:02}_Kl : 32|4@1+ (1,0) [0|15] "" ECU\n'
    for n in TARGETS
)  # fmt: skip
DBC += """
CM_ SG_ 100 PsiPunkt "Drehrate | um die Hochachse";
VAL_ 100 Fahrstufe 0 "P" 1 "R" 2 "N" 3 "D" ;
"""
YAW = {"name": "YawRate", "group": "Motion", "source": "CAN 1", "unit": "rad/s"}
SPEED = {"name": "VehicleSpeed", "group": "Motion", "source": "CAN 1", "unit": "mph"}


@pytest.fixture(scope="module")
def drive(client, tmp_path_factory):
    path = tmp_path_factory.mktemp("ai") / "odd names.blf"
    with can.Logger(path) as writer:
        for i in range(200):
            for can_id in (100, *(200 + n for n in TARGETS)):
                data = bytes([i % 200, 1, 2, 0, 90, 3, 0, 0])
                writer(can.Message(1000 + i / 50, can_id, False, data=data, channel=0))
    mid = upload_ready(client, path)["id"]
    r = client.post(f"{API}/databases", files={"file": ("odd.dbc", DBC.encode())})
    body = {"database_id": r.json()["id"], "can_channel": 1}
    assert client.post(f"{API}/measurements/{mid}/databases", json=body).status_code == 201
    wait_for(lambda: ("FZ_01", "tmot") in signals_by_name(client, mid))
    return mid


SOMEBODY = ai.Asker("somebody", "search", token=AiWay.SERVER)


def same(*found, wanted=1):
    return {"answers": [{"wanted": wanted, "found": list(found)}]}


def signals(client, mid, *wanted, status=200, where=""):
    body = {"signals": list(wanted), "where": where}
    r = client.post(f"{API}/measurements/{mid}/ai/signals", json=body)
    assert r.status_code == status, r.text
    return r.json()


def vehicle(client, mid, part, chosen=None, status=200, where=""):
    body = {"part": part, "signals": chosen or {}, "where": where}
    r = client.post(f"{API}/measurements/{mid}/ai/vehicle", json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_nothing_is_offered_without_an_endpoint(client, drive):
    assert client.get(f"{API}/ai").json()["available"] is False
    assert "No AI" in signals(client, drive, YAW, status=404)["detail"]


@pytest.mark.parametrize(
    "url, model, good",
    [
        ("", "", True), ("http://ai:8000/v1", "m", True), ("https://ai.example.com/v1", "m", True),
        ("http://ai:8000/v1", "", False), ("", "m", False), ("ai:8000/v1", "m", False),
        ("file:///etc/passwd", "m", False),
    ],
)  # fmt: skip
def test_settings(url, model, good):
    s = Settings(ai_base_url=url, ai_model=model, _env_file=None)
    if good:
        s.check_ai()
    else:
        with pytest.raises(RuntimeError, match="AI_BASE_URL"):
            s.check_ai()


def test_a_signal_with_another_name(client, drive, endpoint):
    assert client.get(f"{API}/ai").json()["available"] is True

    def answer():
        found = {**endpoint.line("PsiPunkt"), "n": "", "why": "Psi with a dot is the yaw rate"}
        # Lines and wanted signals that do not exist, and the same one again, are left out.
        lost = {"signal": "Psi", "number": 999, "n": "", "why": ""}
        a = same(lost, found, found)
        a["answers"].append({"wanted": 7, "found": [found]})
        return a

    endpoint.says(answer)
    r = signals(client, drive, YAW, SPEED)
    ((yaw,), speed) = r["suggestions"]
    assert speed == [] and r["listed"] == r["of"] == 5 + 3 * len(TARGETS)
    assert yaw["name"] == "PsiPunkt" and yaw["group"] == "FZ_01"
    assert yaw["factor"] == pytest.approx(0.0174533) and "Psi" in yaw["why"]
    assert endpoint.paths == ["/v1/chat/completions"]
    assert endpoint.headers[0]["Authorization"] == "Bearer secret"
    assert endpoint.asked[0]["model"] == "own-model"
    schema = endpoint.asked[0]["response_format"]["json_schema"]["schema"]
    assert schema["additionalProperties"] is False and schema["required"] == ["answers"]


def test_a_small_model_that_mixes_up_numbers(client, drive, endpoint):
    """Seen with a model of 3 billion parameters: it knows the name, but not the number."""
    empty = {"signal": "PsiPunkt", "number": "", "why": None, "more": 1}
    wrong = {"signal": "1|kbi_angez|FZ_01", "number": 4}
    endpoint.says({"answers": [{"wanted": "1", "found": [empty]}, {"wanted": 2, "found": [wrong]}]})
    r = signals(client, drive, YAW, SPEED)["suggestions"]
    assert [[x["name"] for x in found] for found in r] == [["PsiPunkt"], ["KBI_angez"]]


def test_a_small_model_that_writes_numbers_for_all(client, drive, endpoint):
    """Seen with a model of 7 billion parameters: the first objects one by one, not {n}."""
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    line = lambda n: {**endpoint.line("Z{n}_lx"), "signal": f"Z{n}_lx"}  # noqa: E731
    endpoint.says(
        lambda: {"found": [{"input": f"object.{n}.distance_x", **line(n)} for n in (1, 2)]}
    )
    r = vehicle(client, drive, "around")
    assert r["signals"] == {f"object.{n}.distance_x": ids[f"Z{n:02}_lx"] for n in TARGETS}
    assert r["found"] == [{"input": "object.{n}.distance_x", "name": "Z{n}_lx", "count": 6}]
    endpoint.says(lambda: same({**line(3), "signal": "Z03_lx", "n": ""}))
    wanted = {"name": "Obj3_DistX", "group": "Objects", "unit": "m"}
    assert [x["name"] for x in signals(client, drive, wanted)["suggestions"][0]] == ["Z03_lx"]


def test_what_is_sent(client, drive, endpoint):
    endpoint.says({"answers": []})
    signals(client, drive, {**YAW, "states": {}})
    text = json.dumps(endpoint.asked)
    assert "odd names" not in text and "test@example.com" not in text and drive not in text
    lines = endpoint.question().splitlines()
    # A comment cannot add a column, and the objects are one line each.
    assert any("PsiPunkt|FZ_01|deg/s|Drehrate / um die Hochachse" in x for x in lines)
    assert any("Fahrstufe|FZ_01|||0=P, 1=R, 2=N, 3=D" in x for x in lines)
    assert sum("_lx" in x for x in lines) == 1
    assert any("Z{n}_lx ({n} is 1 to 6)|Ziel_{n}|m" in x for x in lines)


def test_one_of_many_alike(client, drive, endpoint):
    wanted = {"name": "Obj3_DistX", "group": "Objects", "unit": "m"}
    line = lambda n: {**endpoint.line("Z{n}_lx"), "n": n, "why": ""}  # noqa: E731
    endpoint.says(lambda: same(line("3"), line("77"), line("")))
    assert [x["name"] for x in signals(client, drive, wanted)["suggestions"][0]] == ["Z03_lx"]


def test_inputs_of_the_vehicle(client, drive, endpoint):
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}

    def of_car():
        at = endpoint.line
        return {"found": [
            {"input": "speed", **at("KBI_angez")},
            {"input": "yaw_rate", **at("PsiPunkt")},
            {"input": "steering", **at("tmot")},  # an angle in degC
            {"input": "gear", **at("PsiPunkt")},  # is used already
            {"input": "longitude", **at("LG_Breite")},  # no place without the latitude
            {"input": "wheel_speed_fl", **at("Fahrstufe")},  # nothing without the right one
            {"input": "object.{n}.distance_x", **at("Z{n}_lx")},  # was not asked
        ]}  # fmt: skip

    def around():
        at = endpoint.line
        return {"found": [
            {"input": "object.{n}.distance_x", **at("Z{n}_lx")},
            {"input": "object.{n}.distance_y: in m", **at("Z{n}_ly")},
            {"input": "object.{n}.weight", **at("Z{n}_Kl")},
            {"input": "object.{n}.speed_x", **at("Z{n}_Kl")},
            {"input": "radar/object.{n}.type", **at("Z{n}_Kl")},
        ]}  # fmt: skip

    endpoint.says(of_car, around)
    car = vehicle(client, drive, "car")
    assert car["signals"] == {"speed": ids["KBI_angez"], "yaw_rate": ids["PsiPunkt"]}
    assert "object" not in endpoint.question().split("Signals of the recording:")[0]
    r = vehicle(client, drive, "around", car["signals"])
    assert "how fast the car turns" not in endpoint.question()
    objects = {f"object.{n}.distance_{a}": ids[f"Z{n:02}_l{a}"] for n in TARGETS for a in "xy"}
    objects |= {f"object.{n}.speed_x": ids[f"Z{n:02}_Kl"] for n in TARGETS}
    assert r["signals"] == objects
    assert [(x["input"], x["count"]) for x in r["found"]] == [
        ("object.{n}.distance_x", 6), ("object.{n}.distance_y", 6), ("object.{n}.speed_x", 6),
    ]  # fmt: skip
    assert r["found"][0]["name"] == "Z{n}_lx"
    # What it found can be shown.
    url, body = f"{API}/measurements/{drive}/vehicle", {"start_ns": 0, "end_ns": 10**9}
    wait_for(lambda: client.post(url, json={**body, "signals": car["signals"]}).status_code == 200)


def test_what_is_chosen_stays(client, drive, endpoint):
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    chosen = {"speed": ids["KBI_angez"]}
    chosen |= {f"object.{n}.distance_x": ids[f"Z{n:02}_lx"] for n in (1, 2)}
    endpoint.says(
        lambda: {"found": [
            {"input": "speed", **endpoint.line("PsiPunkt")},
            {"input": "object.{n}.type", **endpoint.line("Z{n}_Kl")},
        ]}
    )  # fmt: skip
    r = vehicle(client, drive, "around", chosen)
    assert r["listed"] == r["of"] == 5 + 3 * len(TARGETS) - len(chosen)
    # Only the objects that are there already get something more.
    assert r["signals"] == {f"object.{n}.type": ids[f"Z{n:02}_Kl"] for n in (1, 2)}
    asked = endpoint.question()
    inputs, rest = asked.split("Signals of the recording:")
    assert "object.{n}.type" in inputs
    listed, already = rest.split("Chosen already")
    assert "KBI_angez" not in listed and "speed|KBI_angez|FZ_01" in already


def test_nothing_is_asked_when_all_is_chosen(client, drive, endpoint):
    (speed, *_) = (x["id"] for x in signals_by_name(client, drive).values())
    r = vehicle(client, drive, "car", dict.fromkeys(ai_signals._CAR, speed))
    assert r["found"] == [] and not endpoint.asked


def test_a_sensor_with_a_name_is_left_to_the_user(client, drive, endpoint):
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    endpoint.says(lambda: {"found": [{"input": "object.{n}.type", **endpoint.line("Z{n}_Kl")}]})
    r = vehicle(client, drive, "around", {"radar/object.1.distance_x": ids["Z01_lx"]})
    assert r["signals"] == {} and r["found"] == []
    assert "object.{n}" not in endpoint.question() and "lane.{n}" in endpoint.question()


@pytest.mark.parametrize(
    "answers, status, text",
    [
        ([401], 502, "refused the key"), ([404], 502, "address or model"), ([503], 502, "(503)"),
        ([500, 500], 502, "(500)"),
        ([302], 502, "(302)"), (["I do not know"], 502, "invalid response"),
        (['{"answers": 5}'], 502, "invalid response"), ([400, 400], 502, "too long"),
    ],
)  # fmt: skip
def test_problems_are_explained(client, drive, endpoint, answers, status, text):
    endpoint.says(*answers)
    assert text in signals(client, drive, YAW, status=status)["detail"]
    assert len(endpoint.asked) == len(answers)  # also no request to another address
    assert "secret" not in text


@pytest.mark.parametrize("refusal", [400, 422, 500])
def test_a_server_without_schemas(client, drive, endpoint, refusal):
    """Many own servers do not know them, or their model writes something around the answer."""
    text = '<think>{"answers": 1}?</think>Here:\n```json\n{"answers": []}\n```'
    endpoint.says(refusal, text)
    assert signals(client, drive, YAW)["suggestions"] == [[]]
    assert "response_format" not in endpoint.asked[1]
    assert "JSON of this schema" in endpoint.asked[1]["messages"][0]["content"]


def test_unreachable_slow_and_busy(client, drive, endpoint, monkeypatch):
    s = get_settings()
    wait = threading.Event()
    monkeypatch.setattr(s, "ai_timeout", 0.2)
    endpoint.says(lambda: wait.wait(5) and {"answers": []})
    assert "too long to answer" in signals(client, drive, YAW, status=504)["detail"]
    wait.set()
    monkeypatch.setattr(s, "ai_base_url", "http://127.0.0.1:9/v1")
    assert "cannot be reached" in signals(client, drive, YAW, status=502)["detail"]
    monkeypatch.setattr(ai, "_free", threading.BoundedSemaphore(1))
    with ai._free:
        assert "busy" in signals(client, drive, YAW, status=503)["detail"]


def test_only_for_those_who_can_open_the_recording(client, endpoint):
    signals(client, "unknown", YAW, status=404)
    vehicle(client, "unknown", "car", status=404)
    assert not endpoint.asked


def row(i, name, group="M", unit="", comment="", source="CAN 1"):
    return Row(str(i), name, unit, comment, "numeric", None, group, source, 9)


def lines(*names):
    found = ai_signals.lines_of([row(i, n) for i, n in enumerate(names)])
    return {x.name: len(x.rows) for x in found}


def test_signals_that_only_differ_in_a_number():
    many = [f"Obj{n:02}_c{k}" for n in range(1, 9) for k in range(4)]
    # The number of the object, not that of the coefficient, which says what it is.
    assert lines(*many) == {f"Obj{{n}}_c{k}": 8 for k in range(4)}
    assert lines("LL_c0", "LL_c1", "LL_c2", "LL_c3") == dict.fromkeys(
        ["LL_c0", "LL_c1", "LL_c2", "LL_c3"], 1
    )
    # Also the second one, whose number is there twice
    assert lines(*[f"R2_Obj{n}_X" for n in range(1, 21)]) == {"R2_Obj{n}_X": 20}
    rows = [row(n, f"Obj{n:02}_X", f"Object_{n:02}") for n in range(1, 21)]
    ((x),) = ai_signals.lines_of(rows)
    assert (x.name, x.group, x.one("7").name) == ("Obj{n}_X", "Object_{n}", "Obj07_X")


class Signals:
    """Stands in for those in the database."""

    def __init__(self, rows):
        self.rows, self.count, self.sources = rows, len(rows), False

    def each(self):
        return iter(self.rows)


def topic(name, *units):
    return ai_signals._Topic(name, ai_signals.spellings(name), units=units)


def parts(*pieces):
    return {"answers": [{"wanted": i, "parts": p} for i, p in enumerate(pieces, 1)]}


def test_a_recording_with_too_many_signals(monkeypatch, endpoint):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 3000)
    many = [f"Status_{chr(97 + i % 26)}{chr(97 + i // 26 % 26)}_x" for i in range(600)]
    rows = [row(i, name) for i, name in enumerate([*many, "PsiPunkt", "ESP_ay", "Relay_K"])]
    endpoint.says(parts(["Psi", "status", "ay", "", None, "7"]))
    shown = ai_signals.listing(Signals(rows), [topic("YawRate")], SOMEBODY)
    assert "1|YawRate" in endpoint.question()
    # What only few names have comes first.
    assert {x.name for x in shown.lines[:2]} == {"PsiPunkt", "ESP_ay"}
    assert "Relay_K" not in shown.text
    assert len(shown.text) <= 3000 + 100 and 2 < shown.listed < shown.of == 603


def test_each_wanted_signal_gets_its_share(monkeypatch, endpoint):
    """Many names have "Veh", and more have "Psi" than the list has room for."""
    monkeypatch.setattr(get_settings(), "ai_list_chars", 2000)
    two = [f"{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(400)]
    names = [f"VehDoorLockTimer{x}" for x in two] + [f"Psi{x}" for x in two]
    rows = [row(i, name) for i, name in enumerate(names)]
    rows += [
        row("v", "VehV_v"),
        row("t", "VehT", unit="degC"),
        row("s", "VehLongName_x", "", "km/h"),
    ]
    endpoint.says(parts(["veh"], ["psi"]))
    shown = ai_signals.listing(Signals(rows), [topic("Speed", "speed"), topic("YawRate")], SOMEBODY)
    listed = [x.name for x in shown.lines]
    assert {"VehV_v", "VehLongName_x"} <= set(listed[:6])
    assert "VehT" not in listed  # a temperature is no speed
    veh = sum(x.startswith("Veh") for x in listed)
    assert abs(veh - len(listed) / 2) <= 1


def test_the_own_words_are_enough_when_the_ai_forgets_a_signal(monkeypatch, endpoint):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 2000)
    two = [f"{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(400)]
    rows = [row(i, f"Door{x}_long_name") for i, x in enumerate(two)]
    rows.append(row("g", "Gierrate"))
    endpoint.says({"answers": []})
    shown = ai_signals.listing(Signals(rows), [topic("YawRate")], SOMEBODY)
    assert [x.name for x in shown.lines] == ["Gierrate"]


def test_comments_that_say_it_are_shown(monkeypatch, endpoint):
    """Of the inputs of the vehicle view too: the names only have numbers."""
    monkeypatch.setattr(get_settings(), "ai_list_chars", 4000)
    two = [f"{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(500)]
    # Each has a typical piece, so these alone would fill the list.
    rows = [row(i, f"WheelBeamSteer{x}", comment="Light wheel torque") for i, x in enumerate(two)]
    says = {
        "Wheel speed front left, filtered": "km/h", "Raddrehzahl vorne rechts": "1/min",
        "Yaw rate of the vehicle": "deg/s", "Lenkradwinkel": "deg", "Low beam headlight": "",
    }  # fmt: skip
    rows += [row(1000 + i, f"T{i}", "K", unit, x) for i, (x, unit) in enumerate(says.items())]
    # The same words, but the unit says that it is something else.
    rows.append(row("no", "T99", "K", "bar", "Yaw rate"))
    shown = ai_signals.listing(Signals(rows), ai_signals._car_topics({}, {}), SOMEBODY)
    assert shown.listed < 200 and not endpoint.asked
    assert all(x in shown.text for x in says) and "T99" not in shown.text


@pytest.mark.parametrize(
    ("name", "group", "comment"),
    [
        ("WheelSpeed_q", "M", "Front left"),
        ("vFL_q", "M", "Wheel speed"),
        ("xK_q", "WheelSpeeds", "Front left"),
        ("FrontLeft_q", "WheelSpeeds", ""),
        (
            "xK_q",
            "M",
            "This signal is sent by the brake control unit every 10 ms. It contains the wheel speed"
            " at the front left, corrected with the tire radius, and is 0 if the voltage is low",
        ),
    ],
)
def test_the_name_message_and_comment_say_it_together(monkeypatch, name, group, comment):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 4000)
    two = [f"{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(500)]
    rows = [row(i, f"WheelBeamSteer{x}", comment="Light wheel torque") for i, x in enumerate(two)]
    rows.append(row("it", name, group, "km/h", comment))
    shown = ai_signals.listing(Signals(rows), ai_signals._car_topics({}, {}), SOMEBODY)
    assert name in {x.name for x in shown.lines}
    # Of a long comment, the AI sees the sentence that says it.
    assert len(comment) < 80 or "It contains the wheel speed at the front left" in shown.text


@pytest.mark.parametrize(
    ("name", "group", "states"),
    [
        ("xK_q", "M", ["Low beam off", "Low beam on"]),
        ("xK_q", "Blinker", ["Off", "Left", "Right"]),
        ("GearLever_q", "M", ["Park", "Reverse", "Neutral", "Drive"]),
        ("xK_q", "M", [*(f"Reserved {x}" for x in "abcdefghijkl"), "High beam on"]),
    ],
)
def test_the_texts_of_the_states_say_it_too(monkeypatch, name, group, states):
    monkeypatch.setattr(get_settings(), "ai_list_chars", 4000)
    two = [f"{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(500)]
    rows = [row(i, f"WheelBeamSteer{x}", comment="Light wheel torque") for i, x in enumerate(two)]
    it = row("it", name, group)
    it.value_table = {str(i): x for i, x in enumerate(states)}
    shown = ai_signals.listing(Signals([*rows, it]), ai_signals._car_topics({}, {}), SOMEBODY)
    assert name in {x.name for x in shown.lines}
    # The AI only sees some of many states, but the one that says it.
    assert states[-1] in shown.text


def test_numbered_names_with_other_comments_stay_apart():
    rows = [row(i, f"T{i}", comment=f"Value {x}") for i, x in enumerate("abcdefgh")]
    assert len(ai_signals.lines_of(rows)) == 8
    rows = [row(i, f"Obj{i}_x", comment=f"Distance of object {i}") for i in range(8)]
    assert len(ai_signals.lines_of(rows)) == 1


def test_words_of_a_phrase():
    wanted = {"yaw": 0.8, "rate": 0.3}

    def says(text):
        return ai_signals._says(wanted, ai_signals._words_of(text))

    assert says("YawRate") == 1 and says("Gierrate") == 1
    assert says("Yaw rate, filtered") > 0.9 > says("Yaw rate, brake torque")
    assert says("yaw") > says("rate") > says("torque") == 0


def test_a_recording_with_very_many_signals(client, drive, endpoint, monkeypatch):
    """They are read in portions, and only what could be meant is kept."""
    monkeypatch.setattr(ai_signals, "MOST_LOADED", 10)
    monkeypatch.setattr(ai_signals, "PORTION", 7)
    # What the names of a yaw rate look like is known without the AI.
    endpoint.says(lambda: same(endpoint.line("PsiPunkt")))
    r = signals(client, drive, YAW)
    assert [x["name"] for x in r["suggestions"][0]] == ["PsiPunkt"]
    assert len(endpoint.asked) == 1 and "Z01_lx" not in endpoint.question()
    assert r["listed"] < r["of"] == 5 + 3 * len(TARGETS)
    # The name of a message counts too, and "ly" is a word in Z01_ly, but "ps" none in PsiPunkt.
    endpoint.says(parts(["ziel_03", "ly", "ps"]), {"answers": []})
    r = signals(client, drive, {"name": "Qqq", "group": "", "unit": ""})
    text = endpoint.question()
    assert "_ly" in text and "PsiPunkt" not in text and "KBI_angez" not in text


def by_words(monkeypatch, rows, text, most=30):
    """What the assistant finds in a recording with these signals, the best one first"""

    class Signals:
        def __init__(self, *_):
            self.count = len(rows)

        def each(self):
            return iter(rows)

    monkeypatch.setattr(ai_signals, "_Signals", Signals)
    found, _ = ai_signals.by_words(None, "", text, "", most)
    return [x.name for x, _ in found]


def test_a_cryptic_name_with_a_clear_comment(monkeypatch):
    """Many names have one of the words, and many comments too, but only one comment has all."""
    letters = [f"{a}{b}{c}" for a in "abcdefghij" for b in "klmnopqrst" for c in "uvwxyzabcd"]
    names = [row(i, f"Whl{x}_SpeedFront", comment=f"Task {x}") for i, x in enumerate(letters)]
    beside = [row(f"b{i}", f"Q{x}", comment=f"speed {x}") for i, x in enumerate(letters * 3)]
    for x in beside:  # they are not alike, and there are more than are ranked for one word
        x.group = f"M{x.id}"
    cryptic = row("this", "xK_x7", comment="Wheel speed front left")
    rows = [*names, *beside, cryptic]
    monkeypatch.setattr(ai_signals, "MOST_RANKED", 500)
    assert "xK_x7" in by_words(monkeypatch, rows, "wheel speed front left")[:2]
    assert "xK_x7" in by_words(monkeypatch, rows, "Raddrehzahl vorne links")[:2]
    assert "xK_x7" in by_words(monkeypatch, rows, "wheel speed front left vl rad geschw")[:2]
    # One common word says too little.
    assert "xK_x7" not in by_words(monkeypatch, rows, "speed")


def test_names_that_only_differ_in_a_number_with_their_own_comments(monkeypatch):
    about = ["Oil temperature", "Wheel speed front left", "Wheel speed front right", "Oil level"]
    rows = [row(i, f"T{101 + i}", comment=x) for i, x in enumerate(about)]
    rows += [row(f"o{i}", f"Obj{i}_x", comment=f"Wheel speed of object {i}") for i in range(9)]
    found = by_words(monkeypatch, rows, "wheel speed front left")
    assert found[0] == "T102" and "T103" in found
    assert sum(x.startswith("Obj") for x in found) == 1


def test_the_signals_stay_in_the_order_of_the_recording():
    """The order of the pieces is another one in each process, because they are a set."""
    rows = [row(i, f"T{101 + i}", comment=x) for i, x in enumerate(("left", "wheel", "speed"))]
    for pieces in (["speed", "wheel", "left"], ["wheel", "left", "speed"]):
        found = ai_signals._Hits(rows, pieces)
        assert [x.name for x in found.rows] == ["T101", "T102", "T103"]
        assert found.beside == {"left": [0], "wheel": [1], "speed": [2]}


def test_the_wanted_one_of_signals_that_only_differ_in_a_number(monkeypatch):
    rows = [row(i, f"Cam_Obj{i}_Class", group=f"Cam_Obj{i}") for i in range(1, 5)]
    rows += [row(f"c{i}", f"Cell_{i:03}_Volt", group="Cells") for i in range(1, 30)]
    assert by_words(monkeypatch, rows, "cam_obj3_class")[0] == "Cam_Obj3_Class"
    assert by_words(monkeypatch, rows, "class of the object 4")[0] == "Cam_Obj4_Class"
    assert by_words(monkeypatch, rows, "cell voltage 17")[0] == "Cell_017_Volt"
    assert by_words(monkeypatch, rows, "cell voltage")[0] == "Cell_001_Volt"
    assert by_words(monkeypatch, rows, "cell voltage 99") == ["Cell_001_Volt"]


def test_clear_comments_leave_places_for_names(monkeypatch):
    letters = [f"{a}{b}" for a in "abcdefghij" for b in "klmnopqrst"]
    rows = [row(i, f"x{x}", comment="Pressure of the brake") for i, x in enumerate(letters)]
    rows += [row(f"n{i}", f"{x}_BrakePressure") for i, x in enumerate(letters)]
    found = by_words(monkeypatch, rows, "brake pressure")
    assert sum("BrakePressure" in x for x in found) == 15 and len(found) == 30


def test_the_pieces_of_all_inputs_can_be_found():
    for name, pieces in ai_signals.PIECES.items():
        assert pieces and pieces == {p.casefold() for p in pieces}, name
        assert all(2 <= len(p) and p.replace("_", "").isalpha() for p in pieces), name
    assert {*ai_signals._CAR, *ai_signals._THINGS} <= set(ai_signals.PIECES)
    known = ai_signals._known
    assert known("VehSpd") == ai_signals.PIECES["speed"]
    assert not known("OilTemperature") and not known("EngineSpeed")


def test_only_the_messages_and_channels_that_the_user_wants(client, drive, endpoint):
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    endpoint.says(*[{"answers": []}] * 4)
    for where, some, none in (
        ("FZ*", "PsiPunkt", "Ziel"), ("-fz_01", "Ziel", "PsiPunkt"),
        ("CAN 1, -Ziel_*", "PsiPunkt", "Ziel"), ("Ziel_02, FZ_01, -FZ*", "Z02_lx", "Ziel_01"),
    ):  # fmt: skip
        r = signals(client, drive, YAW, where=where)
        text = endpoint.question()
        assert some in text and none not in text, where
        assert r["listed"] == r["of"] < 5 + 3 * len(TARGETS)
    asked = len(endpoint.asked)
    # Of many recordings, one can have none of them. The others are still asked.
    r = signals(client, drive, YAW, where=" ABC ")
    assert r == {"suggestions": [[]], "listed": 0, "of": 0}
    assert vehicle(client, drive, "car", where="ABC") == {
        "signals": {}, "found": [], "listed": 0, "of": 0,
    }  # fmt: skip
    assert len(endpoint.asked) == asked
    # Also not the names of what is chosen already.
    endpoint.says({"found": []})
    r = vehicle(client, drive, "car", {"speed": ids["KBI_angez"]}, where="-FZ_01")
    assert "KBI_angez" not in endpoint.question()
    assert r["listed"] == r["of"] == 3 * len(TARGETS)


def test_tokens_are_limited_and_counted(client, drive, endpoint, monkeypatch, caplog):
    caplog.set_level("INFO")
    # Some servers only know the newer name of the setting.
    endpoint.says((400, "Use 'max_completion_tokens' instead of 'max_tokens'"), {"answers": []})
    signals(client, drive, YAW)
    first, second = endpoint.asked
    assert first["max_tokens"] == second["max_completion_tokens"] == 4000
    assert "max_tokens" not in second and "response_format" in second
    line = next(x.message for x in caplog.records if x.message.startswith("AI question"))
    assert line.startswith("AI question SameAnswer: 1234 + 56 tokens")
    monkeypatch.setattr(get_settings(), "ai_max_tokens", 0)
    endpoint.says({"answers": []})
    signals(client, drive, YAW)
    assert "max_tokens" not in endpoint.asked[-1]


def test_things_of_two_sensors_are_not_mixed():
    fits = ai_signals._Fits({}, set())
    assert fits("object.1.distance_x", row(1, "A", unit="m"))
    assert not fits("object.1.distance_y", row(2, "B", unit="m", source="CAN 2"))
    assert fits("object.7.distance_y", row(3, "C", unit="m"))
    assert fits("lane.left.offset", row(4, "D", unit="m", source="CAN 2"))


def test_an_answer_that_was_cut_off(endpoint):
    endpoint.says('{"parts": ["a"]')
    with pytest.raises(ServiceError, match="invalid response"):
        ai.ask("", "", ai_signals._PartsAnswer, SOMEBODY)


def test_the_use_is_counted_for_the_report(client, drive, endpoint, monkeypatch):
    def used(kind):
        with session_scope() as s:
            uses = [x for x in usage.ai(s, 1)["uses"] if x["kind"] == kind]
        return {k: sum(x[k] for x in uses) for k in ai_usage._AI if k != "seconds"}

    def added(kind, *answers, status=200):
        before = used(kind)
        endpoint.says(*answers)
        if kind == "search":
            signals(client, drive, YAW, status=status)
        else:
            vehicle(client, drive, "car", status=status)
        return tuple(n - before[k] for k, n in used(kind).items())

    # questions, failed, without a number of tokens, tokens of the questions, of the answers
    assert added("search", {"answers": []}) == (1, 0, 0, 1234, 56)
    assert added("vehicle", {"found": []}) == (1, 0, 0, 1234, 56)
    # It was asked again without the schema, but this is still one question.
    assert added("search", 400, {"answers": []}) == (1, 0, 0, 1234, 56)
    # An answer that is of no use has cost something too.
    assert added("search", "I do not know", status=502) == (1, 1, 0, 1234, 56)
    assert added("search", 401, status=502) == (1, 1, 0, 0, 0)
    post = ai._post
    for wrong in ({}, None, {"prompt_tokens": 1}, {"prompt_tokens": -1, "completion_tokens": 5},
                  {"prompt_tokens": 10**30, "completion_tokens": 5}):  # fmt: skip
        monkeypatch.setattr(
            ai, "_post", lambda *a, x=wrong: json.dumps(json.loads(post(*a)) | {"usage": x})
        )
        assert added("search", {"answers": []}) == (1, 0, 1, 0, 0), wrong


def test_an_answer_counts_more_than_its_number(client, drive, endpoint, monkeypatch, caplog):
    def broken(*_args, **_numbers):
        raise OperationalError("insert", {}, Exception("the disk is full"))

    monkeypatch.setattr(ai_usage, "count_ai", broken)
    endpoint.says(lambda: same(endpoint.line("PsiPunkt")))
    assert signals(client, drive, YAW)["suggestions"][0]
    assert "was not counted" in caplog.text


def test_the_check_of_the_settings(endpoint, monkeypatch, capsys):
    counted = []
    monkeypatch.setattr(ai_usage, "count_ai", lambda *a, **k: counted.append(a))
    monkeypatch.setattr(get_settings(), "ai_api_key", SecretStr("very-secret"))
    endpoint.says(*[lambda: same(endpoint.line("PsiPunkt"))] * 2)
    assert check_ai.main() == 0
    said = capsys.readouterr().out
    assert said.count("the answer is right") == 2 and "11 characters" in said
    assert "very-secret" not in said and not counted
    assert len(endpoint.question()) > 0.9 * get_settings().ai_list_chars > len(endpoint.question(0))
    endpoint.says(same(), 401)
    assert check_ai.main() == 1
    said = capsys.readouterr().out
    assert "is WRONG" in said and "FAILED: The AI refused the key" in said
    # A model that thinks can use up all of its tokens before it says anything.
    nothing = {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}
    with monkeypatch.context() as m:
        m.setattr(ai, "_post", lambda *_: json.dumps(nothing).encode())
        assert check_ai.main() == 1
    assert "AI_MAX_TOKENS higher" in capsys.readouterr().out
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    monkeypatch.setattr(get_settings(), "ai_model", "")
    assert check_ai.main() == 1


def described(client, mid, text, where="", status=200):
    r = client.post(f"{API}/measurements/{mid}/ai/find", json={"text": text, "where": where})
    assert r.status_code == status, r.text
    return r.json()


def test_a_signal_that_the_user_describes(client, drive, endpoint):
    text = "wie schnell dreht sich das Auto?"
    endpoint.says(
        lambda: {
            "found": [
                endpoint.line("PsiPunkt") | {"n": "", "why": "Drehrate"},
                endpoint.line("PsiPunkt") | {"n": "", "why": "again"},
                {"signal": "MadeUp", "number": 999, "n": "", "why": ""},
                endpoint.line("Z{n}_lx") | {"n": "3", "why": "of the third one"},
                endpoint.line("Z{n}_ly") | {"n": "", "why": "which one is not said"},
            ]
        }
    )
    r = described(client, drive, text)
    assert text in endpoint.question()
    assert [(x["name"], x["alike"]) for x in r["found"]] == [
        ("PsiPunkt", 1), ("Z03_lx", len(TARGETS)), (f"Z{min(TARGETS):02}_ly", len(TARGETS)),
    ]  # fmt: skip
    first = r["found"][0]
    assert first["why"] == "Drehrate" and first["unit"] == "deg/s" and first["group"] == "FZ_01"
    assert first["id"] == signals_by_name(client, drive)["FZ_01", "PsiPunkt"]["id"]
    assert r["listed"] == r["of"] == 5 + 3 * len(TARGETS)


def test_a_description_and_its_limits(client, drive, endpoint, monkeypatch, caplog):
    caplog.set_level("INFO")
    names = ("PsiPunkt", "KBI_angez", "tmot", "Z{n}_lx", "Z{n}_ly", "Z{n}_Kl")
    endpoint.says(lambda: {"found": [endpoint.line(x) | {"n": "", "why": ""} for x in names]})
    assert len(described(client, drive, "everything")["found"]) == 5
    asked = len(endpoint.asked)
    nothing = {"found": [], "listed": 0, "of": 0}
    assert described(client, drive, "speed", where="Nothing") == nothing
    assert described(client, drive, "   ")["found"] == []
    assert len(endpoint.asked) == asked
    described(client, drive, "", status=422)
    described(client, drive, "x" * 501, status=422)
    # Of a large recording only what could be meant. The AI says how the names could look.
    monkeypatch.setattr(ai_signals, "MOST_LOADED", 3)
    endpoint.says(parts(["psi", "gier"]), {"found": []})
    r = described(client, drive, "secret words: the car turns", where="-Ziel*")
    assert "secret words" in endpoint.question(-2) and "PsiPunkt" in endpoint.question()
    assert r["listed"] <= r["of"] == 5
    assert "secret" not in caplog.text
    with session_scope() as s:
        assert "find" in {x["kind"] for x in usage.ai(s, 1)["uses"]}


def test_what_an_mf4_file_says_is_there_before_a_signal_is_opened(client, tmp_path, endpoint):
    t, v = np.arange(4.0), np.arange(4, dtype="u1") % 2
    states = {"val_0": 0, "text_0": b"Low beam off", "val_1": 1, "text_1": b"Low beam on"}
    about = "<CNcomment><TX>Wheel speed front left</TX></CNcomment>"
    mdf = MDF(version="4.10")
    mdf.append(
        [
            MdfSignal(v, t, name="xK_a", conversion=states),
            MdfSignal(v, t, name="xK_b", unit="km/h", comment=about),
        ]
    )
    path = mdf.save(tmp_path / "about.mf4")
    mdf.close()
    mid = upload_ready(client, path)["id"]
    endpoint.says({"found": []})
    vehicle(client, mid, "car")
    asked = endpoint.question()
    assert "0=Low beam off, 1=Low beam on" in asked
    assert "|Wheel speed front left" in asked and "CNcomment" not in asked


def test_the_source_of_a_signal_limits_what_the_ai_sees(client, tmp_path, endpoint):
    t = np.arange(4.0)
    mdf = MDF(version="4.10")
    ecus = [("xK_a", "ACC_ECU"), ("xK_b", "Brake_ECU"), ("xK_c", "Brake_ECU")]
    mdf.append([MdfSignal(t, t, name=n, source=Source(x, "XCP", "", 1, 2)) for n, x in ecus])
    path = mdf.save(tmp_path / "sources.mf4")
    mdf.close()
    mid = upload_ready(client, path)["id"]
    origins = {x["origin"] for x in signals_by_name(client, mid).values()}
    assert origins == {"ACC_ECU · XCP", "Brake_ECU · XCP"}

    def seen(where):
        endpoint.says({"found": []})
        r = vehicle(client, mid, "car", where=where)
        return r["of"], {x for x, _ in ecus if x in endpoint.question()}

    assert seen("") == (3, {"xK_a", "xK_b", "xK_c"})
    assert "ACC_ECU · XCP" in endpoint.question()
    assert seen("ACC_ECU") == (1, {"xK_a"})
    assert seen("-Brake*") == (1, {"xK_a"})
    assert seen("XCP, -ACC*") == (2, {"xK_b", "xK_c"})


def test_states_with_the_same_text_are_told_once():
    x = row(1, "S")
    x.value_table = {"0": "Off", "1": "On", **{str(i): "Reserved" for i in range(2, 256)}}
    assert ai_signals._states_told(x) == "0=Off, 1=On, 2 to 255=Reserved"
    assert ai_signals._states_told(x, "Reserved").startswith("2 to 255=Reserved, 0=Off")
