"""Changing a recording: the raw writer, the files, and what the changes do to the frames."""

import cantools
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_checks import (
    LAST_BYTE,
    MS,
    MUX,
    PROFILE_1,
    _finder,
    crc8,
    dbc_of,
    log,
    paged,
    profile_1,
    profile_2,
    signal,
)

from app.decoders.bulk import raw_range, raw_values, write_raw
from app.domain import can_errors
from app.parsers.can_log import FRAME_SCHEMA, STATE_SCHEMA, CanLogReader
from app.parsers.can_writer import CanWriter
from app.processing.changes import Change, Source, write
from app.processing.checks import Names, analyze

S = 1_000_000_000
START = 1_798_617_600_123 * MS


@pytest.mark.parametrize("order", ["little_endian", "big_endian"])
@pytest.mark.parametrize("length", [1, 5, 8, 12, 16, 31, 32, 57, 64])
@pytest.mark.parametrize("signed", [False, True])
def test_a_written_value_is_read_again_and_nothing_else_changes(order, length, signed):
    rng = np.random.default_rng(length)
    first = 3 if order == "little_endian" else 5
    x = cantools.database.can.Signal("x", first, length, order, signed)
    before = rng.integers(0, 256, (50, 10), "uint8")
    data, rows, sizes = before.copy(), np.arange(0, 50, 2), np.full(50, 10)
    low, high = raw_range(x)
    kind = "int64" if signed or length < 64 else "uint64"
    values = np.array([low, high, *rng.integers(low, high, 23, kind, True).tolist()], kind)
    write_raw(x, data, rows, values)
    assert raw_values(x, data, sizes).values[rows].tolist() == values.tolist()
    assert (data[1::2] == before[1::2]).all()
    # The bits of the old values put back give the old frames.
    write_raw(x, data, rows, raw_values(x, before, sizes).values[rows])
    assert (data == before).all()


FLOAT = cantools.database.conversion.IdentityConversion(is_float=True)


@pytest.mark.parametrize("length", [16, 32, 64])
def test_a_float_is_written_too(length):
    x = cantools.database.can.Signal("x", 8, length, "little_endian", conversion=FLOAT)
    data = np.zeros((2, 10), "uint8")
    write_raw(x, data, np.arange(2), np.array([1.5, -0.25]))
    assert raw_values(x, data, np.full(2, 10)).values.tolist() == [1.5, -0.25]


ROWS = [
    {"can_id": 0x123, "data": b"\1\2", "rx": False, "length_ns": 112_345, "length_bits": 60},
    {"can_id": 0x18FEF100, "extended": True, "data": b"\3" * 8, "channel": 2, "rx": True},
    {"can_id": 0x7FF, "fd": True, "brs": True, "data": bytes(range(64)), "rx": True}
    | {"length_ns": 99, "timing": 0x46500250, "data_timing": 0x460A0250},
    {"can_id": 0x7FE, "fd": True, "esi": True, "data": bytes(12), "rx": True},
    {"can_id": 0x55, "remote": True, "dlc": 4, "data": b""},
    {"can_id": 0x44, "error": True, "error_type": 3, "error_place": 0x0A, "data": b"", "rx": True},
    {"error": True, "error_type": 8, "data": b"", "rx": True},
    {"error": True, "data": b"", "rx": True},
    {"can_id": 0, "data": b"", "rx": True},
]


def rows_of(rows, step=123_456_789):
    empty = {x.name: 0 for x in FRAME_SCHEMA} | {"channel": 1}
    empty |= dict.fromkeys(("extended", "fd", "brs", "esi", "remote", "error", "rx"), False)
    full = [
        {**empty, "frame": i, "t_ns": i * step, "dlc": len(r["data"]), **r}
        for i, r in enumerate(rows)
    ]
    return pa.Table.from_pylist(full, FRAME_SCHEMA)


def read(path, fmt):
    reader = CanLogReader(path, fmt)
    try:
        frames = [x.to_pylist() for x in reader.batches(1000)]
        assert not reader.info.warnings
        return sum(frames, []), reader.states(), reader.info.start_time_ns
    finally:
        reader.close()


