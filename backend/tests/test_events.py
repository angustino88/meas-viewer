import can
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from asammdf import MDF, Signal
from conftest import API, signals_by_name, upload_ready, wait_for

from app.query import events
from app.query.events import Condition
from app.services import event_search


def write(path, t, values, rows=3):
    """Small row groups, so that events and time stamps cross their borders."""
    table = pa.table({"t_ns": pa.array(t, pa.int64()), "v": values})
    pq.write_table(table, path, row_group_size=rows)
    return path


def find(conditions, match_all=True, least=0):
    """A list among the conditions is one condition on any of several signals."""
    groups = [c if isinstance(c, list) else [c] for c in conditions]
    found = events.find(groups, match_all, least)
    return list(zip(found.starts.tolist(), found.ends.tolist(), strict=True))


def test_an_event_ends_at_the_first_sample_that_does_not_match(tmp_path):
    t = [0, 10, 20, 30, 40, 50, 60, 70]
    p = write(tmp_path / "a", t, pa.array([0.0, 5, 6, 1, None, 7, 1, 9]))
    over = Condition(p, "v", ">", 4)
    # The gap is not an event, and the last sample is one although nothing follows.
    assert find([over]) == [(10, 30), (50, 60), (70, 70)]
    assert find([over], least=15) == [(10, 30)]
    assert find([Condition(p, "v", "invalid")]) == [(40, 50)]
    assert find([Condition(p, "v", "!=", 1)]) == [(0, 30), (50, 60), (70, 70)]
    assert find([Condition(p, "v", ">", 100)]) == []


def test_signals_with_different_sample_times(tmp_path):
    a = Condition(write(tmp_path / "a", [0, 10, 20, 30], pa.array([0, 1, 1, 0])), "v", "=", 1)
    b = Condition(write(tmp_path / "b", [5, 17, 99], pa.array([1, 0, 1])), "v", "=", 1)
    assert find([a, b]) == [(10, 17)]
    assert find([a, b], match_all=False) == [(5, 30), (99, 99)]


def test_the_last_of_several_samples_at_one_time_counts(tmp_path):
    p = write(tmp_path / "a", [0, 10, 10, 10, 20, 20], pa.array([0, 1, 1, 0, 0, 1]), rows=2)
    assert find([Condition(p, "v", "=", 1)]) == [(20, 20)]


@pytest.mark.parametrize(
    ("values", "x"),
    [
        (pa.array(np.array([8001, 1]) * 0.01), 80.01),
        (pa.array(np.array([0.1, 1], "float32")), 0.1),
        (pa.array([2**62, 1], pa.uint64()), 2.0**62),
        (pa.array([True, False]), 1),
    ],
)
def test_values_are_compared_as_they_are_shown(tmp_path, values, x):
    p = write(tmp_path / "a", [0, 10], values)
    found = {o: find([Condition(p, "v", o, x)]) for o in ("=", ">=", "<=", ">", "!=")}
    assert found["="] == [(0, 10)]
    assert found[">="][0][0] == found["<="][0][0] == 0
    assert (0, 10) not in found[">"] + found["!="]


def test_agrees_with_a_simple_search_on_random_data(tmp_path):
    rng = np.random.default_rng(1)
    for round_ in range(30):
        conditions, series = [], []
        for k in range(3):
            t = np.sort(rng.choice(200, 40, replace=False))
            v = rng.integers(0, 3, 40)
            conditions.append(
                Condition(write(tmp_path / f"{round_}-{k}", t, pa.array(v)), "v", "=", 1)
            )
            series.append((t, v))

        def true(time, series=series):
            states = []
            for t, v in series:
                i = np.searchsorted(t, time, side="right") - 1
                states.append(i >= 0 and time <= t[-1] and v[i] == 1)
            return states

        for match_all, combine in ((True, all), (False, any)):
            covered = np.zeros(201, bool)
            for start, end in find(conditions, match_all):
                covered[start : max(end, start + 1)] = True
            # The last sample of a signal belongs to an event, but its time is the end of it.
            lasts = {int(t[-1]) for t, _ in series}
            for time in set(range(200)) - lasts:
                assert covered[time] == combine(true(time)), (round_, time, match_all)


