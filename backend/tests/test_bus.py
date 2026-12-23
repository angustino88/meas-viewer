import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, wait_for

from app.domain.can_errors import ACTIVE, BUS_OFF, PASSIVE, UNKNOWN
from app.parsers.can_log import FRAME_SCHEMA, STATE_SCHEMA
from app.processing.bus import analyze

MS = 1_000_000
S = 1000 * MS


def every(cycle, end, start=0):
    return np.arange(start, end, cycle)


def log(path, *messages, rows=97, **common):
    """Frames from (channel, can_id, times, fields), in small row groups."""
    frames = []
    for channel, can_id, times, *fields in messages:
        row = {"channel": channel, "can_id": can_id, "dlc": 8, **common, **(fields or [{}])[0]}
        frames += [{"t_ns": int(t), **row} for t in times]
    frames.sort(key=lambda f: f["t_ns"])
    defaults = dict.fromkeys(["extended", "fd", "brs", "esi", "remote", "error"], False)
    defaults |= {"rx": True, "data": b"", "error_type": 0, "error_place": 0}
    defaults |= dict.fromkeys(["length_ns", "length_bits", "timing", "data_timing"], 0)
    frames = [{"frame": i, **defaults, **f} for i, f in enumerate(frames)]
    pq.write_table(pa.Table.from_pylist(frames, FRAME_SCHEMA), path, row_group_size=rows)
    return path


def by_id(result):
    return {m["can_id"]: m for m in result["messages"]}


def test_cycle_jitter_and_missing_frames(tmp_path):
    t = every(10 * MS, 10 * S)
    lost = t[(t < 5000 * MS) | (t > 5130 * MS)]  # 14 frames
    single = t[t != 7000 * MS]  # one missing frame is normal on a busy bus
    noisy = t + np.random.default_rng(1).normal(0, MS, len(t)).astype(int) + 5 * MS
    path = log(tmp_path / "f", (1, 0x100, lost), (1, 0x101, single + 7), (1, 0x102, noisy))
    m = by_id(analyze(path))
    assert m[0x100]["cycle_ns"] == 10 * MS and m[0x100]["jitter_ns"] == 0
    assert m[0x100]["gaps"] == [{"start_ns": 4990 * MS, "end_ns": 5140 * MS, "missing": 14}]
    assert m[0x100]["longest"] == {"start_ns": 4990 * MS, "end_ns": 5140 * MS}
    # Counted for at least 1, 2, 3, 5 and 10 missing frames.
    assert m[0x100]["gap_counts"] == [1, 1, 1, 1, 1]
    assert m[0x101]["gap_counts"] == [1, 0, 0, 0, 0]
    # Strong jitter can look like one missing frame, but not like two.
    assert m[0x102]["gap_counts"][1:] == [0, 0, 0, 0]
    assert m[0x102]["cycle_ns"] == pytest.approx(10 * MS, rel=0.01)
    # Two independent errors of 1 ms, one at each end.
    assert m[0x102]["jitter_ns"] == pytest.approx(1.41 * MS, rel=0.1)
    assert not any(x["starts_late"] or x["stops_early"] for x in m.values())


def test_messages_without_a_cycle_have_no_gaps(tmp_path):
    rng = np.random.default_rng(1)
    random = np.cumsum(rng.exponential(50 * MS, 500)).astype(int)
    few = [0, 10 * MS, 20 * MS, 5 * S]
    m = by_id(analyze(log(tmp_path / "f", (1, 1, random), (1, 2, few))))
    assert [m[i]["cycle_ns"] for i in (1, 2)] == [None, None]
    assert [m[i]["gaps"] for i in (1, 2)] == [[], []]
    assert not any(m[1]["gap_counts"] + m[2]["gap_counts"])