@pytest.mark.parametrize("fmt", ["blf", "asc"])
@pytest.mark.parametrize("start", [START, None])
def test_a_written_file_has_the_same_frames(tmp_path, fmt, start):
    table = rows_of(ROWS * 3)
    passive = {"t_ns": 5000, "channel": 1, "state": can_errors.PASSIVE, "tx_errors": 130}
    passive |= {"rx_errors": 2, "code": 5}
    off = {"t_ns": 7000, "channel": 2, "state": can_errors.BUS_OFF}
    states = pa.Table.from_pylist([passive, off], STATE_SCHEMA)
    writer = CanWriter(tmp_path / f"x.{fmt}", fmt, start, states)
    writer.write(table)
    writer.close()
    frames, found, begin = read(tmp_path / f"x.{fmt}", fmt)
    wanted = table.to_pylist()
    if fmt == "asc":  # which has microseconds, and no more than this about an error
        for row in wanted:
            row["t_ns"] = (row["t_ns"] + 500) // 1000 * 1000
    assert frames == wanted
    assert begin == (start or (None if fmt == "blf" else 0))
    kept = 1 if fmt == "blf" else 2  # nothing in a BLF file is known to say bus off
    assert found["t_ns"].to_pylist() == [5000, 7000][:kept]
    assert found["state"].to_pylist() == [can_errors.PASSIVE, can_errors.BUS_OFF][:kept]
    assert found["tx_errors"].to_pylist() == [130, None][:kept]


def test_a_long_recording_keeps_its_nanoseconds(tmp_path):
    t = 20 * 3600 * S + 1
    writer = CanWriter(tmp_path / "x.blf", "blf", START)
    writer.write(rows_of([{"data": b"\1", "t_ns": t}]))
    writer.close()
    assert read(tmp_path / "x.blf", "blf")[0][0]["t_ns"] == t


# What the changes do


def changed(tmp_path, path, changes, dbc=None, repair=True, names=Names(), length=8, fmt="blf"):
    find = _finder(dbc, False, length) if dbc else lambda *_: None
    end = pq.read_table(path)["t_ns"].to_pylist()[-1]
    source = Source(path, tmp_path / "states", START, end, find, names)
    changes = [Change(**{"channel": 1, "can_id": 0x100, "extended": False} | c) for c in changes]
    written = write(source, tmp_path / f"new.{fmt}", fmt, changes, repair, lambda _: None)
    frames, _, begin = read(tmp_path / f"new.{fmt}", fmt)
    assert begin == START
    assert [f["t_ns"] for f in frames] == sorted(f["t_ns"] for f in frames)
    return frames, written


def values(frames, dbc, name, can_id=0x100, length=8):
    message = _finder(dbc, False, length)(1, 0x100, False).message
    return [
        message.decode(f["data"], decode_choices=False).get(name)
        for f in frames
        if f["can_id"] == can_id
    ]


SPEED = ' SG_ Speed : 7|16@0+ (0.01,0) [0|300] "km/h" X'
OTHER = signal("Other", 4)


def speeds(tmp_path, n=300):
    """Two messages every 10 ms. The speed counts up by 0.1 km/h."""
    t = np.arange(n) * 10 * MS
    payloads = [(10 * i).to_bytes(2) + bytes([0, 0, i % 256, 0, 0, 0]) for i in range(n)]
    return log(tmp_path / "f", (0x100, t, payloads), (0x200, t + 1, [b"\7"] * n), rows=37)


def test_without_changes_everything_stays(tmp_path):
    path = speeds(tmp_path)
    frames, written = changed(tmp_path, path, [])
    assert frames == [
        {k: v or 0 if k in ("length_ns", "length_bits") else v for k, v in x.items()}
        | {k: x[k] or 0 for k in ("error_type", "error_place", "timing", "data_timing")}
        for x in pq.read_table(path).to_pylist()
    ]
    assert written.notes == [] and written.counts == []


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_signals_are_changed_in_their_time_only(tmp_path, fmt):
    dbc = dbc_of(SPEED, OTHER)
    path = speeds(tmp_path)
    old = values(pq.read_table(path).to_pylist(), dbc, "Speed")
    during = {"signal": "Speed", "start_ns": 1 * S, "end_ns": 2 * S}
    cases = [
        ({"kind": "set", "value": 100}, [100] * 101),
        ({"kind": "ramp", "value": 0, "end_value": 100}, list(range(101))),
        ({"kind": "add", "value": -2.5}, [x - 2.5 for x in old[100:201]]),
        ({"kind": "multiply", "value": 3}, [3 * x for x in old[100:201]]),
        ({"kind": "freeze"}, [old[99]] * 101),
    ]
    for change, wanted in cases:
        frames, written = changed(tmp_path, path, [during | change], dbc, fmt=fmt)
        now = values(frames, dbc, "Speed")
        assert now[100:201] == pytest.approx(wanted), change
        assert now[:100] + now[201:] == old[:100] + old[201:]
        assert values(frames, dbc, "Other") == [i % 256 for i in range(300)]
        assert sum(f["can_id"] == 0x200 for f in frames) == 300
        assert written.counts == [101] and written.notes == []