def test_any_of_several_signals(tmp_path):
    a = write(tmp_path / "a", [0, 10, 20, 30, 40], pa.array([0, 1, 1, 0, 0]))
    b = write(tmp_path / "b", [5, 15, 25, 35, 60], pa.array([0, 1, 1, 0, 1]))
    c = write(tmp_path / "c", [0, 100], pa.array([0, 0]))
    failed = [Condition(p, "v", "=", 1) for p in (a, b, c)]
    found = events.find([failed], True)
    assert list(zip(found.starts, found.ends, strict=True)) == [(10, 35), (60, 60)]
    parts = [events.during(x, found) for x in found.tracks[0]]
    assert [x.events.tolist() for x in parts] == [[0], [0, 1], []]
    assert [(x.times, x.total_ns, x.first) for x in parts] == [
        (1, 20, (10, 30)),
        (2, 20, (15, 35)),
        (0, 0, None),
    ]
    # With another condition, only what happens during the events counts.
    late = Condition(write(tmp_path / "d", [0, 28, 100], pa.array([0, 1, 1])), "v", "=", 1)
    found = events.find([failed, [late]], True)
    parts = [events.during(x, found) for x in found.tracks[0]]
    assert [x.first for x in parts] == [(28, 30), (28, 35), None]


def test_signals_of_one_file_are_read_together(tmp_path):
    """The same as one after the other, also with random times and several files."""
    rng = np.random.default_rng(2)
    for round_ in range(20):
        paths = []
        for k in range(2):
            t = np.sort(rng.integers(0, 60, 30))  # some times are there more than once
            columns = {f"v{j}": rng.integers(0, 4, 30) for j in range(3)}
            table = pa.table({"t_ns": pa.array(t, pa.int64()), **columns})
            paths.append(tmp_path / f"{round_}-{k}")
            pq.write_table(table, paths[-1], row_group_size=7)
        each = [Condition(p, f"v{j}", "=", 1, (2.0,)) for j in range(3) for p in paths]
        together = events.find([each], True)
        alone = events.find([[c] for c in each], False)
        assert together.starts.tolist() == alone.starts.tolist()
        assert together.ends.tolist() == alone.ends.tolist()
        for c, track in zip(each, together.tracks[0], strict=True):
            own = events.find([[c]], True)
            part = events.during(track, together)
            assert part.times == len(own.starts)
            assert part.total_ns == (own.ends - own.starts).sum()
            assert part.events.tolist() == [
                k
                for k, (a, b) in enumerate(zip(together.starts, together.stops, strict=True))
                if any((own.starts < b) & (own.stops > a))
            ]


def test_a_condition_that_changes_too_often_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "MAX_CHANGES", 5)
    p = write(tmp_path / "a", np.arange(20), pa.array([0, 1] * 10))
    with pytest.raises(events.TooManyChanges):
        find([Condition(p, "v", "=", 1)])


def ask(client, mid, status=200, **body):
    def ready():
        r = client.post(f"{API}/measurements/{mid}/events", json=body)
        if r.status_code == 202:
            assert r.json() == {"status": "pending"}
            return None
        assert r.status_code == status, r.text
        return r.json()

    return wait_for(ready)


def test_search_across_groups_of_a_file(client, mf4):
    signals = signals_by_name(client, mf4["id"])
    state = signals["Engine 10ms", "EngineState"]["id"]
    speed = signals["Chassis 10ms", "VehicleSpeed"]["id"]
    running = {"signal_id": state, "operator": "=", "value": 2}
    r = ask(client, mf4["id"], conditions=[running])
    assert r["events"] == [{"start_ns": 1_500_000_000, "end_ns": 19_990_000_000}]
    assert r["total"] == 1 and r["total_ns"] == 18_490_000_000

    fast = {"signal_id": speed, "operator": ">", "value": 50}
    both = ask(client, mf4["id"], conditions=[running, fast])["events"]
    assert len(both) == 1 and both[0]["start_ns"] > 5_000_000_000
    r = ask(client, mf4["id"], conditions=[running, fast], min_duration_ns=60_000_000_000)
    assert r["events"] == [] and r["total"] == 0


def test_search_in_decoded_can_signals(client, blf):
    gear = signals_by_name(client, blf["id"])["VehicleMotion", "Gear"]
    condition = {"signal_id": gear["id"], "operator": "=", "value": 2}
    assert ask(client, blf["id"], conditions=[condition])["total"] == 1


FAULTS = """VERSION ""
BU_: ECU
BO_ 100 Brakes: 8 ECU
 SG_ ABS_Status : 0|8@1+ (1,0) [0|3] "" ECU
 SG_ EPS_Status : 8|8@1+ (1,0) [0|3] "" ECU
 SG_ Door_Status : 16|8@1+ (1,0) [0|3] "" ECU
 SG_ Cam_Status : 24|8@1+ (1,0) [0|3] "" ECU
 SG_ Speed : 32|8@1+ (1,0) [0|255] "km/h" ECU

VAL_ 100 ABS_Status 0 "OK" 1 "Failed" ;
VAL_ 100 EPS_Status 0 "Failed" 1 "Failed" 2 "OK" ;
VAL_ 100 Door_Status 0 "Closed" 1 "Open" ;
VAL_ 100 Cam_Status 0 "OK" 1 "Test failed" 2 "Failed" ;
"""