def test_a_silent_bus_is_one_finding(tmp_path):
    def awake(cycle):
        t = every(cycle, 20 * S)
        return t[(t < 8 * S) | (t > 12 * S)]

    own = awake(20 * MS)
    own = own[(own < 15 * S) | (own > 16 * S)]  # and one gap while the others are sent
    other = every(100 * MS, 20 * S)
    path = log(tmp_path / "f", (1, 1, awake(10 * MS)), (1, 2, own), (2, 1, other))
    r = analyze(path)
    one, two = r["channels"]
    assert one["silence_count"] == 1
    assert one["silences"] == [{"start_ns": 7990 * MS, "end_ns": 12010 * MS}]
    assert two["silence_count"] == 0
    gaps = {(m["channel"], m["can_id"]): m["gaps"] for m in r["messages"]}
    assert gaps[1, 1] == gaps[2, 1] == []
    assert gaps[1, 2] == [{"start_ns": 14980 * MS, "end_ns": 16020 * MS, "missing": 51}]


def test_a_silence_does_not_look_like_one_missing_frame(tmp_path):
    fast = every(10 * MS, 20 * S)
    fast = fast[(fast < 8 * S) | (fast > 12 * S)]
    slow = every(100 * MS, 20 * S, 15 * MS)
    # Sent 75 ms before the silence and 105 ms after it: 1.8 cycles, but nothing is missing.
    slow = slow[(slow < 8 * S) | (slow > 12050 * MS)]
    m = by_id(analyze(log(tmp_path / "f", (1, 1, fast), (1, 2, slow))))
    assert m[2]["longest"]["end_ns"] - m[2]["longest"]["start_ns"] > 4 * S
    assert m[1]["gaps"] == m[2]["gaps"] == []


def test_messages_and_channels_that_stop_or_start_late(tmp_path):
    path = log(
        tmp_path / "f",
        (1, 1, every(10 * MS, 10 * S)),
        (1, 2, every(10 * MS, 6 * S)),
        (1, 3, every(10 * MS, 10 * S, 3 * S)),
        (2, 1, every(10 * MS, 4 * S)),
    )
    r = analyze(path)
    edges = {
        (m["channel"], m["can_id"]): (m["starts_late"], m["stops_early"]) for m in r["messages"]
    }
    assert edges == {
        (1, 1): (False, False),
        (1, 2): (False, True),
        (1, 3): (True, False),
        (2, 1): (False, False),  # the whole channel stops, which is its own finding
    }
    assert r["channels"][1]["silences"] == [{"start_ns": 3990 * MS, "end_ns": 9990 * MS}]


def test_error_frames_are_grouped(tmp_path):
    errors = [*every(MS, 2 * S + 250 * MS, 2 * S), 5 * S, 9 * S, 9 * S + 1]
    path = log(
        tmp_path / "f", (1, 1, every(10 * MS, 10 * S)), (1, 0, errors, {"error": True, "dlc": 0})
    )
    r = analyze(path)
    channel = r["channels"][0]
    errors = channel["errors"]
    assert errors["frames"] == 253 and errors["count"] == 3 and channel["frames"] == 1000
    assert [b["count"] for b in errors["list"]] == [250, 1, 2]
    assert errors["list"][0]["end_ns"] == 2249 * MS
    assert [m["can_id"] for m in r["messages"]] == [1]  # an error frame has no identifier


def test_bus_load(tmp_path):
    # 1000 frames per second with 8 bytes: between 111 and 135 bits each.
    r = analyze(log(tmp_path / "f", (1, 1, every(MS, 3 * S))))
    c = r["channels"][0]
    assert r["window_ns"] == S and len(c["slow_bits"]) == 3 and c["fast_bits"] is None
    assert c["slow_bits"][0] == pytest.approx(123_000, rel=0.01)
    fd = {"fd": True, "brs": True, "dlc": 64, "extended": True}
    c = analyze(log(tmp_path / "g", (1, 1, every(MS, S), fd)))["channels"][0]
    assert c["slow_bits"][0] == pytest.approx(53_500, rel=0.01)
    assert c["fast_bits"][0] == pytest.approx(614_000, rel=0.01)


ARB, DATA = 0x46500250, 0x460A0250  # 500 kbit/s and 4 Mbit/s


