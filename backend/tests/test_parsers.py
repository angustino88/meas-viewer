import struct
import zlib

import can
import numpy as np
import pyarrow as pa
import pytest
from asammdf import MDF, Source
from asammdf import Signal as MdfSignal

from app.domain.can_errors import ACTIVE, BUS_OFF, PASSIVE, PLACES, TYPES, UNKNOWN, WARNING
from app.parsers.can_log import CanLogReader
from app.parsers.mdf import MdfReader, _plain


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


def blf_object(kind, t, content, version=1):
    head = 32 if version == 1 else 40
    extra = b"\0" * (head - 32)
    data = struct.pack("<4sHHLL", b"LOBJ", head, version, head + len(content), kind)
    data += struct.pack("<LHHQ", 2, 0, 0, t) + extra + content
    return data + b"\0" * (len(content) % 4)


def write_blf(path, objects, container=1 << 20):
    """Objects in compressed containers, like CANoe: they can go on in the next container."""
    with can.BLFWriter(path):
        pass
    header = path.read_bytes()[:144]
    stream = b"".join(objects)
    with open(path, "wb") as f:
        f.write(header)
        for i in range(0, len(stream), container):
            body = zlib.compress(stream[i : i + container])
            f.write(struct.pack("<4sHHLL", b"LOBJ", 16, 1, 32 + len(body), 10))
            f.write(struct.pack("<H6xL4x", 2, len(stream[i : i + container])) + body)
            f.write(b"\0" * (len(body) % 4))
        size = f.tell()
        f.seek(16)
        f.write(struct.pack("<Q", size))


def errors_of(table):
    return [
        (r["channel"], TYPES[r["error_type"]], PLACES.get(r["error_place"]), r["can_id"])
        for r in table.to_pylist()
        if r["error"]
    ]


def error_ext(channel, flags, ecc, extended, can_id=0):
    return struct.pack("<HHLBBBxLLH2x8s", channel, 0, flags, ecc, 0, 0, 0, can_id, extended, b"")


FRAME = struct.pack("<HBBL8s", 1, 0, 8, 0x100, b"LOBJ1234")


@pytest.mark.parametrize("container", [1 << 20, 200, 77])
@pytest.mark.parametrize("version", [1, 2])
def test_error_records_of_blf(tmp_path, container, version):
    fd = struct.pack("<BBBBHHHBxLLLLLLLH2x", 3, 15, 0, 0xC7, 2, 0x31CA, 1, 0, 0x44, *[0] * 6, 556)
    contents = [
        (1, FRAME),
        (2, struct.pack("<HHL", 2, 0, 0)),  # the oldest kind, which python-can skips
        (2, struct.pack("<HH", 1, 0)),  # the same without its last field
        (1, FRAME),
        (73, error_ext(1, 0xE, 0x82, 0x20A2, 0x200)),
        (73, error_ext(1, 1, 0b10100010, 0)),
        (73, error_ext(1, 1, 0b11011001, 0, 0x80000000 | 0x0CF00400)),
        (73, error_ext(1, 0, 0xFF, 0xFFFF)),
        (73, error_ext(1, 2, 0, 0xFFFF)),
        (104, fd),
        (1, FRAME),
    ]
    path = tmp_path / "x.blf"
    objects = [blf_object(k, i * 1001, c, version) for i, (k, c) in enumerate(contents)]
    write_blf(path, objects, container)
    table, info = read(path, "blf")
    assert not info.warnings
    assert table["t_ns"].to_pylist() == [i * 1001 for i in range(len(contents))]
    assert errors_of(table) == [
        (2, None, None, 0),
        (1, None, None, 0),
        (1, "Stuff error", None, 0x200),
        (1, "Stuff error", "identifier", 0),
        (1, "Other error", "ACK slot", 0x0CF00400),
        (1, None, None, 0),
        (1, None, None, 0),
        (3, "ACK error", None, 0x44),
    ]
    frames = [r for r in table.to_pylist() if not r["error"]]
    assert [r["data"] for r in frames] == [b"LOBJ1234"] * 3
    assert {r["error_type"] for r in frames} == {0}