def write_faults(path):
    """ABS fails at 2 to 4 s and at 7 to 7.5 s, EPS at 3 to 5 s with two numbers. The door is open
    all the time, and the camera is fine."""
    with can.Logger(path) as writer:
        for i in range(100):
            abs_failed = 20 <= i < 40 or 70 <= i < 75
            eps = 0 if 30 <= i < 40 else 1 if 40 <= i < 50 else 2
            data = bytes([abs_failed, eps, 1, 0, i, 0, 0, 0])
            writer(can.Message(1000 + i / 10, 100, False, data=data, channel=0))


@pytest.fixture(scope="module")
def faults(client, tmp_path_factory):
    path = tmp_path_factory.mktemp("faults") / "faults.blf"
    write_faults(path)
    mid = upload_ready(client, path)["id"]
    url = f"{API}/measurements/{mid}/databases"
    for x in client.get(url).json():  # of another test with the same messages, attached by itself
        client.delete(f"{url}/{x['id']}")
    r = client.post(f"{API}/databases", files={"file": ("faults.dbc", FAULTS.encode())})
    body = {"database_id": r.json()["id"], "can_channel": 1}
    r = client.post(url, json=body)
    assert r.status_code == 201, r.text
    return mid


FAILED = {"pattern": "*_status", "operator": "=", "text": "failed"}
S = 1_000_000_000


def test_a_pattern_checks_every_signal_with_such_a_name(client, faults):
    r = ask(client, faults, conditions=[FAILED])
    checked = {x["name"]: x for x in r["checked"]}
    assert {n: x["times"] for n, x in checked.items() if not x["problem"]} == {
        "ABS_Status": 2,
        "EPS_Status": 1,
        "Cam_Status": 0,
    }
    # The door is not fine: it could not be checked.
    assert checked["Door_Status"]["problem"] == "has no state “failed”."
    # Both faults of the first event, although they overlap and EPS has two numbers for it.
    assert [(x["start_ns"], x["end_ns"]) for x in r["events"]] == [(2 * S, 5 * S), (7 * S, 7.5 * S)]
    named = [[r["checked"][i]["name"] for i in x["signals"]] for x in r["events"]]
    assert named == [["ABS_Status", "EPS_Status"], ["ABS_Status"]]
    assert checked["EPS_Status"]["first"] == {"start_ns": 3 * S, "end_ns": 5 * S}
    assert (checked["ABS_Status"]["total_ns"], checked["ABS_Status"]["value"]) == (2.5 * S, 1)
    assert checked["EPS_Status"]["value"] is None, "it has two numbers"

    r = ask(client, faults, conditions=[{**FAILED, "text": "*FAILED"}])
    assert sum(x["problem"] is None for x in r["checked"]) == 3
    r = ask(client, faults, conditions=[{**FAILED, "operator": "!=", "text": "OK"}])
    assert {x["name"]: x["times"] for x in r["checked"] if not x["problem"]} == {
        "ABS_Status": 2,
        "EPS_Status": 1,
        "Cam_Status": 0,
    }
    r = ask(client, faults, conditions=[{"pattern": "*_Status", "operator": "=", "value": 1}])
    times = {x["name"]: x["times"] for x in r["checked"]}
    assert times["Door_Status"] == 1 and times["Cam_Status"] == 0