def test_bus_load_from_the_measured_length(tmp_path):
    fd = {"fd": True, "brs": True, "dlc": 64, "timing": ARB, "data_timing": DATA}
    # 13 bytes of it are at 500 kbit/s: about 64 + 158 us and the pause of 4 bits, 8 us
    measured = {**fd, "length_ns": 212_000}
    r = analyze(log(tmp_path / "f", (1, 1, every(MS, S), measured)))
    [c] = r["channels"]
    assert r["timing_read"] and c["measured"] == c["frames"] == 1000
    assert c["timing"]["nominal"] == {
        "rate": 500,
        "sample_point": 70,
        "clock_mhz": 80,
        "prescaler": 2,
        "quanta": 80,
    }
    assert c["timing"]["data"]["rate"] == 4000 and c["timing"]["other_frames"] == 0
    assert c["busy_ns"][0] == pytest.approx(220_000_000) and c["slow_bits"][0] == 0
    sent = analyze(log(tmp_path / "tx", (1, 1, every(MS, S), {**measured, "rx": False})))
    assert sent["channels"][0]["busy_ns"][0] == pytest.approx(218_000_000)

    # A length that cannot be true, or none: estimated as before
    for wrong in (0, 1000, 4_000_000):
        r = analyze(log(tmp_path / "w", (1, 1, every(MS, S), {**fd, "length_ns": wrong})))
        [c] = r["channels"]
        assert c["measured"] == 0 and c["busy_ns"] is None and c["fast_bits"][0] > 600_000
        assert c["timing"]["nominal"]["rate"] == 500


def test_bit_rate_of_classic_can(tmp_path):
    """From the length of the frames in time and in bits, which count the pause differently."""
    received = {"length_ns": 240_000, "length_bits": 124}
    sent = {"length_ns": 242_000, "length_bits": 124, "rx": False}
    path = log(
        tmp_path / "f",
        (1, 1, every(10 * MS, S), received),
        (1, 2, every(10 * MS, S), sent),
        (2, 1, every(10 * MS, S), {"length_ns": 170_000, "length_bits": 124}),  # 706 kbit/s
        (3, 1, every(10 * MS, S)),
    )
    one, odd, none = analyze(path)["channels"]
    assert one["timing"]["nominal"]["rate"] == 500 and one["measured"] == 200
    assert one["timing"]["nominal"]["sample_point"] is None
    assert one["busy_ns"][0] == pytest.approx(200 * 248_000)
    for c in (odd, none):
        assert c["timing"]["nominal"] is None and c["measured"] == 0


def test_the_most_frequent_bit_timing_counts(tmp_path):
    slow = 0x46500450  # 250 kbit/s
    path = log(
        tmp_path / "f",
        (1, 1, every(10 * MS, S), {"timing": ARB}),
        (1, 2, every(100 * MS, S), {"timing": slow}),
        (1, 3, every(100 * MS, S), {"timing": 0xFFFFFFFF}),  # not a timing
        (1, 4, every(5 * MS, S)),
    )
    timing = analyze(path)["channels"][0]["timing"]
    assert timing["nominal"]["rate"] == 500 and timing["other_frames"] == 10


def test_files_of_an_older_version_have_no_bit_timing(tmp_path):
    path = log(tmp_path / "f", (1, 1, every(MS, S)))
    table = pq.read_table(path)
    pq.write_table(table.select(table.column_names[:-4]), path)
    r = analyze(path)
    assert not r["timing_read"] and r["channels"][0]["timing"]["nominal"] is None
    assert r["channels"][0]["slow_bits"][0] == pytest.approx(123_000, rel=0.01)


def test_batches_do_not_change_the_result(tmp_path):
    rng = np.random.default_rng(2)
    t = every(10 * MS, 5 * S)
    messages = [(c, i, t[rng.random(len(t)) > 0.1]) for c in (1, 2) for i in range(5)]
    messages.append((1, 0, every(700 * MS, 5 * S), {"error": True}))
    results = [analyze(log(tmp_path / str(n), *messages, rows=n)) for n in (7, 100, 100_000)]
    assert results[0] == results[1] == results[2]
    assert sum(m["gap_counts"][1] for m in results[0]["messages"]) > 0


