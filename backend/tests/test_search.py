"""The same search in recordings of cars whose signals have other names and units."""

import can
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, signals_by_name, upload_ready, wait_for
from sqlalchemy import delete
from test_auth import entra, sign_in  # noqa: F401

from app.api.v1 import search as search_api
from app.core.db import session_scope
from app.domain.models import DatabaseChoice, SignalLink
from app.processing.names import same_state, similarity
from app.processing.units import convert
from app.query import hits
from app.query.events import Condition, find

CAR_A = """VERSION ""
BU_: ECU
BO_ 512 VehicleMotion: 8 ECU
 SG_ VehicleSpeed : 0|16@1+ (0.01,0) [0|655] "km/h" ECU
 SG_ BrakeActive : 16|2@1+ (1,0) [0|3] "" ECU
 SG_ CoolantTemp : 24|16@1+ (0.01,0) [0|600] "degC" ECU
 SG_ Gear : 40|8@1+ (1,0) [0|8] "" ECU

VAL_ 512 BrakeActive 0 "Released" 1 "Pressed" ;
"""
CAR_B = """VERSION ""
BU_: ECU
BO_ 801 Motion_Stat: 8 ECU
 SG_ VehSpd : 0|16@1+ (0.01,0) [0|655] "mph" ECU
 SG_ Bremse_St : 16|2@1+ (1,0) [0|3] "" ECU
 SG_ T_Kuehlmittel : 24|16@1+ (0.01,0) [0|600] "degF" ECU
 SG_ EngineSpeed : 40|8@1+ (1,0) [0|8] "rpm" ECU

VAL_ 801 Bremse_St 1 "Nicht betaetigt" 2 "Betaetigt" ;
"""
SPEED = {"name": "VehicleSpeed", "group": "VehicleMotion", "source": "CAN 1", "unit": "km/h"}
BRAKE = {
    "name": "BrakeActive", "group": "VehicleMotion", "source": "CAN 1", "states": {"Pressed": 1},
}  # fmt: skip
COOLANT = {"name": "CoolantTemp", "group": "VehicleMotion", "source": "CAN 1", "unit": "degC"}


def write_car(path, car):
    """100 km/h from 4 s to 6 s, else 60. Braking from 5 s to 5.5 s and from 8 s to 8.2 s."""
    with can.Logger(path) as writer:
        for i in range(1000):
            speed = 100 if 400 <= i < 600 else 60
            braking = 500 <= i < 550 or 800 <= i < 820
            degrees = 90 + i / 100
            if car == "b":
                speed, degrees = speed / 1.609344, degrees * 9 / 5 + 32
            data = round(speed * 100).to_bytes(2, "little")
            data += bytes([braking + (car == "b")]) + round(degrees * 100).to_bytes(2, "little")
            data = data.ljust(8, b"\3")
            can_id = 512 if car == "a" else 801
            writer(can.Message(1000 + i / 100, can_id, False, data=data, channel=0))


def record(client, folder, name, car, dbc=True):
    write_car(folder / name, car)
    mid = upload_ready(client, folder / name)["id"]
    if dbc:
        content = (CAR_A if car == "a" else CAR_B).encode()
        r = client.post(f"{API}/databases", files={"file": (f"{car}.dbc", content)})
        body = {"database_id": r.json()["id"], "can_channel": 1}
        r = client.post(f"{API}/measurements/{mid}/databases", json=body)
        assert r.status_code == 201, r.text
    return mid


@pytest.fixture(scope="module")
def cars(client, tmp_path_factory):
    with session_scope() as s:
        s.execute(delete(DatabaseChoice))
    folder = tmp_path_factory.mktemp("cars")
    return {car: record(client, folder, f"car_{car}.blf", car) for car in "ab"}


@pytest.fixture(autouse=True)
def nothing_said(client):
    with session_scope() as s:
        s.execute(delete(SignalLink))


def ask(client, mid, what, status=200, **body):
    def ready():
        r = client.post(f"{API}/measurements/{mid}/{what}", json=body)
        if r.status_code == 202:
            assert r.json() == {"status": "pending"}
            return None
        assert r.status_code == status, r.text
        return r.json()

    return wait_for(ready)


def match(client, mid, *signals):
    return ask(client, mid, "match", signals=list(signals))["signals"]


