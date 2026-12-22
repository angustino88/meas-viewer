import struct
import zlib

import can
import numpy as np
import pyarrow as pa
import pytest

from app.parsers.can_log import CanLogReader


def blf_ticks(path) -> list[int]:
    """Nanosecond ticks read straight from the BLF bytes, without python-can."""
    raw = path.read_bytes()
    pos = struct.unpack_from("<I", raw, 4)[0]
    stream = b""
    while pos + 32 <= len(raw):
        size = struct.unpack_from("<I", raw, pos + 8)[0]
        method = struct.unpack_from("<H", raw, pos + 16)[0]
        body = raw[pos + 32 : pos + size]
        stream += zlib.decompress(body) if method == 2 else body
        pos += size + size % 4
    ticks, pos = [], 0
    while pos + 32 <= len(stream):
        assert stream[pos : pos + 4] == b"LOBJ"
        size = struct.unpack_from("<I", stream, pos + 8)[0]
        ticks.append(struct.unpack_from("<Q", stream, pos + 24)[0])
        pos += size + size % 4
    return ticks


def read(path, fmt, batch=1000):
    reader = CanLogReader(path, fmt)
    table = pa.concat_tables(reader.batches(batch))
    reader.close()
    return table, reader.info


def test_blf_timestamps_are_exact(tmp_path):
    path = tmp_path / "ns.blf"
    offsets = np.cumsum(np.random.default_rng(1).integers(1001, 200_000, 5000))
    with can.BLFWriter(path) as writer:
        for t in offsets:
            # A small time origin, so the writer itself does not round.
            writer(can.Message(timestamp=1 + t / 1e9, arbitration_id=1, data=b"\1"))
    table, _ = read(path, "blf")
    assert table["t_ns"].to_pylist() == blf_ticks(path)
    assert any(t % 1000 for t in table["t_ns"].to_pylist())  # really sub-microsecond


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_frame_fields(tmp_path, fmt):
    path = tmp_path / f"x.{fmt}"
    sent = [
        can.Message(
            timestamp=10.0,
            arbitration_id=0x123,
            is_extended_id=False,
            data=b"\1\2",
            channel=0,
            is_rx=False,
        ),
        can.Message(timestamp=10.5, arbitration_id=0x18FEF100, data=b"\3" * 8, channel=1),
        can.Message(
            timestamp=11.0,
            arbitration_id=0x7FF,
            is_extended_id=False,
            is_fd=True,
            bitrate_switch=True,
            data=bytes(range(64)),
            channel=0,
        ),
        can.Message(timestamp=12.0, is_error_frame=True, channel=0),
    ]
    with can.Logger(path) as writer:
        for m in sent:
            writer(m)
    rows = read(path, fmt, batch=3)[0].to_pylist()
    assert [r["frame"] for r in rows] == [0, 1, 2, 3]
    assert [r["t_ns"] for r in rows] == [0, 500_000_000, 1_000_000_000, 2_000_000_000]
    assert [r["channel"] for r in rows] == [1, 2, 1, 1]
    assert rows[0]["can_id"] == 0x123 and not rows[0]["extended"] and not rows[0]["rx"]
    assert rows[1]["can_id"] == 0x18FEF100 and rows[1]["extended"] and rows[1]["rx"]
    assert rows[2]["fd"] and rows[2]["brs"] and rows[2]["data"] == bytes(range(64))
    assert rows[3]["error"]


def test_cut_off_blf_keeps_the_readable_part(tmp_path, samples):
    whole = (samples / "sample.blf").read_bytes()
    path = tmp_path / "cut.blf"
    path.write_bytes(whole[: len(whole) * 2 // 3])
    table, info = read(path, "blf")
    full, _ = read(samples / "sample.blf", "blf")
    assert 0 < table.num_rows < full.num_rows
    assert table.equals(full.slice(0, table.num_rows))
    assert info.warnings, "the user must be told that the file is incomplete"


def test_asc_start_time_comes_from_the_trigger_block(tmp_path):
    path = tmp_path / "a.asc"
    path.write_text(
        "date Tue Dec 22 19:00:00.000 2026\nbase hex  timestamps absolute\n"
        "internal events logged\nBegin Triggerblock Tue Dec 22 08:00:00.000 2026\n"
        "   0.000000 Start of measurement\n   0.001234 1  100  Rx d 1 FF\nEnd TriggerBlock\n"
    )
    table, info = read(path, "asc")
    assert table["t_ns"].to_pylist() == [1_234_000]
    assert info.start_time_ns == 1_797_926_400_000_000_000
