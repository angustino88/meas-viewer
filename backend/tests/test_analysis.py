import csv
import io

import numpy as np
import pytest
from asammdf import MDF
from conftest import API, query, signals_by_name, upload_ready, wait_for
from test_auth import entra, sign_in  # noqa: F401

from app.query import export


@pytest.fixture(scope="module")
def drive(client, samples):
    """An own copy, because these tests change the recording."""
    m = upload_ready(client, samples / "sample.mf4")
    return m["id"], signals_by_name(client, m["id"])


def create(client, mid, name, formula, status=201, unit="", **inputs):
    body = {"name": name, "unit": unit, "formula": formula, "inputs": inputs}
    r = client.post(f"{API}/measurements/{mid}/computed", json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_computed_signal_works_like_a_recorded_one(client, drive):
    mid, signals = drive
    speed, torque = (signals["Engine 10ms", n]["id"] for n in ("EngineSpeed", "EngineTorque"))
    # The inputs were never read before: they are converted first, without another request.
    power = create(client, mid, "Power", "n * M / 9549", unit="kW", n=speed, M=torque)
    result = query(client, mid, [power["id"], speed, torque], max_points=4000)["signals"]
    p, n, m = (np.array(x["values"], "float64") for x in result)
    np.testing.assert_allclose(p, n * m / 9549)

    group = next(
        g
        for g in client.get(f"{API}/measurements/{mid}/channels").json()
        if g["kind"] == "computed"
    )
    assert group["signals"][0]["formula"] == "n * M / 9549" and group["sample_count"] == 2000
    body = {"signal_ids": [power["id"]], "start_ns": 0, "end_ns": 10**11}
    stats = client.post(f"{API}/measurements/{mid}/statistics", json=body).json()["signals"][0]
    assert stats["max"] == pytest.approx(p.max())


def test_the_range_of_a_counter_comes_from_the_dbc(client, samples):
    # In an own workspace, because one remembers the DBC file that other tests have attached.
    own = client.post(f"{API}/workspaces", json={"name": "Counters"}).json()["id"]
    m = upload_ready(client, samples / "sample.asc", own)
    url = f"{API}/measurements/{m['id']}"

    def attach(text):
        to = f"{API}/databases?workspace={own}"
        db = client.post(to, files={"file": ("x.dbc", text.encode())}).json()["id"]
        r = client.post(f"{url}/databases", json={"database_id": db, "can_channel": 1})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def limits(name):
        i = next(x["id"] for (_, n), x in signals_by_name(client, m["id"]).items() if n == name)

        def ask():
            r = client.get(f"{url}/signals/{i}/counter")
            return r.status_code == 200 and r.json()

        r = wait_for(ask)
        return r["low"], r["high"]

    text = (samples / "sample.dbc").read_text()
    first = attach(text)
    assert limits("AliveCounter") == (0, 14) and limits("BatteryCounter") == (0, 255)
    assert limits("Angle") == (None, None)  # it has a sign
    # The DBC only gives the size of the field.
    client.delete(f"{url}/databases/{first}")
    line = "8|4@1+ (1,0) [0|14]"
    assert line in text
    attach(text.replace(line, "8|4@1+ (1,0) [0|15]"))
    assert limits("AliveCounter") == (0, 14)


def test_a_recording_without_a_dbc_has_no_counter_range(client, drive):
    mid, signals = drive
    i = signals["Engine 10ms", "EngineSpeed"]["id"]
    r = client.get(f"{API}/measurements/{mid}/signals/{i}/counter").json()
    assert r == {"status": "ready", "low": None, "high": None}


def test_computed_signals_build_on_each_other(client, drive):
    mid, signals = drive
    speed = signals["Chassis 10ms", "VehicleSpeed"]["id"]
    ms = create(client, mid, "Speed_ms", "v / 3.6", unit="m/s", v=speed)["id"]
    fast = create(client, mid, "Fast", "v > 10", v=ms)
    assert fast["discrete"]
    values = query(client, mid, [fast["id"]], max_points=4000)["signals"][0]["values"]
    assert {v for v in values if v is not None} <= {0, 1}

    url = f"{API}/measurements/{mid}/computed"
    # A change reaches everything that depends on it.
    body = {"name": "Speed_ms", "unit": "m/s", "formula": "v * 0 + 99", "inputs": {"v": speed}}
    assert client.put(f"{url}/{ms}", json=body).status_code == 200
    values = query(client, mid, [fast["id"]], max_points=4000)["signals"][0]["values"]
    assert {v for v in values if v is not None} == {1}

    circle = {"name": "Speed_ms", "formula": "v + 1", "inputs": {"v": fast["id"]}}
    r = client.put(f"{url}/{ms}", json=circle)
    assert r.status_code == 400 and "itself" in r.json()["detail"]
    r = client.delete(f"{url}/{ms}")
    assert r.status_code == 409 and "used by Fast" in r.json()["detail"]
    assert client.delete(f"{url}/{fast['id']}").status_code == 204
    # Its values can be there a moment before its calculation is marked as finished.
    wait_for(lambda: client.delete(f"{url}/{ms}").status_code == 204)


def test_computed_signal_errors(client, drive):
    mid, signals = drive
    speed = signals["Engine 10ms", "EngineSpeed"]["id"]
    assert "not complete" in create(client, mid, "A", "n +", 400, n=speed)["detail"]
    assert "no signal m" in create(client, mid, "A", "n + m", 400, n=speed)["detail"]
    assert "not in this" in create(client, mid, "A", "n", 404, n="0" * 32)["detail"]
    create(client, mid, "Same", "n", n=speed)
    create(client, mid, "Same", "n", 409, n=speed)


def test_a_failed_calculation_says_why_and_can_be_retried(client, drive, monkeypatch):
    from app.processing import compute

    mid, signals = drive
    speed = signals["Engine 10ms", "EngineSpeed"]["id"]
    query(client, mid, [speed])
    monkeypatch.setattr(compute, "MAX_SAMPLES", 10)
    x = create(client, mid, "TooLong", "n * 2", n=speed)
    with pytest.raises(AssertionError, match="more than"):
        query(client, mid, [x["id"]])
    monkeypatch.undo()
    groups = client.get(f"{API}/measurements/{mid}/channels").json()
    group = next(g["id"] for g in groups if g["name"] == "TooLong")
    assert client.post(f"{API}/measurements/{mid}/groups/{group}/retry").status_code == 202
    assert query(client, mid, [x["id"]])["signals"][0]["samples"] == 2000


def test_only_the_owner_changes_computed_signals(entra, samples):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    m = upload_ready(ann, samples / "sample.mf4")
    speed = signals_by_name(ann, m["id"])["Engine 10ms", "EngineSpeed"]["id"]
    x = create(ann, m["id"], "Double", "n * 2", n=speed)
    ann.patch(f"{API}/measurements/{m['id']}", json={"shared": True})
    create(bob, m["id"], "Mine", "n", 403, n=speed)
    assert bob.delete(f"{API}/measurements/{m['id']}/computed/{x['id']}").status_code == 403
    assert query(bob, m["id"], [x["id"]])["signals"][0]["samples"] == 2000
    ann.patch(f"{API}/measurements/{m['id']}", json={"shared": False})


def export_file(client, mid, status=200, **body):
    r = client.post(f"{API}/measurements/{mid}/export", json=body)
    assert r.status_code == status, r.text
    return r


def test_csv_has_every_sample_with_exact_times(client, drive):
    mid, signals = drive
    ids = [signals[n]["id"] for n in (("Engine 10ms", "EngineSpeed"), ("Slow 1s", "CoolantTemp"))]
    query(client, mid, ids)
    r = export_file(
        client, mid, signal_ids=ids, start_ns=10**9, end_ns=2 * 10**9 + 1000, format="csv"
    )
    assert "sample_export.csv" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["Time [s]", "EngineSpeed [rpm]", "CoolantTemp [degC]"]
    assert all(len(row[0].split(".")[1]) == 9 for row in rows[1:])
    assert sum(bool(row[1]) for row in rows[1:]) == 101
    assert 1 <= sum(bool(row[2]) for row in rows[1:]) <= 2  # empty where there is no sample


def test_csv_times_are_plain_numbers(client, drive):
    mid, ids = drive
    body = {"signal_ids": [next(iter(ids.values()))["id"]], "start_ns": 0, "end_ns": 2000}
    r = export_file(client, mid, format="csv", raster_ns=1000, **body)
    times = [x.split(",")[0] for x in r.text.splitlines()[1:]]
    assert times == ["0.000000000", "0.000001000", "0.000002000"]


def test_csv_with_a_raster_holds_the_last_sample(client, drive):
    mid, signals = drive
    ids = [signals["Slow 1s", "CoolantTemp"]["id"]]
    query(client, mid, ids)
    body = {"signal_ids": ids, "start_ns": 2_500_000_000, "end_ns": 3_400_000_000}
    r = export_file(client, mid, format="csv", raster_ns=100_000_000, **body)
    rows = list(csv.reader(io.StringIO(r.text)))[1:]
    # Also before its first and after its last sample in this range.
    assert len(rows) == 10 and all(row[1] for row in rows)


def test_mf4_export_can_be_read_again(client, drive, tmp_path):
    mid, signals = drive
    names = [("Engine 10ms", "EngineSpeed"), ("Engine 10ms", "EngineState")]
    ids = [signals[n]["id"] for n in names]
    original = query(client, mid, ids, max_points=4000)["signals"][0]
    r = export_file(client, mid, signal_ids=ids, start_ns=0, end_ns=10**11, format="mf4")
    path = tmp_path / "x.mf4"
    path.write_bytes(r.content)
    with MDF(path) as mdf:
        speed, state = mdf.get("EngineSpeed"), mdf.get("EngineState")
        np.testing.assert_allclose(speed.samples, original["values"])
        np.testing.assert_array_equal(np.rint(speed.timestamps * 1e9), original["t_ns"])
        assert speed.unit == "rpm" and state.samples[-1] in (b"Running", "Running")
        source = client.get(f"{API}/measurements/{mid}").json()["start_time_ns"]
        assert int(mdf.start_time.timestamp()) == int(source) // 10**9


def test_exports_are_limited(client, drive, monkeypatch):
    mid, signals = drive
    ids = [signals["Engine 10ms", "EngineSpeed"]["id"]]
    query(client, mid, ids)
    monkeypatch.setattr(export, "MAX_VALUES", 100)
    for extra in ({"format": "csv"}, {"format": "csv", "raster_ns": 1000}, {"format": "mf4"}):
        r = export_file(client, mid, 413, signal_ids=ids, start_ns=0, end_ns=10**11, **extra)
        assert "shorter time" in r.json()["detail"]


def test_xy_pairs_signals_of_different_rates(client, drive):
    mid, signals = drive
    x, y = signals["Slow 1s", "CoolantTemp"]["id"], signals["Engine 10ms", "EngineSpeed"]["id"]
    query(client, mid, [x, y])
    body = {"x_id": x, "y_id": y, "start_ns": 0, "end_ns": 10**11}
    url = f"{API}/measurements/{mid}/signals/xy"
    r = client.post(url, json=body).json()
    assert r["status"] == "ready" and 0 < len(r["x"]) == len(r["y"]) == len(r["t_ns"])
    assert r["t_ns"] == sorted(r["t_ns"]) and r["samples"] <= 2000
    # The view starts and ends between two samples of the slow signal.
    r = client.post(url, json={**body, "start_ns": 5_250_000_000, "end_ns": 5_750_000_000}).json()
    assert r["samples"] == 51
    same = {**body, "x_id": y}
    r = client.post(url, json=same).json()
    assert r["x"] == r["y"]


def test_displays(entra):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    url = f"{API}/displays"
    first = ann.put(url, json={"name": " Engine ", "content": {"version": 1}}).json()
    assert first["name"] == "Engine"
    again = ann.put(url, json={"name": "Engine", "content": {"version": 2}}).json()
    assert again["id"] == first["id"]
    assert [d["content"] for d in ann.get(url).json()] == [{"version": 2}]
    assert bob.get(url).json() == []
    assert bob.delete(f"{url}/{first['id']}").status_code == 404
    assert ann.put(url, json={"name": "Big", "content": {"x": "x" * 600_000}}).status_code == 413
    assert ann.delete(f"{url}/{first['id']}").status_code == 204
    assert ann.get(url).json() == []


def test_names_for_checks_belong_to_a_user(entra):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    url = f"{API}/check-names"
    names = {
        "counters": ["HeartBeat"],
        "checksums": [],
        "algorithms": [{"name": "Mine", "formula": "sum(data)"}],
        "uses": [],
    }
    r = ann.put(url, json=names).json()
    assert r == {**names, "known": r["known"]} == ann.get(url).json()
    assert bob.get(url).json() == {**{x: [] for x in names}, "known": r["known"]}