def test_error_records_of_asc(tmp_path):
    # These error lines are from the CANoe examples that python-can is tested with.
    fd = "Not Acknowledge error, dominant error flag fffe c7 31ca Arb. 556 44 0 0 f 64"
    path = tmp_path / "x.asc"
    path.write_text(
        "date Sam Sep 30 15:06:13.191 2017\nbase hex  timestamps absolute\n"
        "internal events logged\nBegin Triggerblock Sam Sep 30 15:06:13.191 2017\n"
        "   0.000000 Start of measurement\n"
        "   2.501000 1 ErrorFrame\n"
        "   2.501010 1 ErrorFrame ECC: 10100010\n"
        "   2.501020 2 ErrorFrame Flags = 0xe CodeExt = 0x20a2 Code = 0x82 ID = 0 DLC = 0 "
        "Position = 5 Length = 11300\n"
        "   2.501030 2 ErrorFrame Flags = 0xe CodeExt = 0x20a2 Code = 0x82 ID = 418119424x DLC = 8 "
        "Position = 50 Length = 11300\n"
        "   3.000000 1  100  Rx d 1 FF\n"
        f"  30.806898 CANFD   5 Tx ErrorFrame {fd} {'00 ' * 64} 1331984 11 0 46500250 460a0250\n"
        "  31.000000 CANFD   5 Tx ErrorFrame\n"
        "End TriggerBlock\n"
    )
    table, _ = read(path, "asc")
    assert errors_of(table) == [
        (1, None, None, 0),
        (1, "Stuff error", "identifier", 0),
        (2, "Stuff error", None, 0),
        (2, "Stuff error", None, 0x18EBFF00),
        (5, "ACK error", None, 0x44),
        (5, None, None, 0),
    ]
    assert table["extended"].to_pylist()[3] and table.num_rows == 7


MEASURED = ["length_ns", "length_bits", "timing", "data_timing"]


def measured(table):
    return [tuple(row.values()) for row in table.select(MEASURED).to_pylist()]


def test_length_and_bit_timing_of_blf(tmp_path):
    classic = struct.pack("<HBBL8s", 1, 0, 8, 0x100, b"LOBJ1234")
    fd = struct.pack("<HBBLLBBB5x64s", 1, 0, 9, 0x101, 130_000, 30, 3, 12, bytes(12))
    # Like CANoe: 12 bytes, 500 kbit/s and 4 Mbit/s
    fields = (1, 9, 12, 0, 0x102, 102_203, 0x3000, 0x46500250, 0x460A0250, 0, 0, 133, 0, 0, 0)
    fd_64 = struct.pack("<BBBBLLLLLLLHBBL", *fields) + bytes(12)
    objects = [
        blf_object(1, 1000, classic),
        blf_object(86, 2000, classic + struct.pack("<LBBH", 240_000, 124, 0, 0)),
        blf_object(86, 3000, classic),  # an old one, without the length
        blf_object(100, 4000, fd),
        blf_object(101, 5000, fd_64, version=2),
        blf_object(2, 6000, struct.pack("<HH", 1, 0)),
        blf_object(86, 7000, classic + struct.pack("<LBBH", 238_000, 123, 0, 0)),
    ]
    for container in (1 << 20, 50):  # also cut anywhere
        write_blf(tmp_path / "x.blf", objects, container)
        table, info = read(tmp_path / "x.blf", "blf")
        assert not info.warnings
        assert measured(table) == [
            (0, 0, 0, 0),
            (240_000, 124, 0, 0),
            (0, 0, 0, 0),
            (130_000, 0, 0, 0),
            (102_203, 0, 0x46500250, 0x460A0250),
            (0, 0, 0, 0),
            (238_000, 123, 0, 0),
        ]


def test_length_and_bit_timing_of_asc(tmp_path):
    data = "00 11 22 33 44 55 66 77"
    timing = "46500250 460a0250 20011736 20010205"
    path = tmp_path / "x.asc"
    path.write_text(
        "date Sam Sep 30 15:06:13.191 2017\nbase hex  timestamps absolute\n"
        "internal events logged\nBegin Triggerblock Sam Sep 30 15:06:13.191 2017\n"
        "   0.000000 Start of measurement\n"
        f"   1.000000 1  100  Rx d 8 {data}  Length = 240000 BitCount = 124 ID = 256\n"
        f"   1.100000 1  100  Rx d 8 {data}\n"
        f"   2.000000 CANFD  1 Rx  101  1 0 8  8 {data}  102203  133  303000 e0006659 {timing}\n"
        f"   2.100000 CANFD  1 Tx  101  Name  1 0 8  8 {data}  102203  133  303000 0 {timing}\n"
        f"   2.200000 CANFD  1 Rx  101  1 0 8  8 {data}\n"
        f"   2.300000 CANFD  1 Rx  101  1 0 8  8 {data}  99999999999  133  303000 0 {timing}\n"
        "End TriggerBlock\n"
    )
    fd = (102_203, 0, 0x46500250, 0x460A0250)
    none = (0, 0, 0, 0)
    assert measured(read(path, "asc")[0]) == [(240_000, 124, 0, 0), none, fd, fd, none, none]