def link(client, wanted, other, status=200, **states):
    body = {
        "name": wanted["name"], "group": wanted["group"], "states": states,
        "other_name": other["name"], "other_group": other["group"],
        "other_source": other.get("source", ""),
    }  # fmt: skip
    r = client.put(f"{API}/signal-links", json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_units():
    factor, offset = convert("mph", "km/h")
    assert 50 * factor + offset == pytest.approx(80.4672)
    factor, offset = convert("°F", "degC")
    assert 212 * factor + offset == pytest.approx(100)
    factor, offset = convert("K", "°C")
    assert 0 * factor + offset == pytest.approx(-273.15)
    assert convert("m/s²", "m/s^2") == (1, 0) and convert("KM/H", "km/h") == (1, 0)
    assert convert("", "") == (1, 0) and convert("counts", "counts") == (1, 0)
    assert convert("km/h", "rpm") is None and convert("", "km/h") is None
    # A thousandth of a volt and a million volts must not be mixed up.
    assert convert("mV", "V") == (0.001, 0) and convert("MV", "V") == (1e6, 0)
    assert convert("Mv", "V") is None


@pytest.mark.parametrize(
    "wanted, better, worse",
    [
        ("VehicleSpeed", "VehSpd", "EngineSpeed"),
        ("VehicleSpeed", "v_Fzg", "WheelSpeedFL"),
        ("VehicleSpeed", "Fahrzeuggeschwindigkeit", "Motordrehzahl"),
        ("EngineSpeed", "nMot", "VehSpd"),
        ("BrakeActive", "Bremse_St", "BatteryVoltage"),
        ("SteeringAngle", "StWhl_Ang", "YawRate"),
        ("CoolantTemp", "T_Kuehlmittel", "OilTemp"),
    ],
)
def test_similar_names(wanted, better, worse):
    assert similarity(wanted, better) >= 0.5 > similarity(wanted, worse) - 0.01
    assert similarity(wanted, better) > similarity(wanted, worse)


def test_states_with_the_same_meaning():
    german = {"1": "Nicht betaetigt", "2": "Betaetigt"}
    assert same_state("Pressed", german) == "Betaetigt"
    assert same_state("Released", german) == "Nicht betaetigt"
    assert same_state("Half pressed", german) is None
    assert same_state("Pressed", {"0": "pressed", "1": "Betaetigt"}) is None  # which of them?


def test_measure_in_ranges(tmp_path):
    t = np.arange(10) * 10
    v = pa.array([1, 2, None, 4, 5, float("nan"), 7, 8, 9, 10], pa.float64())
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({"t_ns": t, "v": v}), path, row_group_size=3)  # ranges span parts
    starts, ends = np.array([5, 31, 90]), np.array([25, 61, 91])
    r = hits.measure(path, "v", starts, ends)
    assert (r.low, r.high) == (1, 10) and r.mean == pytest.approx(46 / 8)
    assert r.at.tolist() == [1, 4, 10]  # the last sample before the start counts
    assert r.lows.tolist() == [1, 4, 10] and r.highs.tolist() == [2, 7, 10]
    before = hits.measure(path, "v", np.array([-5]), np.array([-1]))
    assert np.isnan([before.at[0], before.lows[0], before.highs[0]]).all()
    nothing = hits.measure(path, "v", starts[:0], ends[:0])
    assert nothing.high == 10 and not len(nothing.at)


def test_spans_say_when_an_event_is_over(tmp_path):
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({"t_ns": [0, 10, 20, 30], "v": [5.0, 1.0, 6.0, 7.0]}), path)
    found = find([[Condition(path, "v", ">", 4)]], True)
    starts, ends, stops = found.starts, found.ends, found.stops
    assert (starts.tolist(), ends.tolist(), stops.tolist()) == ([0, 20], [10, 30], [10, 31])


def test_same_names_are_found(client, cars):
    speed, brake = match(client, cars["a"], SPEED, BRAKE)
    assert speed["status"] == "found" and speed["how"] == "same"
    assert (speed["signal"]["factor"], speed["signal"]["offset"]) == (1, 0)
    assert brake["signal"]["states"]["Pressed"]["value"] == 1