def test_a_pattern_in_an_mf4_file(client, tmp_path):
    """Its states are only known after the signals were read."""
    t = np.arange(10) / 10
    table = {"val_0": 0, "text_0": b"OK", "val_1": 4, "text_1": b"Failed", "default": b""}
    with MDF(version="4.10") as mdf:
        for name, v in (("Pump_Status", [0] * 5 + [4] * 5), ("Fan_Status", [0] * 10)):
            values = np.array(v, dtype="uint8")
            mdf.append([Signal(values, t, name=name, conversion=table)], comment=name)
        words = np.array([b"Failed"] * 10)
        mdf.append([Signal(words, t, name="Word_Status", encoding="utf-8")], comment="Words")
        path = mdf.save(tmp_path / "states.mf4")
    mid = upload_ready(client, path)["id"]
    r = ask(client, mid, conditions=[FAILED])
    checked = {x["name"]: x for x in r["checked"]}
    assert (checked["Pump_Status"]["times"], checked["Fan_Status"]["times"]) == (1, 0)
    assert checked["Pump_Status"]["first"]["start_ns"] == S / 2
    assert "has no numbers" in checked["Word_Status"]["problem"]
    r = client.post(
        f"{API}/measurements/{mid}/events", json={"conditions": [{**FAILED, "pattern": "Word*"}]}
    )
    assert r.status_code == 409 and "Word_Status has no numbers" in r.json()["detail"]
    speed = {"signals": {"speed": signals_by_name(client, mid)["Words", "Word_Status"]["id"]}}
    r = client.post(f"{API}/measurements/{mid}/vehicle", json={**speed, "start_ns": 0, "end_ns": S})
    assert (r.status_code, r.json()["detail"]) == (409, "Word_Status has no numbers, only texts.")


def test_a_pattern_with_other_conditions(client, faults):
    speed = signals_by_name(client, faults)["Brakes", "Speed"]["id"]
    late = {"signal_id": speed, "operator": ">=", "value": 45}
    r = ask(client, faults, conditions=[late, FAILED])
    assert r["events"][0]["start_ns"] == 4.5 * S and r["total"] == 2
    checked = {x["name"]: x for x in r["checked"]}
    assert {x["condition"] for x in r["checked"]} == {1}
    assert (checked["ABS_Status"]["times"], checked["EPS_Status"]["times"]) == (1, 1)
    assert "checked" not in ask(client, faults, conditions=[late])


def test_a_pattern_can_match_more_than_a_thousand_signals(client, tmp_path):
    t = np.arange(10) / 10
    quiet, failed = np.zeros(10, "uint8"), np.array([0] * 5 + [1] * 5, "uint8")
    many = 1366
    with MDF(version="4.10") as mdf:
        names = [f"_Dem_AllEventsState._{i}_._state" for i in range(many)]
        signals = [Signal(failed if i == 1200 else quiet, t, name=n) for i, n in enumerate(names)]
        mdf.append(signals, comment="Dem")
        path = mdf.save(tmp_path / "dem.mf4")
    mid = upload_ready(client, path)["id"]
    condition = {"pattern": "_Dem_AllEventsState._*_._state", "operator": "=", "value": 1}
    r = ask(client, mid, conditions=[condition])
    assert len(r["checked"]) == many and not any(x["problem"] for x in r["checked"])
    assert [x["name"] for x in r["checked"] if x["times"]] == [names[1200]]


def test_a_pattern_that_finds_nothing_says_so(client, faults, monkeypatch):
    url = f"{API}/measurements/{faults}/events"

    def refused(status, **change):
        r = client.post(url, json={"conditions": [{**FAILED, **change}]})
        assert r.status_code == status, r.text
        return r.json()["detail"]

    assert "has the state “Exploded”" in refused(409, text="Exploded")
    assert "no signal that matches “*_nowhere”" in refused(404, pattern="*_nowhere")
    monkeypatch.setattr(event_search, "MOST_SIGNALS", 3)
    assert "4 signals match" in refused(400)


def test_hits_name_the_signals_too(client, faults):
    url = f"{API}/measurements/{faults}"
    assert client.post(f"{url}/match", json={"signals": []}).json()["signals"] == []
    r = client.post(f"{url}/hits", json={"conditions": [FAILED], "most": 1}).json()
    assert r["total"] == 2 and len(r["events"]) == 1 and r["longest_ns"] == 3 * S
    assert len(r["events"][0]["signals"]) == 2 and len(r["checked"]) == 4


def test_bad_searches(client, mf4):
    x = signals_by_name(client, mf4["id"])["Engine 10ms", "EngineSpeed"]["id"]
    condition = {"signal_id": x, "operator": ">", "value": 1}
    url = f"{API}/measurements/{mf4['id']}/events"
    for body, status in (
        ({"conditions": []}, 422),
        ({"conditions": [{**condition, "operator": "like"}]}, 422),
        ({"conditions": [{**condition, "signal_id": "0" * 32}]}, 404),
        ({"conditions": [condition], "min_duration_ns": -1}, 422),
        ({"conditions": [{**condition, "pattern": "*"}]}, 422),
        ({"conditions": [{**condition, "signal_id": None}]}, 422),
        ({"conditions": [{**condition, "text": "On"}]}, 422),
        ({"conditions": [{"pattern": "*", "operator": ">", "text": "On"}]}, 422),
    ):
        assert client.post(url, json=body).status_code == status
