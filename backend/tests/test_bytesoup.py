"""ByteSoup files, with a stand-in for the internal reader, see fake_wheel/bytesoup_reader.py."""

import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from conftest import API, query, signals_by_name, upload, upload_ready, wait_for

from app.core.config import get_settings
from app.parsers import bytesoup
from app.parsers.bytesoup import ByteSoupReader

START = 1_735_107_018_100_000_001  # a float would lose the last digits
STATE, IMU, LOG = "/Telemetry/VehicleState", "/Sensors/ImuData", "Logging.Recorder"


@pytest.fixture(autouse=True)
def reader(monkeypatch):
    monkeypatch.syspath_prepend(Path(__file__).parent / "fake_wheel")
    monkeypatch.delitem(sys.modules, "bytesoup_reader", raising=False)
    yield
    sys.modules.pop("bytesoup_reader", None)


def state(i):
    return {
        "frameId": 2**63 - 5 + i,  # a uint64 that becomes too large for an int64
        "speed": 65.5 + i,
        "isValid": i % 2 == 0,
        "position": {"lat": 52.520008, "lon": 13.404954 + i},
        "sensors": [i, 2, 3, 4],
        "next": None,
        "image": [0] * 100,
    }


def content(count=10, start=START, **more):
    samples = [[STATE, start + i * 20_000_001, state(i)] for i in range(count)]
    samples += [[IMU, start + 5 + i * 10_000_000, {"ax": -i}] for i in range(count)]
    samples.append([LOG, start - 10**9, {"level": 1}])
    samples[2], samples[1] = samples[1], samples[2]  # not in the order of time
    file = {"interfaces": [STATE, IMU, "/Silent"], "hidden": [LOG], "samples": samples, **more}
    return json.dumps(file).encode()


@pytest.fixture
def recording(tmp_path):
    def write(name="drive.bs", **more):
        path = tmp_path / name
        path.write_bytes(content(**more))
        return path

    return write


def failed(client, path):
    mid, r = upload(client, path)
    assert r.status_code == 202, r.text

    def done():
        m = client.get(f"{API}/measurements/{mid}").json()
        return m["error"] if m["status"] == "FAILED" else None

    return wait_for(done)


@pytest.mark.parametrize("name", ["drive.bs", "drive.BYTESOUP"])
def test_signals_of_a_recording(client, recording, name):
    m = upload_ready(client, recording(name))
    assert m["start_time_ns"] == str(START) and m["duration_ns"] == 9 * 20_000_001
    assert m["warnings"] == [
        "Arrays with more than 64 values, such as pictures, are not shown: "
        "/Telemetry/VehicleState.image."
    ]
    signals = signals_by_name(client, m["id"])
    names = ["frameId", "speed", "isValid", "position.lat", "position.lon"]
    names += [f"sensors[{i}]" for i in range(4)]
    assert set(signals) == {(STATE, x) for x in names} | {(IMU, "ax")}

    chosen = [(STATE, "speed"), (STATE, "isValid"), (STATE, "sensors[0]"), (IMU, "ax")]
    result = query(client, m["id"], [signals[x]["id"] for x in chosen])["signals"]
    speed, valid, sensor, ax = result
    assert speed["t_ns"] == [i * 20_000_001 for i in range(10)]
    assert speed["values"] == [65.5 + i for i in range(10)] and not speed["discrete"]
    assert valid["values"] == [1, 0] * 5 and valid["discrete"]
    assert sensor["values"] == list(range(10)) and sensor["discrete"]
    assert ax["t_ns"][0] == 5 and ax["values"] == [-i for i in range(10)]


def test_small_batches_give_the_same(recording, monkeypatch):
    soup = ByteSoupReader(recording())
    channels, duration = [(0, "frameId"), (1, "speed"), (2, "isValid")], 9 * 20_000_001

    def read(budget):
        found = {}
        for t_ns, converted in soup.read(
            STATE, channels, 10, START, duration, budget, lambda _: None
        ):
            np.testing.assert_array_equal(t_ns, np.arange(10) * 20_000_001)
            found |= {c.index: (c.values.type, c.values.to_pylist()) for c in converted}
        return found

    whole = read(10**9)
    assert whole[0][1] == [2**63 - 5 + i for i in range(10)] and str(whole[0][0]) == "uint64"
    monkeypatch.setattr(bytesoup, "ROWS", 3)
    assert read(1) == whole