def test_a_search_in_both_cars(client, cars):
    wanted = (SPEED, BRAKE, COOLANT)
    speed, brake, coolant = match(client, cars["b"], *wanted)
    assert {x["status"] for x in (speed, brake, coolant)} == {"question"}
    best = [x["suggestions"][0] for x in (speed, brake, coolant)]
    assert [x["name"] for x in best] == ["VehSpd", "Bremse_St", "T_Kuehlmittel"]
    assert speed["likely"] and best[1]["states"]["Pressed"]["text"] == "Betaetigt"
    for w, x in zip(wanted, best, strict=True):
        link(client, w, x, **{t: v["text"] for t, v in x["states"].items()})

    found = [x["signal"] for x in match(client, cars["b"], *wanted)]
    assert found[1]["states"]["Pressed"] == {"value": 2, "text": "Betaetigt", "sure": True}

    results = {}
    for car, signals in (
        ("a", [x["signal"] for x in match(client, cars["a"], *wanted)]),
        ("b", found),
    ):
        speed, brake, coolant = signals
        r = ask(
            client, cars[car], "hits",
            conditions=[
                {"signal_id": speed["id"], "operator": ">",
                 "value": (80 - speed["offset"]) / speed["factor"]},
                {"signal_id": brake["id"], "operator": "=",
                 "value": brake["states"]["Pressed"]["value"]},
            ],
            values=[speed["id"], coolant["id"]],
        )  # fmt: skip
        assert r["events"] == [{"start_ns": 5_000_000_000, "end_ns": 5_500_000_000}]
        assert (r["total"], r["total_ns"], r["longest_ns"]) == (1, 500_000_000, 500_000_000)
        numbers = []
        for x, v in zip((speed, coolant), r["values"], strict=True):
            raw = [v["min"], v["max"], v["at"][0], v["lows"][0], v["highs"][0]]
            numbers += [n * x["factor"] + x["offset"] for n in raw]
        results[car] = numbers
    assert results["a"] == pytest.approx([60, 100, 100, 100, 100, 90, 99.99, 95, 95, 95.49])
    assert results["b"] == pytest.approx(results["a"], abs=0.02)


def test_links_work_in_both_directions(client, cars):
    link(client, BRAKE, {"name": "Bremse_St", "group": "Motion_Stat"}, Pressed="Betaetigt")
    back = {"name": "Bremse_St", "group": "Motion_Stat", "states": {"Betaetigt": 2}}
    [found] = match(client, cars["a"], back)
    assert found["status"] == "found" and found["signal"]["name"] == "BrakeActive"
    assert found["signal"]["states"]["Betaetigt"]["value"] == 1


def test_the_same_message_on_two_channels(client, cars, tmp_path):
    """Nothing says which one is meant, so the user is asked, but only once."""
    path = tmp_path / "both.blf"
    with can.Logger(path) as writer:
        for i in range(100):
            for channel in (1, 2):
                writer(can.Message(i / 100, 801, False, data=bytes([1] * 8), channel=channel))
    mid = upload_ready(client, path)["id"]
    known = client.post(f"{API}/databases", files={"file": ("b.dbc", CAR_B.encode())}).json()
    for channel in (2, 3):
        body = {"database_id": known["id"], "can_channel": channel}
        r = client.post(f"{API}/measurements/{mid}/databases", json=body)
        assert r.status_code == 201, r.text
    other = {"name": "VehSpd", "group": "Motion_Stat"}
    link(client, SPEED, other)
    [asked] = match(client, mid, SPEED)
    assert asked["status"] == "question"
    assert [x["source"] for x in asked["suggestions"][:2]] == ["CAN 2", "CAN 3"]
    link(client, SPEED, {**other, "source": "CAN 3"})
    [found] = match(client, mid, SPEED)
    assert found["status"] == "found" and found["signal"]["source"] == "CAN 3"
    assert match(client, cars["b"], SPEED)[0]["signal"]["source"] == "CAN 1"  # the only one


def test_what_is_not_certain_becomes_a_question(client, cars):
    # The same name, but a unit that has nothing to do with it
    odd = {**SPEED, "unit": "degC"}
    [asked] = match(client, cars["a"], odd)
    assert (
        asked["status"] == "question" and "cannot be converted" in asked["suggestions"][0]["note"]
    )
    link(client, odd, {"name": "VehicleSpeed", "group": "VehicleMotion"})
    assert match(client, cars["a"], odd)[0]["status"] == "found"
    # A state that the other signal does not have
    unknown = {**BRAKE, "states": {"Half pressed": 2}}
    [asked] = match(client, cars["a"], unknown)
    assert asked["status"] == "question"
    assert asked["suggestions"][0]["states"]["Half pressed"]["value"] is None
    # No unit on one side is only a note
    [found] = match(client, cars["a"], {**SPEED, "unit": ""})
    assert found["status"] == "found" and "no unit" in found["signal"]["note"]
    # Nothing similar: the user can still choose one
    [asked] = match(client, cars["a"], {"name": "Xyz123", "group": "Other"})
    assert asked["status"] == "question" and asked["suggestions"] == [] and not asked["likely"]