def test_bus_health_of_a_file(client, blf, mf4):
    url = f"{API}/measurements/{blf['id']}/bus-health"
    r = wait_for(lambda: (x := client.get(url)).status_code == 200 and x.json())
    names = {(m["channel"], m["can_id"]): (m["name"], m["cycle_ns"]) for m in r["messages"]}
    assert names[1, 0x100][0] == "EngineStatus"
    assert names[1, 0x100][1] == pytest.approx(10 * MS, abs=1000)
    assert names[2, 0x0CF00403][0] == "EEC1 (SA 0x03)"
    assert names[2, 0x3A1][0] is None
    assert sum(c["frames"] for c in r["channels"]) == blf["frame_count"]
    # What the DBC files say about it, see test_expected.py.
    expected = {(m["channel"], m["can_id"]): m["expected"] for m in r["messages"]}
    assert expected[1, 0x100]["cycle_ns"] == 10 * MS and expected[1, 0x100]["length"] == 8
    assert expected[2, 0x3A1] is None
    assert [[x["name"] for x in c["never_sent"]] for c in r["channels"]] == [["ClimateStatus"], []]
    assert client.get(f"{API}/measurements/{mf4['id']}/bus-health").status_code == 409


def controller_states(*rows):
    """Rows of (time, channel, state, counter, code)"""
    names = ("t_ns", "channel", "state", "tx_errors", "code")
    rows = [{**dict(zip(names, row, strict=True)), "rx_errors": 0} for row in rows]
    return pa.Table.from_pylist(rows, STATE_SCHEMA)


def test_states_of_the_controllers(tmp_path):
    path = log(tmp_path / "f", (1, 1, every(10 * MS, 5 * S)))
    states = controller_states(
        (0, 1, ACTIVE, 0, None),
        (S, 1, PASSIVE, 130, None),
        (2 * S, 1, PASSIVE, 140, None),  # the same state again
        (3 * S, 1, BUS_OFF, 0, None),
        (4 * S, 1, ACTIVE, 0, None),
        (4 * S, 2, UNKNOWN, 0, 104),
        (5 * S, 2, UNKNOWN, 0, 104),
        (6 * S, 2, UNKNOWN, 0, 105),
        (7 * S, 3, BUS_OFF, 0, None),  # after the last frame, on a channel without frames
        (8 * S, 3, BUS_OFF, 0, None),
    )
    r = analyze(path, states=states)
    assert r["duration_ns"] == 8 * S
    found = [
        (
            c["channel"],
            x["state"],
            x["start_ns"],
            x["end_ns"],
            x["count"],
            x["tx_errors"],
            x["code"],
        )
        for c in r["channels"]
        for x in c["states"]["list"]
    ]
    assert found == [
        (1, "passive", S, 3 * S, 2, 140, None),
        (1, "bus_off", 3 * S, 4 * S, 1, 0, None),
        (2, "unknown", 4 * S, 5 * S, 2, 0, 104),
        (2, "unknown", 6 * S, 6 * S, 1, 0, 105),
        (3, "bus_off", 7 * S, 8 * S, 2, 0, None),
    ]
    assert [c["states"]["count"] for c in r["channels"]] == [2, 2, 1]

    # Very many changes: the short bus off is not lost between the longer ones.
    rows = [(i * MS, 1, PASSIVE if i % 2 else ACTIVE, 128, None) for i in range(1000)]
    many = analyze(path, states=controller_states(*rows, (S, 1, BUS_OFF, 0, None)))
    c = many["channels"][0]["states"]
    assert c["count"] == 501 and len(c["list"]) == 101 and c["list"][-1]["state"] == "bus_off"