def test_a_freeze_from_the_start_keeps_the_first_value(tmp_path):
    frames, _ = changed(
        tmp_path, speeds(tmp_path), [{"kind": "freeze", "signal": "Speed"}], dbc_of(SPEED)
    )
    assert set(values(frames, dbc_of(SPEED), "Speed")) == {0}


def test_changes_are_done_in_their_order(tmp_path):
    both = [{"kind": "set", "signal": "Speed", "value": 10}]
    both += [{"kind": "multiply", "signal": "Speed", "value": 2}]
    dbc = dbc_of(SPEED)
    path = speeds(tmp_path)
    assert set(values(changed(tmp_path, path, both, dbc)[0], dbc, "Speed")) == {20}
    assert set(values(changed(tmp_path, path, both[::-1], dbc)[0], dbc, "Speed")) == {10}


def test_a_value_that_does_not_fit_is_the_nearest_one(tmp_path):
    dbc = dbc_of(SPEED)
    add = {"kind": "add", "signal": "Speed", "value": 640}
    frames, written = changed(tmp_path, speeds(tmp_path), [add], dbc)
    assert max(values(frames, dbc, "Speed")) == 655.35
    assert "did not fit" in written.notes[0]


def test_only_frames_with_the_signal_are_changed(tmp_path):
    dbc = dbc_of(MUX, paged("A", 1, 1), paged("B", 2, 1))
    payloads = [[1 + i % 2, 50, *[0] * 6] for i in range(100)]
    path = log(tmp_path / "f", (0x100, np.arange(100) * MS, payloads))
    frames, written = changed(tmp_path, path, [{"kind": "set", "signal": "A", "value": 9}], dbc)
    assert [f["data"][1] for f in frames] == [9, 50] * 50
    assert written.counts == [50]


def test_messages_are_removed(tmp_path):
    gap = {"kind": "remove", "start_ns": S, "end_ns": 2 * S}
    frames, written = changed(tmp_path, speeds(tmp_path), [gap])
    left = [f["t_ns"] for f in frames if f["can_id"] == 0x100]
    assert len(left) == 199 and not any(S <= t <= 2 * S for t in left)
    assert sum(f["can_id"] == 0x200 for f in frames) == 300
    assert written.counts == [101]


def test_delayed_messages_stay_in_their_order(tmp_path):
    late = {"kind": "delay", "start_ns": S, "end_ns": 2 * S, "delay_ns": 105 * MS}
    frames, written = changed(tmp_path, speeds(tmp_path), [late], dbc_of(OTHER))
    t = [f["t_ns"] for f in frames if f["can_id"] == 0x100]
    assert values(frames, dbc_of(OTHER), "Other") == [i % 256 for i in range(300)]
    assert t[99] == 990 * MS and t[100] == 1105 * MS and t[200] == 2105 * MS
    # The next ten had to wait. Then everything is as it was.
    assert [x - t[200] for x in t[201:211]] == [250_000 * i for i in range(1, 11)]
    assert t[211:] == [i * 10 * MS for i in range(211, 300)]
    assert written.counts == [101]


def test_messages_are_added(tmp_path):
    add = {"kind": "insert", "can_id": 0x18FF0102, "extended": True, "data": "01 02 03"}
    add |= {"start_ns": S, "end_ns": 2 * S, "cycle_ns": 20 * MS}
    once = {"kind": "insert", "can_id": 0x300, "data": "00" * 64, "start_ns": 5 * S}
    frames, written = changed(tmp_path, speeds(tmp_path), [add, once])
    new = [f for f in frames if f["can_id"] == 0x18FF0102]
    assert [f["t_ns"] for f in new] == [S + i * 20 * MS for i in range(51)]
    assert {(f["data"], f["dlc"], f["extended"], f["fd"]) for f in new} == {(b"\1\2\3", 3, True, 0)}
    last = frames[-1]
    assert last["can_id"] == 0x300 and last["fd"] and last["brs"] and last["t_ns"] == 5 * S
    assert written.counts == [51, 1] and len(frames) == 652


# Counters and checksums


def wrong_checks(tmp_path, frames, dbc, length=8):
    t = [f["t_ns"] for f in frames]
    path = log(tmp_path / "checked", (0x100, t, [f["data"] for f in frames]))
    m = analyze(path, {(1, 0x100, False): 10 * MS}, _finder(dbc, False, length)).messages[0]
    counters = [sum(c[x]["frames"] for x in ("stuck", "jumps", "lost")) for c in m["counters"]]
    return counters, [c["wrong"]["frames"] for c in m["checksums"]]