def test_texts_of_a_measurement_file_are_read_first(client, mf4):
    state = {"name": "EngineState", "group": "Engine 10ms", "states": {"Running": 5}}
    [found] = match(client, mf4["id"], state)
    assert found["status"] == "found"
    assert found["signal"]["states"]["Running"]["value"] == 2


def test_limit_and_signals_that_cannot_be_shown(client, cars, mf4):
    signals = signals_by_name(client, cars["a"])
    brake = signals["VehicleMotion", "BrakeActive"]["id"]
    pressed = {"signal_id": brake, "operator": "=", "value": 1}
    r = ask(client, cars["a"], "hits", conditions=[pressed], most=1, values=[brake])
    assert r["total"] == 2 and len(r["events"]) == 1 and len(r["values"][0]["at"]) == 1
    assert r["total_ns"] == 700_000_000  # of all of them
    never = {"signal_id": brake, "operator": "=", "value": 3}
    r = ask(client, cars["a"], "hits", conditions=[never], values=[brake])
    assert (r["total"], r["longest_ns"], r["events"]) == (0, 0, []) and r["values"][0]["max"] == 1
    url = f"{API}/measurements/{cars['a']}/hits"
    assert client.post(url, json={"conditions": [pressed], "most": 0}).status_code == 422
    assert client.post(url, json={"conditions": [pressed], "values": ["x"]}).status_code == 404


def test_recordings_that_cannot_be_searched(client, tmp_path, cars):
    with session_scope() as s:
        s.execute(delete(DatabaseChoice))
    bare = record(client, tmp_path, "bare.blf", "b", dbc=False)
    r = ask(client, bare, "match", 409, signals=[SPEED])
    assert "No DBC file" in r["detail"]
    # As soon as another recording has the DBC file, this one gets it by itself.
    record(client, tmp_path, "later.blf", "b")
    assert match(client, bare, SPEED)[0]["suggestions"][0]["name"] == "VehSpd"


def test_links_and_searches_belong_to_a_user(entra, monkeypatch):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    other = {"name": "Bremse_St", "group": "Motion_Stat"}
    first = link(ann, BRAKE, other, Pressed="Betaetigt")
    again = link(ann, BRAKE, other, Released="Nicht betaetigt")
    assert again["id"] == first["id"]
    assert again["states"] == {"Pressed": "Betaetigt", "Released": "Nicht betaetigt"}
    url = f"{API}/signal-links"
    assert len(ann.get(url).json()) == 1 and bob.get(url).json() == []
    assert bob.delete(f"{url}/{first['id']}").status_code == 404
    assert ann.delete(f"{url}/{first['id']}").status_code == 204 and ann.get(url).json() == []

    url = f"{API}/searches"
    saved = ann.put(url, json={"name": " Braking ", "content": {"version": 1}}).json()
    assert saved["name"] == "Braking" and "content" not in saved
    assert (
        ann.put(url, json={"name": "Braking", "content": {"version": 2}}).json()["id"]
        == (saved["id"])
    )
    assert [x["name"] for x in ann.get(url).json()] == ["Braking"] and bob.get(url).json() == []
    assert ann.get(f"{url}/{saved['id']}").json()["content"] == {"version": 2}
    assert bob.get(f"{url}/{saved['id']}").status_code == 404
    assert bob.delete(f"{url}/{saved['id']}").status_code == 404
    monkeypatch.setattr(search_api, "MOST_BYTES", 10)
    assert ann.put(url, json={"name": "Big", "content": {"version": 3}}).status_code == 413
    assert ann.put(url, json={"name": " ", "content": {}}).status_code == 400
    assert ann.delete(f"{url}/{saved['id']}").status_code == 204 and ann.get(url).json() == []


def test_recordings_of_others_stay_closed(entra, cars):  # noqa: F811
    bob = sign_in("Bob")
    for what, body in (("match", {"signals": [SPEED]}), ("hits", {"conditions": [
        {"signal_id": "x", "operator": ">", "value": 1}]})):  # fmt: skip
        assert bob.post(f"{API}/measurements/{cars['a']}/{what}", json=body).status_code == 404