def test_a_clock_without_a_date(client, recording):
    m = upload_ready(client, recording(start=5_000_000_000))
    assert m["start_time_ns"] is None
    x = signals_by_name(client, m["id"])[STATE, "speed"]
    assert query(client, m["id"], [x["id"]])["signals"][0]["t_ns"][0] == 0


@pytest.mark.parametrize("start", [START, 6_266 * 10**9])  # with and without a date
def test_a_few_samples_with_a_time_far_away(client, recording, start):
    """They made a recording of seconds hours long, so that the curves could not be found."""
    late = start + 10**13
    samples = [[STATE, 0, {"speed": -1}], [IMU, 12_000_000, {"ax": 0.5}]]
    samples += [[STATE, start + i * 10**8, {"speed": i}] for i in range(50)]
    samples += [[IMU, late, {"ax": 1.5}], [IMU, 2**64 - 1, {"ax": 2.5}]]
    m = upload_ready(client, recording(samples=samples))
    assert m["duration_ns"] == 49 * 10**8
    assert m["start_time_ns"] == (str(START) if start == START else None)
    assert m["warnings"] == [
        "4 samples have times far away from all others, for example of a clock that was not set. "
        "Shown at the start or end of the recording: /Sensors/ImuData, /Telemetry/VehicleState."
    ]
    signals = signals_by_name(client, m["id"])
    ids = [signals[x]["id"] for x in [(STATE, "speed"), (IMU, "ax")]]
    speed, ax = query(client, m["id"], ids)["signals"]
    assert speed["samples"] == 51 and speed["t_ns"][-1] == 49 * 10**8 and speed["values"][-1] == 49
    assert ax["t_ns"] == [0, 49 * 10**8, 49 * 10**8] and ax["values"] == [0.5, 1.5, 2.5]


def test_two_clocks_are_not_changed_but_said(client, recording):
    samples = [[STATE, i * 10**8, {"speed": i}] for i in range(20)]
    samples += [[IMU, 6_266 * 10**9 + i * 10**8, {"ax": i}] for i in range(20)]
    m = upload_ready(client, recording(samples=samples))
    assert m["duration_ns"] == 6_266 * 10**9 + 19 * 10**8
    signals = signals_by_name(client, m["id"])
    ids = [signals[x]["id"] for x in [(STATE, "speed"), (IMU, "ax")]]
    body = {"signal_ids": ids, "start_ns": 10**12, "end_ns": 2 * 10**12}  # where nothing is
    query(client, m["id"], ids)  # waits until they are read
    answer = client.post(f"{API}/measurements/{m['id']}/signals/query", json=body).json()
    assert [(x["samples"], x["first_ns"], x["last_ns"]) for x in answer["signals"]] == [
        (0, 0, 19 * 10**8),
        (0, 6_266 * 10**9, m["duration_ns"]),
    ]
    assert "Nothing was recorded between 1.9 s and 6,266.0 s." in m["warnings"][0]


def test_where_a_recording_begins():
    second = 10**9
    steady = np.arange(100) * second
    assert bytesoup.span(steady) == (0, 99 * second)
    assert bytesoup.span(np.array([5])) == (5, 5)
    pause = np.r_[steady, 500 * second]  # not far compared with the recording
    assert bytesoup.span(pause) == (0, 500 * second)
    several = np.r_[0, 5_000 * second, steady + 9_000 * second]
    assert bytesoup.span(several) == (9_000 * second, 9_099 * second)


def test_recordings_from_before_that_keep_their_start(recording):
    samples = [[IMU, 0, {"ax": 0}]] + [[STATE, 10**13 + i, {"speed": i}] for i in range(20)]
    soup = ByteSoupReader(recording(samples=samples))
    assert soup.first_ns(10**13 + 19, lambda _: None) == 0
    assert soup.first_ns(19, lambda _: None) == 10**13


def test_a_file_that_is_cut_off_shows_what_is_there(client, recording):
    m = upload_ready(client, recording(cut=True))
    assert "cut off after sample 20." in m["warnings"][0]
    x = signals_by_name(client, m["id"])[IMU, "ax"]
    assert query(client, m["id"], [x["id"]])["signals"][0]["samples"] == 10


def test_an_interface_that_cannot_be_read_does_not_hide_the_others(client, recording):
    samples = [["/Odd", START, "unreadable"], [IMU, START + 1, {"ax": 1}]]
    m = upload_ready(client, recording(interfaces=["/Odd", IMU], samples=samples))
    assert m["warnings"] == ["These interfaces cannot be read: /Odd."]
    assert set(signals_by_name(client, m["id"])) == {(IMU, "ax")}