@pytest.mark.parametrize("profile", [profile_1, profile_2])
def test_the_checksum_is_right_after_a_change(tmp_path, profile):
    first = PROFILE_1 if profile is profile_1 else None
    payloads = profile(600, np.random.default_rng(1))
    dbc = dbc_of(first or dbc_of(signal("CRC", 0), signal("AliveCounter", 1, 4)), signal("X", 3))
    path = log(tmp_path / "f", (0x100, np.arange(600) * 10 * MS, payloads))
    change = {"kind": "set", "signal": "X", "value": 77, "start_ns": S, "end_ns": 2 * S}
    frames, written = changed(tmp_path, path, [change], dbc, length=len(payloads[0]))
    assert {f["data"][3] for f in frames[100:201]} == {77}
    assert written.notes == []
    counters, wrong = wrong_checks(tmp_path, frames, dbc, len(payloads[0]))
    assert counters == [0] and wrong == [0]
    # And wrong, when it shall not be corrected
    frames, _ = changed(tmp_path, path, [change], dbc, False, length=len(payloads[0]))
    assert wrong_checks(tmp_path, frames, dbc, len(payloads[0]))[1][0] > 90


def test_a_sum_is_right_after_a_change(tmp_path):
    rng, payloads = np.random.default_rng(3), []
    for i in range(400):
        content = [*rng.integers(0, 256, 6).tolist(), i % 256]
        payloads.append([*content, sum(content) % 256])
    path = log(tmp_path / "f", (0x100, np.arange(400) * 10 * MS, payloads))
    dbc = dbc_of(LAST_BYTE, signal("X", 2))
    frames, _ = changed(tmp_path, path, [{"kind": "set", "signal": "X", "value": 1}], dbc)
    assert all(sum(f["data"][:7]) % 256 == f["data"][7] and f["data"][2] == 1 for f in frames)


def test_a_checksum_is_made_wrong_and_a_counter_stands_still(tmp_path):
    payloads = profile_1(600, np.random.default_rng(1))
    path = log(tmp_path / "f", (0x100, np.arange(600) * 10 * MS, payloads))
    dbc = dbc_of(PROFILE_1, signal("X", 3))
    part = {"start_ns": S, "end_ns": S + 90 * MS}
    changes = [
        {"kind": "invert", "signal": "CRC", **part},
        {"kind": "freeze", "signal": "AliveCounter", "start_ns": 3 * S, "end_ns": 3 * S + 90 * MS},
        {"kind": "set", "signal": "X", "value": 5},
    ]
    frames, written = changed(tmp_path, path, changes, dbc)
    assert written.counts == [10, 10, 600]
    counters, wrong = wrong_checks(tmp_path, frames, dbc)
    assert wrong == [10]
    assert counters[0] in (10, 11)  # still, and the jump when it goes on


def test_an_added_message_counts_and_has_the_right_checksum(tmp_path):
    payloads = profile_1(600, np.random.default_rng(1))
    path = log(tmp_path / "f", (0x100, np.arange(600) * 10 * MS, payloads))
    add = {"kind": "insert", "data": "00 A3 11 22 33 00 07 00", "cycle_ns": 10 * MS}
    changes = [{"kind": "remove"}, add]
    frames, _ = changed(tmp_path, path, changes, PROFILE_1)
    assert [f["data"][1] & 15 for f in frames[:13]] == [*range(3, 15), 0]
    assert all(f["data"][0] == crc8([0x34, 0x12, *f["data"][1:]], 0x1D, 0, 0) for f in frames)


def test_an_unknown_checksum_is_told(tmp_path):
    rng = np.random.default_rng(2)
    path = log(tmp_path / "f", (0x100, np.arange(300) * MS, rng.integers(0, 256, (300, 8))))
    dbc = dbc_of(LAST_BYTE, signal("X", 2))
    _, written = changed(tmp_path, path, [{"kind": "set", "signal": "X", "value": 1}], dbc)
    assert "incorrect checksum Checksum" in written.notes[0]


def test_other_buses_are_left_out(tmp_path):
    table = rows_of([{"data": b"\1", "channel": 1}, {"data": b"\2", "channel": 1001}])
    pq.write_table(table, tmp_path / "f")
    frames, written = changed(tmp_path, tmp_path / "f", [])
    assert [f["data"] for f in frames] == [b"\1"]
    assert "other buses" in written.notes[0]