def test_types_of_error_frames(tmp_path):
    def error(kind, can_id=0, extended=False):
        return {"error": True, "error_type": kind, "extended": extended}, can_id

    stuff, wanted = error(3, 0x100)
    ack, other = error(8, 0x200, True)
    unknown, _ = error(0)
    path = log(
        tmp_path / "f",
        (1, 1, every(10 * MS, 20 * S)),
        (2, 1, every(10 * MS, 20 * S)),
        (1, wanted, every(7 * MS, 3 * S, 2 * S), stuff),
        (1, other, every(100 * MS, 3 * S, 2 * S), ack),
        (1, 0, every(500 * MS, 11 * S, 10 * S), unknown),
    )
    r = analyze(path, states=controller_states())
    assert r["complete"]
    first, second = r["channels"][0]["errors"]["list"]
    assert first["types"] == [
        {"type": "Stuff error", "count": 143},
        {"type": "ACK error", "count": 10},
    ]
    assert first["ids"] == [
        {"can_id": 0x100, "extended": False, "count": 143},
        {"can_id": 0x200, "extended": True, "count": 10},
    ]
    assert first["count"] == 153 and second["count"] == 2
    assert second["types"] == second["ids"] == []
    assert r["channels"][1]["errors"]["list"] == []

    # A file that was read before the types were kept.
    old = tmp_path / "old"
    pq.write_table(pq.read_table(path).drop_columns(["error_type", "error_place"]), old)
    result = analyze(old)
    assert not result["complete"]
    assert not analyze(path)["complete"]
    assert result["channels"][0]["errors"]["frames"] == 155
    assert result["channels"][0]["errors"]["list"][0]["types"] == []


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_error_frames_in_the_trace(client, samples, tmp_path, fmt):
    from conftest import upload_ready

    from app.samples import write_can_log
    from app.storage.local import get_storage

    write_can_log(tmp_path / f"x.{fmt}", 81)
    m = upload_ready(client, tmp_path / f"x.{fmt}")
    dbc = (samples / "sample_j1939.dbc").read_bytes()
    db = client.post(f"{API}/databases", files={"file": ("x.dbc", dbc)}).json()["id"]
    url = f"{API}/measurements/{m['id']}"
    client.post(f"{url}/databases", json={"database_id": db, "can_channel": 2})

    rows = client.get(f"{url}/frames", params={"errors_only": True}).json()
    assert [r["error_type"] for r in rows] == ["Stuff error"] * 15 + ["ACK error"] * 6
    assert {(r["can_id"], r["name"], r["dlc"]) for r in rows} == {
        (0x0CF00400, "EEC1", 8 * (fmt == "blf"))
    }
    found = client.get(f"{url}/frames/count", params={"search": "eec1", "errors_only": True})
    assert found.json()["count"] == 21
    assert client.get(f"{url}/frames/{rows[0]['frame']}/signals").json() == []

    r = wait_for(lambda: (x := client.get(f"{url}/bus-health")).status_code == 200 and x.json())
    burst = r["channels"][1]["errors"]["list"][0]
    assert burst["types"][0] == {"type": "Stuff error", "count": 15}
    assert burst["ids"][0]["name"] == "EEC1 (SA 0x00)"

    states = [(x["state"], x["code"]) for x in r["channels"][1]["states"]["list"]]
    if fmt == "asc":
        assert states == [("passive", None), ("bus_off", None)]
    else:
        assert states == [("unknown", 104), ("passive", 0), ("unknown", 104)]
    assert r["complete"]

    # A file from before the types were kept still opens.
    path = get_storage().frames_path(m["id"])
    # Replaced, never written in place: the automatic check can be reading it.
    older = path.with_suffix(".older")
    pq.write_table(pq.read_table(path).drop_columns(["error_type", "error_place"]), older)
    older.replace(path)
    row = client.get(f"{url}/frames", params={"errors_only": True}).json()[0]
    assert row["error"] and row["error_type"] is None and row["error_place"] is None


def test_a_failed_analysis_can_run_again(client, samples, monkeypatch):
    from conftest import upload_ready

    from app.processing import bus

    def broken(*_):
        raise RuntimeError("disk error")

    # Before the upload, because the automatic check calculates it too.
    monkeypatch.setattr(bus, "analyze", broken)
    m = upload_ready(client, samples / "sample.asc")
    url = f"{API}/measurements/{m['id']}/bus-health"
    r = wait_for(lambda: (x := client.get(url).json())["status"] == "failed" and x)
    assert r["error"] == "disk error"
    assert client.get(f"{API}/measurements/{m['id']}").json()["status"] == "READY"
    monkeypatch.undo()
    assert client.get(url, params={"retry": True}).status_code == 202
    wait_for(lambda: client.get(url).json()["status"] == "ready")