def states_of(path, fmt):
    reader = CanLogReader(path, fmt)
    frames = pa.concat_tables(reader.batches(2))
    reader.close()
    return frames, [tuple(row.values()) for row in reader.states().to_pylist()]


@pytest.mark.parametrize("container", [1 << 20, 50])
def test_controller_states_of_blf(tmp_path, container):
    ext = struct.pack("<HBBLLBBH16x", 2, 0, 130, 77, 0, 2, 0, 0)
    objects = [
        blf_object(1, 1000, FRAME),
        # This record is from a real file: 16.97145 ms after the start, error code 104.
        bytes.fromhex(
            "4c4f424a20000100280000001f0000000200000000000000baf60201000000000100000068000000"
        ),
        blf_object(74, 17_000_000, ext),
        blf_object(31, 18_000_000, struct.pack("<HBBL", 1, 128, 0, 5)),
        blf_object(1, 19_000_000, FRAME),
    ]
    write_blf(tmp_path / "x.blf", objects, container)
    frames, states = states_of(tmp_path / "x.blf", "blf")
    assert frames["t_ns"].to_pylist() == [1000, 19_000_000]
    assert states == [
        (16_971_450, 1, UNKNOWN, 0, 0, 104, None),
        (17_000_000, 2, PASSIVE, 0, 130, 77, 2),
        (18_000_000, 1, PASSIVE, 128, 0, 5, None),
    ]


@pytest.mark.parametrize("times", ["absolute", "relative"])
def test_controller_states_of_asc(tmp_path, times):
    events = [
        (0.016, "CAN 1 Status:chip status error passive - TxErr: 132 RxErr: 0"),
        (0.017, "CAN 2 Status:chip status error active"),
        (0.020, "1  100  Rx d 1 FF"),
        (0.030, "CAN 1 Status:chip status warning limit - TxErr: 96 RxErr: 1"),
        (0.040, "CAN 2 Status:chip status busoff"),
        (0.045, "CAN 1 Status:message lost"),
        (0.050, "1  100  Rx d 1 FF"),
        (0.060, "CAN 1 Status:chip status bus off"),
    ]
    if times == "relative":
        events.pop(5)  # events that are not read are not counted, as the warning says
        before = [0, *(t for t, _ in events)]
        events = [(t - b, text) for (t, text), b in zip(events, before, strict=False)]
    path = tmp_path / "x.asc"
    lines = "".join(f"   {t:.6f} {text}\n" for t, text in events)
    path.write_text(
        f"date Sam Sep 30 15:06:13.191 2017\nbase hex  timestamps {times}\n"
        f"internal events logged\n   0.000000 Start of measurement\n{lines}"
    )
    frames, states = states_of(path, "asc")
    ms = 1_000_000
    assert frames["t_ns"].to_pylist() == [20 * ms, 50 * ms]
    assert states == [
        (16 * ms, 1, PASSIVE, 132, 0, None, None),
        (17 * ms, 2, ACTIVE, None, None, None, None),
        (30 * ms, 1, WARNING, 96, 1, None, None),
        (40 * ms, 2, BUS_OFF, None, None, None, None),
        (60 * ms, 1, BUS_OFF, None, None, None, None),
    ]


@pytest.mark.parametrize("end", [b"", b"##HD" * 20])
def test_a_damaged_mf4_gives_a_text_for_people(tmp_path, end):
    path = tmp_path / "x.mf4"
    path.write_bytes(b"MDF     4.10    ".ljust(64, b"\0") + end)
    with pytest.raises(ValueError, match="damaged or incomplete"):
        MdfReader(path, tmp_path)