def test_files_that_cannot_be_used(client, recording, tmp_path):
    assert "ClassInfo is missing" in failed(client, recording(no_class_info=True))
    assert "No samples" in failed(client, recording(samples=[]))
    assert "No samples" in failed(client, recording(interfaces=[]))
    other = tmp_path / "other.bs"
    other.write_bytes(b"\0" * 1000)
    assert "damaged or incomplete" in failed(client, other)


def test_without_the_package_files_are_refused_before_the_upload(client, recording, monkeypatch):
    monkeypatch.setattr(bytesoup, "available", lambda: False)
    body = {"filename": "drive.bs", "size_bytes": 10}
    r = client.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 400 and "bytesoup_reader is not installed" in r.json()["detail"]
    assert zipped(client, content()) == (
        "1 of 1 files could not be used: a.bs (bytesoup_reader is not installed on this server)."
    )


def zipped(client, data):
    """The error of a ZIP with this file, or None when it was unpacked."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("a.bs", data)
    mid, _ = upload(client, None, "soup.zip", packed.getvalue())

    def done():
        r = client.get(f"{API}/measurements/{mid}")
        if r.status_code == 404:
            return "", None
        return ("", r.json()["error"]) if r.json()["status"] == "FAILED" else None

    return wait_for(done)[1]


def test_in_a_zip(client):
    assert zipped(client, content(count=3)) is None
    found = client.get(f"{API}/measurements").json()
    m = next(x for x in found if x["archive_path"] == "soup.zip/a.bs")
    assert m["format"] == "bs"


def nested(name, depth, value):
    for _ in range(depth):
        value = {name: value}
    return value


def test_long_names_of_nested_types(client, recording):
    """A tuple in C++ holds the rest of itself: m_rest.m_rest.m_rest"""
    long = "m_" + "x" * 300
    interface = "/Planner/" + "i" * 300
    data = {
        "tuple": nested("m_rest", 100, {"m_first": 1.5, "m_second": 2}),
        "other": nested("m_rest", 99, {"m_first": 3.5}),
        "twice": nested("m_value", 2, 4),
        long: {long: {"a": 5, "b": 6}},
    }
    samples = [[interface, START + i, data] for i in range(3)]
    m = upload_ready(client, recording(interfaces=[interface], samples=samples))
    groups = client.get(f"{API}/measurements/{m['id']}/channels").json()
    assert len(groups) == 1 and len(groups[0]["name"]) == 255
    signals = {x["name"]: x for x in groups[0]["signals"]}
    first, second, other, twice, a, b = signals
    assert first == "tuple.m_rest×100.m_first" and second == "tuple.m_rest×100.m_second"
    assert other == "other.m_rest×99.m_first" and twice == "twice.m_value.m_value"
    assert len(a) == len(b) == 512 and a.endswith(".a") and b.endswith(".b")
    assert signals[a]["comment"] == f"{long}.{long}.a" and not signals[twice]["comment"]
    result = query(client, m["id"], [x["id"] for x in signals.values()])["signals"]
    assert [x["values"][0] for x in result] == [1.5, 2, 3.5, 4, 5, 6]


def test_recordings_with_the_full_names_of_the_first_version(recording):
    path = recording(samples=[[STATE, START, nested("m_rest", 5, 7)]])
    full = ".".join(["m_rest"] * 5)
    soup = ByteSoupReader(path)
    for name in (full, "m_rest×5"):
        ((_, (x,)),) = soup.read(STATE, [(0, name)], 1, START, 0, 10**9, lambda _: None)
        assert x.values.to_pylist() == [7]
    with pytest.raises(ValueError, match="not in this file"):
        list(soup.read(STATE, [(0, "gone")], 1, START, 0, 10**9, lambda _: None))


def test_many_channels_stay_within_the_budget(client, recording, monkeypatch):
    monkeypatch.setattr(get_settings(), "convert_batch_bytes", 10 * 16 * 2)  # two signals
    m = upload_ready(client, recording())
    signals = signals_by_name(client, m["id"])
    ids = [x["id"] for (group, _), x in signals.items() if group == STATE]
    assert {x["samples"] for x in query(client, m["id"], ids)["signals"]} == {10}
