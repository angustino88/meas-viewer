import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, signals_by_name, wait_for

from app.query import events
from app.query.events import Condition, search


def write(path, t, values, rows=3):
    """Small row groups, so that events and time stamps cross their borders."""
    table = pa.table({"t_ns": pa.array(t, pa.int64()), "v": values})
    pq.write_table(table, path, row_group_size=rows)
    return path


def find(conditions, match_all=True, least=0):
    starts, ends = search(conditions, match_all, least)
    return list(zip(starts.tolist(), ends.tolist(), strict=True))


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


def test_a_condition_that_changes_too_often_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "MAX_CHANGES", 5)
    p = write(tmp_path / "a", np.arange(20), pa.array([0, 1] * 10))
    with pytest.raises(events.TooManyChanges):
        search([Condition(p, "v", "=", 1)], True)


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


def test_bad_searches(client, mf4):
    x = signals_by_name(client, mf4["id"])["Engine 10ms", "EngineSpeed"]["id"]
    condition = {"signal_id": x, "operator": ">", "value": 1}
    url = f"{API}/measurements/{mf4['id']}/events"
    for body, status in (
        ({"conditions": []}, 422),
        ({"conditions": [{**condition, "operator": "like"}]}, 422),
        ({"conditions": [{**condition, "signal_id": "0" * 32}]}, 404),
        ({"conditions": [condition], "min_duration_ns": -1}, 422),
    ):
        assert client.post(url, json=body).status_code == status