@pytest.mark.parametrize("version", ["3.30", "4.10"])
def test_what_an_mdf_file_says_about_its_signals(tmp_path, version):
    t, v = np.arange(4.0), np.arange(4, dtype="u1")
    states = {"val_0": 0, "text_0": b"Off", "val_1": 1, "text_1": b"Standby"}
    many = {f"val_{i}": i for i in range(200)} | {f"text_{i}": b"Code %d" % i for i in range(200)}
    names = {"ACC_Status": "display"}
    mdf = MDF(version=version)
    mdf.append(
        [
            MdfSignal(v, t, name="xK", comment="Cruise", conversion=states, display_names=names),
            MdfSignal(v, t, name="xM", conversion=many),
        ]
    )
    path = mdf.save(tmp_path / f"x.{'mdf' if version[0] == '3' else 'mf4'}")
    mdf.close()
    reader = MdfReader(path, tmp_path)
    [group] = reader.catalog().groups
    reader.close()
    state, long = group.channels
    assert state.comment == "Cruise (ACC_Status)"
    assert state.value_table == {"0": "Off", "1": "Standby"}
    assert (long.comment, long.value_table) == ("", None)  # read when the signal is opened


def ranges(*rows):
    return {
        key: value
        for i, (low, high, text) in enumerate(rows)
        for key, value in ((f"lower_{i}", low), (f"upper_{i}", high), (f"text_{i}", text))
    }


@pytest.mark.parametrize("version", ["3.30", "4.10"])
def test_states_that_are_written_as_ranges(tmp_path, version):
    t, whole, decimals = np.arange(4.0), np.arange(4, dtype="u1"), np.arange(4.0) / 4
    some = ranges((0, 0, b"Off"), (1, 3, b"On"), (4, 255, b"Reserved"))
    error = ranges((254, 254, b"Error"), (255, 255, b"Not available"))
    mdf = MDF(version=version)
    mdf.append(
        [
            MdfSignal(whole, t, name="state", conversion=some),
            MdfSignal(whole, t, name="speed", unit="km/h", conversion=error),
            MdfSignal(
                decimals, t, name="level", conversion=ranges((0, 0.5, b"Low"), (0.5, 1, b"High"))
            ),
        ]
    )
    path = mdf.save(tmp_path / f"x.{'mdf' if version[0] == '3' else 'mf4'}")
    mdf.close()
    reader = MdfReader(path, tmp_path)
    state, speed, level = reader.catalog().groups[0].channels
    # All signals are listed together, so a long range is only there with its first number.
    assert state.value_table == {"0": "Off", "1": "On", "2": "On", "3": "On", "4": "Reserved"}
    # These are still numbers, but can be found by the texts.
    assert (speed.value_table, level.value_table) == (None, None)
    assert speed.comment == "(254: Error, 255: Not available)"
    assert level.comment == "(0 to 0.5: Low, 0.5 to 1: High)"
    [(_, [state, speed, level])] = reader.read(0, [1, 2, 3], 4, 10**6)
    reader.close()
    assert len(state.value_table) == 256 and state.value_table["255"] == "Reserved"
    assert state.values.to_pylist() == [0, 1, 2, 3] and state.discrete
    assert (speed.value_table, level.value_table, level.discrete) == (None, None, False)


@pytest.mark.parametrize("version", ["3.30", "4.10"])
def test_the_source_of_each_signal(tmp_path, version):
    t = np.arange(4.0)
    mdf = MDF(version=version)
    source = Source("ACC_ECU", "CAN1.ACC_Info", "", 1, 2)
    mdf.append([MdfSignal(t, t, name="a", source=source), MdfSignal(t, t, name="b")])
    path = mdf.save(tmp_path / f"x.{'mdf' if version[0] == '3' else 'mf4'}")
    mdf.close()
    reader = MdfReader(path, tmp_path)
    assert [x.origin for x in reader.catalog().groups[0].channels] == [
        "ACC_ECU · CAN1.ACC_Info",
        "",
    ]
    reader.close()


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("Speed < 5 km/h", "Speed < 5 km/h"),
        ("<5 V is an error", "<5 V is an error"),
        ("<CNcomment>\n<TX>Brake &lt; 5 bar</TX>\n<names/></CNcomment>", "Brake < 5 bar"),
        ('<CNcomment xmlns="x"><TX xml:space="preserve">Two\nlines</TX></CNcomment>', "Two\nlines"),
        ("<CNcomment><linker_name>a</linker_name></CNcomment>", ""),
        (b"Old\0\0", "Old"),
    ],
)
def test_the_text_of_a_comment(text, plain):
    assert _plain(text) == plain
