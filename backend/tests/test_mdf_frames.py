"""Frames of CAN and LIN inside MF4 files"""

import io
import random
import struct
from datetime import UTC, datetime

import can
import numpy as np
import pyarrow as pa
import pytest
from asammdf import MDF
from asammdf import Signal as MdfSignal
from conftest import API, upload_ready, wait_for
from mdf_blocks import BYTES, CAN, FIXED, LIN, MASTER, REAL, TEXT, VLSD, Field, Group, write

from app.parsers import mdf_frames
from app.parsers.can_log import CanLogReader
from app.parsers.mdf import MdfReader
from app.query import series
from app.storage.local import get_storage

START = 1_767_225_600_000_000_000
TIME = Field("Timestamp", 0, 64, 0, MASTER, REAL)


def read(path, size=300):
    reader = MdfReader(path, path.parent)
    try:
        catalog = reader.catalog()
        frames = reader.frames(catalog)
        parts = list(frames.batches(size))
        assert all(x.num_rows == size for x in parts[:-1]), "each part is a row group"
        table = pa.concat_tables(parts) if parts else mdf_frames.FRAME_SCHEMA.empty_table()
        assert table["frame"].to_pylist() == list(range(len(table)))
        return table, catalog, frames
    finally:
        reader.close()


# ---------------------------------------------------------------- written block by block


def structure(kind, *parts, size=15):
    return [TIME, Field(kind, 8, size * 8, 0, FIXED, BYTES)], [
        Field(f"{kind}.{x.name}", *(x.offset, x.bits, x.bit, x.kind, x.data_type)) for x in parts
    ]


def logged(channel: int, n: int, later: float, any_length: bool) -> tuple[Group, list[tuple]]:
    """As in the files of CAN loggers: flags are single bits beside the identifier"""
    content = Field("DataBytes", 15, 64, 0, VLSD if any_length else FIXED, BYTES)
    fields, parts = structure(
        "CAN_DataFrame",
        Field("BusChannel", 8, 8), Field("ID", 9, 29), Field("IDE", 12, 1, 5),
        Field("Dir", 12, 1, 6), Field("EDL", 12, 1, 7), Field("DLC", 13, 4),
        Field("BRS", 13, 1, 4), Field("DataLength", 14, 7), content,
    )  # fmt: skip
    some, offset = random.Random(channel), 0
    records, payloads, rows = [], [], []
    for i in range(n):
        size = some.choice([0, 1, 8, 8, *([12, 64] if any_length else [])])
        extended, sent, fd = i % 2, i % 7 == 0, size > 8
        name = 0x18FEF100 + i % 3 if extended else 0x100 + i % 5
        data, t = some.randbytes(size), later + i * 0.01
        packed = name | extended << 29 | sent << 30 | fd << 31
        place = struct.pack("<Q", offset) if any_length else data.ljust(8, b"\xee")
        code = can.util.len2dlc(size) | fd << 4
        records.append(struct.pack("<dBIBB", t, channel, packed, code, size) + place)
        payloads.append(data)
        offset += 4 + size
        rows.append((round(t * 1e9), channel, name, bool(extended), fd, not sent, data))
    how = {"payloads": payloads} if any_length else {}
    return Group(f"Bus {channel}", 23, fields, records, parts, (f"CAN{channel}", CAN), **how), rows


def rows_of(table):
    names = ("t_ns", "channel", "can_id", "extended", "fd", "rx", "data")
    return [tuple(x[name] for name in names) for x in table.to_pylist()]


@pytest.mark.parametrize("buses", [1, 3, 40])  # 40: more than are read at once
@pytest.mark.parametrize(
    "any_length, mixed", [(False, False), (False, True), (True, False), (True, True)]
)
def test_frames_of_loggers(tmp_path, monkeypatch, buses, any_length, mixed):
    monkeypatch.setattr(mdf_frames, "READ_AT_ONCE", 170)
    monkeypatch.setattr(mdf_frames, "WAITING", 500)
    made = [logged(i + 1, 900 // buses, i * 0.0001, any_length) for i in range(buses)]
    path = tmp_path / "x.mf4"
    write(path, START, [group for group, _ in made], mixed)
    table, catalog, frames = read(path)
    expected = sorted((row for _, rows in made for row in rows), key=lambda row: row[0])
    assert rows_of(table) == expected
    assert frames.progress() == 1 and frames.info.start_time_ns == START
    # The bytes of frames with any length are in a group of their own, which is no mistake.
    assert not catalog.groups and not catalog.warnings and not frames.info.warnings
    assert [x.name for x in tmp_path.iterdir()] == ["x.mf4"]


def test_members_without_the_structure_around_them(tmp_path):
    group, rows = logged(1, 20, 0.0, False)
    fields = [TIME, *group.parts]
    write(tmp_path / "a.mf4", START, [Group("Bus 1", 23, fields, group.records)], False)
    table, catalog, _ = read(tmp_path / "a.mf4")
    assert rows_of(table) == rows
    assert not catalog.warnings


def test_one_bus_ends_long_before_the_other(tmp_path, monkeypatch):
    monkeypatch.setattr(mdf_frames, "WAITING", 100)
    made = [logged(1, 2000, 0, False), logged(2, 3, 0.005, False), logged(3, 500, 50, False)]
    path = tmp_path / "x.mf4"
    write(path, START, [group for group, _ in made])
    t = read(path)[0]["t_ns"].to_numpy()
    assert len(t) == 2503 and (np.diff(t) >= 0).all()


def test_signals_beside_the_frames(tmp_path):
    """A group for each message, with what the logger has read from it"""
    fields, parts = structure(
        "CAN_DataFrame", Field("ID", 8, 32), Field("DataBytes", 12, 16, 0, FIXED, BYTES), size=6
    )  # noqa: E501
    fields.append(Field("Speed", 12, 16))
    records = [struct.pack("<dIH", i / 10, 0x80000123, i) for i in range(5)]
    path = tmp_path / "x.mf4"
    write(path, START, [Group("Motion", 14, fields, records, parts, ("CAN 4", CAN), flags=2)])
    table, catalog, _ = read(path)
    assert [x.name for g in catalog.groups for x in g.channels] == ["Speed"]
    # Without these fields, the source says the channel, and bit 31 that the identifier is long.
    assert set(table["channel"].to_pylist()) == {4}
    assert set(table["can_id"].to_pylist()) == {0x123} and all(table["extended"].to_pylist())
    assert table["data"].to_pylist() == [struct.pack("<H", i) for i in range(5)]
    assert table["dlc"].to_pylist() == [2] * 5


def test_errors_remote_frames_and_lin(tmp_path):
    fields, parts = structure(
        "CAN_ErrorFrame", Field("BusChannel", 8, 8), Field("ErrorType", 9, 8), size=2
    )  # noqa: E501
    errors = Group("Errors", 10, fields, [struct.pack("<dBB", i, 2, i) for i in range(7)], parts)
    fields, parts = structure("CAN_RemoteFrame", Field("ID", 8, 32), Field("DLC", 12, 8), size=5)
    remote = Group("Remote", 13, fields, [struct.pack("<dIB", 10, 0x7FF, 4)], parts)
    fields, parts = structure(
        "LIN_Frame", Field("BusChannel", 8, 8), Field("ID", 9, 8), Field("DataLength", 10, 8),
        Field("Dir", 11, 16, 0, FIXED, TEXT), Field("DataBytes", 13, 64, 0, FIXED, BYTES), size=13,
    )  # fmt: skip
    record = struct.pack("<dBBB2s8s", 11, 3, 0xAD, 2, b"Tx", b"\1\2\3\4\5\6\7\x08")
    lin = Group("LIN", 21, fields, [record], parts, ("LIN3", LIN))
    path = tmp_path / "x.mf4"
    write(path, START, [lin, errors, remote])
    rows = read(path)[0].to_pylist()
    assert [x["error"] for x in rows] == [True] * 7 + [False] * 2
    # other, bit, form, stuff, CRC, acknowledgment, and a number that nobody has described
    assert [x["error_type"] for x in rows[:7]] == [0, 1, 2, 3, 5, 8, 0]
    assert {x["channel"] for x in rows[:7]} == {2}
    asked, answer = rows[7:]
    assert asked["remote"] and (asked["can_id"], asked["dlc"], asked["data"]) == (0x7FF, 4, b"")
    assert (answer["channel"], answer["can_id"], answer["rx"]) == (1003, 0x2D, False)
    assert (answer["data"], answer["dlc"], answer["fd"]) == (b"\1\2", 2, False)


# ---------------------------------------------------------------- against other programs


def test_as_python_can_reads_them(tmp_path):
    path, sent = tmp_path / "x.mf4", []
    for i in range(50):
        t = 1_700_000_000 + i / 8
        sent += [
            can.Message(t, 0x123, False, data=bytes([i] * (i % 9)), channel=0),
            can.Message(t + 0.01, 0x18FEF100, True, data=bytes(range(12)), channel=1, is_fd=True,
                        bitrate_switch=True, is_rx=False),
        ]  # fmt: skip
    sent.append(can.Message(t + 1, 0x7FF, False, is_remote_frame=True, dlc=4, channel=0))
    sent.append(can.Message(t + 2, is_error_frame=True, channel=3))
    with can.Logger(path) as writer:
        for x in sent:
            writer(x)
    rows = read(path)[0].to_pylist()
    assert len(rows) == len(sent)
    for row, x in zip(rows, can.LogReader(path), strict=True):
        found = [row[y] for y in ("can_id", "extended", "fd", "brs", "remote", "error", "rx")]
        assert found == [x.arbitration_id, x.is_extended_id, x.is_fd, x.bitrate_switch,
                         x.is_remote_frame, x.is_error_frame, x.is_rx]  # fmt: skip
        assert (row["channel"], row["dlc"], row["data"]) == (x.channel + 1, x.dlc, bytes(x.data))


def test_the_same_drive_as_mf4_and_blf(samples):
    table, catalog, _ = read(samples / "sample_logger.mf4")
    assert [x.name for x in catalog.groups][:2] == ["Engine 10ms", "Chassis 10ms"]
    log = pa.concat_tables(CanLogReader(samples / "sample.blf", "blf").batches(1000))
    same = ("channel", "can_id", "extended", "fd", "brs", "dlc", "data", "rx")
    assert table.select(same) == log.select(same)
    # python-can writes the times of the BLF file as float seconds since 1970.
    assert np.abs(table["t_ns"].to_numpy() - log["t_ns"].to_numpy()).max() < 500


# ---------------------------------------------------------------- what is broken


def test_a_group_that_cannot_be_read(tmp_path, monkeypatch):
    path = tmp_path / "x.mf4"
    made = [logged(i, 400, 0, False) for i in (1, 2)]
    write(path, START, [group for group, _ in made])
    monkeypatch.setattr(mdf_frames, "READ_AT_ONCE", 100)
    real = mdf_frames.MdfFrames._table

    def table(self, group, first, count):
        if group.index == 1 and first >= 200:
            raise ValueError("bad block")
        return real(self, group, first, count)

    monkeypatch.setattr(mdf_frames.MdfFrames, "_table", table)
    found, _, frames = read(path)
    assert np.bincount(found["channel"].to_numpy()).tolist() == [0, 400, 200]
    assert frames.info.warnings == [
        "Group 'Bus 2' is damaged: its frames can only be read up to number 200."
    ]


def test_no_space_is_no_damage(tmp_path, monkeypatch):
    path = tmp_path / "x.mf4"
    write(path, START, [logged(1, 4, 0, False)[0]])

    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(mdf_frames.MdfFrames, "_table", full)
    with pytest.raises(OSError):
        read(path)


# ---------------------------------------------------------------- in Meadas


def values(client, mid, *ids):
    body = {"signal_ids": ids, "max_points": 4000}

    def done():
        found = client.post(f"{API}/measurements/{mid}/signals/query", json=body).json()["signals"]
        return None if any(x["status"] == "pending" for x in found) else found

    return wait_for(done)


@pytest.fixture(scope="module")
def logger(client, samples):
    """The signals of an MF4 file, and next to them those of its frames with a DBC file"""
    space = client.post(f"{API}/workspaces", json={"name": "Loggers"}).json()["id"]
    m = upload_ready(client, samples / "sample_logger.mf4", space)
    with (samples / "sample.dbc").open("rb") as f:
        r = client.post(f"{API}/databases?workspace={space}", files={"file": ("sample.dbc", f)})
    url = f"{API}/measurements/{m['id']}/databases"
    r = client.post(url, json={"database_id": r.json()["id"], "can_channel": 1})
    assert r.status_code == 201, r.text
    yield m
    client.delete(f"{API}/workspaces/{space}")


def test_both_are_there(client, logger, blf):
    assert logger["format"] == "mf4" and not logger["warnings"]
    assert logger["frame_count"] == blf["frame_count"]
    assert logger["start_time_ns"] == str(1_797_926_400_000_000_000)
    groups = client.get(f"{API}/measurements/{logger['id']}/channels").json()
    native = {x["name"] for g in groups if g["kind"] == "native" for x in g["signals"]}
    of_bus = {x["name"] for g in groups if g["kind"] != "native" for x in g["signals"]}
    assert {"EngineSpeed", "KnockSensor"} <= native and {"EngineSpeed", "Gear"} <= of_bus
    both = [x["id"] for g in groups for x in g["signals"] if x["name"] == "EngineSpeed"]
    first, second = values(client, logger["id"], *both)
    assert first["status"] == second["status"] == "ready"
    assert max(first["values"]) == pytest.approx(max(second["values"]), abs=5)


def test_the_trace_and_the_bus_health(client, logger, blf):
    def rows(m):
        found = client.get(f"{API}/measurements/{m['id']}/frames", params={"limit": 50}).json()
        return [(x["channel"], x["can_id"], x["data"]) for x in found]

    assert rows(logger) == rows(blf)

    def health(m):
        found = client.get(f"{API}/measurements/{m['id']}/bus-health").json()
        return found if found.get("status") == "ready" else None

    (mine, log) = (wait_for(lambda m=m: health(m)) for m in (logger, blf))
    assert [x["channel"] for x in mine["channels"]] == [x["channel"] for x in log["channels"]]


def test_where_it_begins(client, logger):
    """Its signals can begin before its first frame."""

    def begin():
        r = client.get(f"{API}/measurements/{logger['id']}/begin").json()
        return r if r["status"] == "ready" else None

    frames = series.extent(get_storage().frames_path(logger["id"]))
    assert frames[0] == 200_033 and wait_for(begin)["begin_ns"] == 0


def test_an_exported_log_has_the_local_time(client, logger, tmp_path):
    url = f"{API}/measurements/{logger['id']}/frames/export"
    for zone in (0, 120):
        r = client.post(url, json={"format": "blf", "end_ns": 10**9, "zone_minutes": zone})
        assert r.status_code == 200, r.text
        path = tmp_path / f"{zone}.blf"
        path.write_bytes(r.content)
        reader = CanLogReader(path, "blf")
        assert reader.info.start_time_ns == int(logger["start_time_ns"]) + zone * 60 * 10**9
        reader.close()
    r = client.post(url, json={"format": "csv", "end_ns": 10**9, "zone_minutes": 120})
    assert r.text.count("\n") > 100


def test_a_changed_log_of_it(client, logger):
    change = {"kind": "remove", "channel": 1, "can_id": 0x100, "extended": False}
    body = {"name": "without", "format": "blf", "zone_minutes": 60, "changes": [change]}
    r = client.post(f"{API}/measurements/{logger['id']}/changes", json=body)
    assert r.status_code == 201, r.text

    def done():
        m = client.get(f"{API}/measurements/{r.json()['id']}").json()
        assert m["status"] != "FAILED", m["error"]
        return m if m["status"] == "READY" else None

    new = wait_for(done)
    assert new["frame_count"] == logger["frame_count"] - 2000
    assert int(new["start_time_ns"]) == int(logger["start_time_ns"]) + 3600 * 10**9


def test_a_file_without_frames_stays_as_it_was(client, tmp_path, mf4):
    """python-can makes its groups before it knows if a frame will come."""
    assert mf4["frame_count"] is None
    path = tmp_path / "empty.mf4"
    with can.Logger(path):
        pass
    mdf = MDF(io.BytesIO(path.read_bytes()))
    mdf.start_time = datetime(2026, 1, 1, tzinfo=UTC)
    mdf.append([MdfSignal(np.arange(5.0), np.arange(5.0), name="Speed")])
    mdf.save(path, overwrite=True)
    mdf.close()
    m = upload_ready(client, path)
    assert m["frame_count"] is None and not m["warnings"]
    groups = client.get(f"{API}/measurements/{m['id']}/channels").json()
    assert [x["name"] for g in groups for x in g["signals"]] == ["Speed"]
