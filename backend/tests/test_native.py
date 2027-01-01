"""What is written in Rust (backend/native) has to give the same as Python."""

import random
import struct
import zlib
from collections import Counter, OrderedDict
from pathlib import Path

import can
import numpy as np
import pyarrow as pa
import pytest
from cantools.database.can import Message, Signal
from cantools.database.conversion import BaseConversion
from test_changes import START, rows_of
from test_checks import log
from test_parsers import FRAME, blf_object, error_ext, write_blf

from app.decoders.dbc import Match
from app.parsers import can_log, can_writer
from app.parsers.bus_frames import BLF_OBJECTS
from app.processing import checks, native_values, scan

pytest.importorskip("meadas_native", reason="Built with: pip install ./native")


def read(path, native: bool, batch=1000):
    """Frames, states and warnings, or None and the kind of error when nothing can be read."""
    with pytest.MonkeyPatch.context() as m:
        if not native:
            m.setattr(can_log, "meadas_native", None)
        reader = can_log.CanLogReader(path, path.suffix[1:])
    assert bool(reader._native) == native
    try:
        tables = list(reader.batches(batch))
    except Exception:
        return None
    finally:
        reader.close()
    assert all(len(x) >= batch for x in tables[:-1])
    frames = pa.concat_tables(tables) if tables else None
    # Each has its own words for why it has ended.
    warnings = [x.split(":")[0] for x in reader.info.warnings]
    return frames, reader.states(), warnings


def same(path, batch=1000, damaged=False) -> pa.Table | None:
    native, python = read(path, True, batch), read(path, False, batch)
    assert (native is None) == (python is None)
    if native is None:
        return None
    assert (native[0] is None) == (python[0] is None)
    if native[0] is not None:
        native[0].validate(full=True)
        assert native[0].equals(python[0])
    if damaged:
        # Python searches for them in all bytes. So it also has those behind the damaged place, and
        # some of them twice.
        assert len(native[1]) <= len(python[1])
        assert all(x in python[1].to_pylist() for x in native[1].to_pylist())
    else:
        assert native[1].equals(python[1])
    assert native[2] == python[2]
    return native[0]


@pytest.mark.parametrize(
    "name", ["sample", "sample_network", "sample_container", "diagnostics", "vehicle"]
)
def test_sample_recordings(samples, name):
    assert same(samples / f"{name}.blf", 777).num_rows > 1000
    if (samples / f"{name}.asc").exists():
        assert same(samples / f"{name}.asc", 777).num_rows > 1000


def objects(rng: random.Random, count: int) -> list[bytes]:
    """All kinds of objects, with any content that is possible"""

    def number(bits):
        return rng.getrandbits(bits)

    def can():
        return struct.pack("<HBBL8s", 1 + number(3), number(8), number(4), number(32), some(8))

    def some(n):
        return rng.randbytes(n)

    def fd_64():
        valid = rng.choice([0, 8, 12, 64, 64])
        there = rng.choice([valid, valid, valid // 2])
        more = rng.choice([0, 0, 0, 80, 200])  # where other fields begin
        fields = (3, number(4), valid, 0, number(32), *(number(32) for _ in range(6)))
        return struct.pack("<BBBBLLLLLLLHBBL", *fields, 0, number(1), more, 0) + some(there)

    def fd_error():
        valid = rng.choice([0, 8, 12, 64])
        head = (2, number(4), valid, number(8), number(3), number(16), number(3), 0)
        return struct.pack(
            "<BBBBHHHBxLLLLLLLH2x", *head, *(number(32) for _ in range(7)), 0
        ) + some(valid)

    def fd():
        fields = (2, number(8), number(4), number(32), number(32), number(8), number(3))
        return struct.pack("<HBBLLBBB5x64s", *fields, rng.choice([0, 8, 64, 255]), some(64))

    contents = {
        1: can,
        86: lambda: can() + rng.choice([b"", some(8)]),
        100: fd,
        101: fd_64,
        2: lambda: struct.pack("<HH", 1 + number(3), 0) + rng.choice([b"", bytes(4)]),
        73: lambda: error_ext(1, number(2), number(8), number(12), number(32)),
        104: fd_error,
        31: lambda: some(8),
        74: lambda: some(rng.choice([13, 32])),
        96: lambda: some(rng.choice([0, 7, 50])),  # nobody reads this one
    }
    kinds = [*contents, *contents, *BLF_OBJECTS]
    result, t = [], 0
    for _ in range(count):
        kind = rng.choice(kinds)
        t += number(20)
        content = contents[kind]() if kind in contents else some(rng.choice([4, 40, 150]))
        found = bytearray(blf_object(kind, t, content, rng.choice([1, 1, 2])))
        if rng.random() < 0.2:
            found[16:20] = struct.pack("<L", 1)  # the time has another unit
        if rng.random() < 0.02:
            found[6:8] = struct.pack("<H", 3)  # an unknown version
        result.append(bytes(found))
    return result


@pytest.mark.parametrize("container", [1 << 20, 1000, 61])
def test_all_objects(tmp_path, container):
    for seed in range(5):
        write_blf(tmp_path / "x.blf", objects(random.Random(seed), 400), container)
        assert same(tmp_path / "x.blf", 50).num_rows > 100


def test_damaged_containers(tmp_path):
    """Whatever is wrong in a file, the same frames before that place are kept."""
    path, ended = tmp_path / "x.blf", 0
    for seed in range(150):
        rng = random.Random(seed)
        write_blf(path, objects(rng, 40), rng.choice([1 << 20, 300]))
        whole = bytearray(path.read_bytes())
        whole[rng.randrange(144, len(whole))] ^= 1 << rng.randrange(8)
        path.write_bytes(whole[: rng.choice([len(whole), rng.randrange(144, len(whole))])])
        same(path, 7, damaged=True)
        ended += bool((read(path, True) or [0, 0, 1])[2])
    assert ended > 100  # so it was really damaged


def test_damaged_objects(tmp_path):
    path, ended = tmp_path / "x.blf", 0
    for seed in range(150):
        rng = random.Random(seed)
        # Python replaces the oldest error records by longer ones. After a wrong size, it goes on
        # at another place then.
        some = [x for x in objects(rng, 40) if x[12] != 2]
        i = rng.randrange(len(some))
        broken = bytearray(some[i])
        broken[rng.choice([0, 1, 2, 3, 8, 9, 10, 11])] ^= 1 << rng.randrange(8)
        write_blf(path, [*some[:i], bytes(broken), *some[i + 1 :]], rng.choice([1 << 20, 300]))
        same(path, 7, damaged=True)
        ended += bool((read(path, True) or [0, 0, 1])[2])
    assert ended > 50


def test_a_channel_that_cannot_be(tmp_path):
    """Python cannot read such a file at all."""
    wrong = struct.pack("<H", 40_000) + FRAME[2:]
    write_blf(tmp_path / "x.blf", [blf_object(1, i, x) for i, x in enumerate((FRAME, wrong))])
    frames, _, warnings = read(tmp_path / "x.blf", True)
    assert len(frames) == 1
    assert warnings == ["The file is damaged or cut off after frame 1"]


def test_containers_that_are_not_packed(tmp_path):
    path = tmp_path / "x.blf"
    write_blf(path, [])
    stream = b"".join(blf_object(1, i, FRAME) for i in range(3))

    def container(method, content, kind=10):
        head = struct.pack("<4sHHLL", b"LOBJ", 16, 1, 32 + len(content), kind)
        body = struct.pack("<H6xL4x", method, len(content)) + content
        return head + body + bytes(len(content) % 4)

    parts = [
        container(0, stream),
        container(7, b"what is this"),
        container(2, b"", kind=115),  # not a container
        container(2, zlib.compress(stream)),
    ]
    path.write_bytes(path.read_bytes()[:144] + b"".join(parts))
    assert same(path)["t_ns"].to_pylist() == [0, 1, 2, 0, 1, 2]


def test_nothing_in_the_file(tmp_path):
    write_blf(tmp_path / "x.blf", [])
    assert same(tmp_path / "x.blf") is None
    (tmp_path / "x.blf").write_bytes((tmp_path / "x.blf").read_bytes()[:144] + b"no container")
    reader = can_log.CanLogReader(tmp_path / "x.blf", "blf")
    with pytest.raises(ValueError, match="The file ends too early"):
        list(reader.batches(10))


# ASC


def asc_lines(rng: random.Random, count: int, decimal: bool) -> list[str]:
    """As the tools write them, and with everything that can be wrong"""

    def number(most):
        n = rng.randrange(most)
        return str(n) if decimal else rng.choice(["{:x}", "{:X}", "{:02X}"]).format(n)

    def data(n):
        return " ".join(number(256) for _ in range(n))

    def identifier():
        return number(rng.choice([1 << 11, 1 << 29])) + rng.choice(["", "", "x", "X"])

    def way():
        return rng.choice(["Rx", "Rx", "Tx", "TxRq", "rx"])

    def classic():
        dlc = rng.choice([0, 1, 8, 8, 8, 12])
        there = rng.choice([min(dlc, 8)] * 9 + [3])
        length = f"Length = {rng.randrange(300_000)} BitCount = {rng.randrange(150)} ID = 12"
        more = rng.choice(
            ["", "", length, length.lower(), "Length = 7", "Length=1 BitCount=2", "x"]
        )
        size = str(dlc) if decimal else f"{dlc:x}"
        kind = rng.choice("ddddddDr")
        begin = f"{rng.randrange(1, 5)}  {identifier():<15} {way()}   {kind} {size}"
        return f"{begin} {data(there)}  {more}"

    def fd():
        size = rng.choice([0, 1, 8, 8, 12, 64])
        there = rng.choice([size] * 9 + [1])
        name = rng.choice(["", "", "Speed", "Err0r_1", "ErrorFrameX"])
        flags = rng.choice(["1000", "303000", "0", "10", "1010", "0x1000", "zz"])
        timing = "46500250 460a0250 20011736 20010205"
        rest = rng.choice(
            [f"{rng.randrange(1 << 33)} 133 {flags} e0006659 {timing}"] * 5 + ["", "9"]
        )
        begin = f"CANFD {rng.randrange(1, 40):>3} {way()} {identifier():>8} {name} "
        begin = rng.choice([begin] * 9 + [f"CANFD 1 {identifier()} Rx "])
        dlc = can.util.len2dlc(size)
        dlc = dlc if decimal else f"{dlc:x}"
        middle = rng.choice([f"{dlc} {size}"] * 9 + [f"d {dlc} {size}"])
        return f"{begin} {number(2)} {number(2)} {middle} {data(there)} {rest}"

    others = [
        "1  ErrorFrame",
        "99999 100 Rx d 1 FF",
        "CANFD 99999 Rx 100 0 0 1 1 FF",
        "1 FFFFFFFFFFFFFFFFFF Rx d 1 FF",
        "1 100 Rx d -2 FF",
        "CANFD 1 Rx 100 0 0 1 1 FF -1300 133 303000 0 -46500250 460a0250 0 0",
        "2 ErrorFrame Flags = 0xe CodeExt = 0x20a2 Code = 0x82 ID = 418119424x DLC = 8 Length = 1",
        "CANFD 5 Tx ErrorFrame",
        "CAN 1 Status:chip status error passive - TxErr: 132 RxErr: 0",
        "CAN 2 Status:chip status busoff",
        "CAN 99999 Status:chip status busoff",
        "1  Statistic: D 0 R 0 XD 0 XR 0 E 0 O 0 B 0.00%",
        "Start of measurement",
        "Li 23 Rx 2 01 02 checksum = d9",
        "ETH 1 Rx 3:010203",
        "SV: 1 0 1 ::Speed::Value = 1",
        "J1939TP FEE3p 6 0 0 - Rx d 23 A0 0F",
        "1 100 Rx d 8 \N{ARABIC-INDIC DIGIT ONE} 2 3 4 5 6 7 8",
        "1\N{NO-BREAK SPACE}100 Rx d 1 FF",
        "",
    ]
    result, t = [], 0
    for _ in range(count):
        t += rng.randrange(3_000_000)
        content = rng.choice([classic, classic, fd, fd, lambda: rng.choice(others)])()
        time = rng.choice(
            [f"{t / 1e6:.6f}"] * 9 + [f"{t / 1e6:.9f}", f"{t}", f"-{t}.5", f"{t}" * 9 + ".5"]
        )
        result.append(f"{rng.choice(['', ' ', '   '])}{time} {content}")
        if rng.random() < 0.03:
            noise = ["// comment", "base dec  timestamps absolute", "End TriggerBlock", "date x y"]
            result.append(rng.choice(noise))
    return result


HEADERS = {
    "usual": "date Tue Dec 22 19:00:00.000 2026\nbase {}  timestamps {}\ninternal events logged\n"
    "Begin Triggerblock Tue Dec 22 08:00:00.000 2026\n",
    "a frame ends it": "// made by a script\nbase {} timestamps {}\n",
}


@pytest.mark.parametrize("header", HEADERS)
@pytest.mark.parametrize("times", ["absolute", "relative"])
@pytest.mark.parametrize("base", ["hex", "dec"])
@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_all_lines(tmp_path, base, times, header, end):
    path, frames = tmp_path / "x.asc", 0
    for seed in range(4):
        lines = asc_lines(random.Random(seed), 300, base == "dec")
        text = HEADERS[header].format(base, times) + "\n".join(lines)
        path.write_bytes(text.replace("\n", end).encode())
        frames += same(path, 50).num_rows
    assert frames > 400


def test_usual_lines_are_not_read_by_python(tmp_path, samples):
    """Otherwise the result would be right, but slow."""
    written(tmp_path / "x.asc", True, START, [rows_of(any_rows(random.Random(1), 500))], None)
    for path in (tmp_path / "x.asc", samples / "sample.asc"):
        reader, lines = can_log.CanLogReader(path, "asc"), []
        read_line = reader._reader.read
        reader._reader.read = lambda x, r=read_line, lines=lines: lines.append(x) or r(x)
        frames = pa.concat_tables(reader.batches(1000))
        special = frames["error"].to_numpy() | frames["remote"].to_numpy()
        assert len(lines) <= special.sum() + 5 and len(frames) > 4 * len(lines)


def test_damaged_lines(tmp_path):
    path = tmp_path / "x.asc"
    for seed in range(150):
        rng = random.Random(seed)
        text = HEADERS["usual"].format("hex", "absolute") + "\n".join(asc_lines(rng, 40, False))
        broken = bytearray(text.encode())
        for _ in range(rng.choice([1, 5, 30])):
            place = rng.randrange(len(broken))
            broken[place] = rng.choice(
                [broken[place] ^ 1 << rng.randrange(8), *b" \t\r\n\0\x1c.x1_+"]
            )
        path.write_bytes(broken[: rng.choice([len(broken), rng.randrange(150, len(broken))])])
        same(path, 7)


def test_letters_of_an_old_windows(tmp_path):
    """Such a comment has ended the reading before."""
    text = HEADERS["usual"].format("hex", "absolute")
    text += "// Müller\n0.1 1 100 Rx d 1 FF\n0.2 1 100 Rx d 1 FF // für\n"
    (tmp_path / "x.asc").write_bytes(text.encode("cp1252"))
    assert same(tmp_path / "x.asc").num_rows == 2


# Writing


def any_rows(rng: random.Random, count: int) -> list[dict]:
    result = []
    for _ in range(count):
        fd, error = rng.random() < 0.4, rng.random() < 0.1
        size = rng.choice([0, 1, 8, 12, 48, 64] if fd else [0, 1, 7, 8])
        row = {
            "channel": rng.randrange(1, 256),
            "can_id": rng.getrandbits(rng.choice([4, 11, 29])),
            "extended": rng.random() < 0.5,
            "fd": fd,
            "brs": fd and rng.random() < 0.5,
            "esi": fd and rng.random() < 0.5,
            "rx": rng.random() < 0.5,
            "error": error,
            "data": rng.randbytes(size),
            "length_ns": rng.choice([0, rng.getrandbits(32)]),
            "length_bits": rng.getrandbits(16),
            "timing": rng.choice([0, 0, rng.getrandbits(32)]),
            "data_timing": rng.choice([0, 0, rng.getrandbits(32)]),
        }
        if error:
            row |= {"error_type": rng.randrange(16), "error_place": rng.randrange(32)}
        elif not fd and rng.random() < 0.1:
            row |= {"remote": True, "data": b"", "dlc": rng.randrange(9)}
        result.append(row)
    return result


def written(path, native: bool, start, tables, states) -> bytes:
    with pytest.MonkeyPatch.context() as m:
        if not native:
            m.setattr(can_writer, "meadas_native", None)
        writer = can_writer.CanWriter(path, path.suffix[1:], start, states)
    assert bool(writer._native) == native
    for table in tables:
        writer.write(table)
    writer.close()
    content = path.read_bytes()
    if path.suffix == ".asc":
        return content
    # Packed in another way, but with the same content and the same numbers in the header.
    assert struct.unpack_from("<Q", content, 16)[0] == len(content)
    result, at = content[:16] + content[24:144], 144
    while at < len(content):
        size, _, method, unpacked = struct.unpack_from("<LLH6xL", content, at + 8)
        found = zlib.decompress(content[at + 32 : at + size])
        assert content[at : at + 4] == b"LOBJ" and len(found) == unpacked
        result += struct.pack("<HL", method, unpacked) + found
        at += size + size % 4
    assert at == len(content)
    return result


@pytest.mark.parametrize("fmt", ["blf", "asc"])
@pytest.mark.parametrize("start", [START, None])
def test_written_files_are_the_same(tmp_path, fmt, start):
    rng = random.Random(1)
    table = rows_of(any_rows(rng, 6000), step=1_234_567)
    states = [
        {
            "t_ns": t,
            "channel": rng.randrange(1, 5),
            "state": rng.randrange(5),
            "tx_errors": rng.choice([None, 3, 200, 300]),
            "rx_errors": 7,
            "code": rng.choice([None, 5]),
            "chip_state": rng.choice([None, 2]),
        }
        for t in sorted(rng.randrange(8 * 10**9) for _ in range(300))
    ]
    states = pa.Table.from_pylist(states, can_log.STATE_SCHEMA)
    # Parts of a table, and one without rows
    parts = [table.slice(0, 1000), table.slice(1000, 0), table.slice(1000)]
    parts.append(pa.concat_tables([table.slice(5990), table.slice(5995)]))
    files = [
        written(tmp_path / f"{native}.{fmt}", native, start, parts, states)
        for native in (True, False)
    ]
    assert files[0] == files[1] and len(files[0]) > 100_000


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_empty_values_and_no_frames(tmp_path, fmt):
    empty = dict.fromkeys(("error_type", "error_place", "length_ns", "length_bits"))
    table = rows_of([{"data": b"\1", "rx": True} | empty, {"data": b"", "error": True} | empty])
    for parts in ([table], []):
        files = [written(tmp_path / f"{n}.{fmt}", n, START, parts, None) for n in (True, False)]
        assert files[0] == files[1]


@pytest.mark.parametrize("wrong", [{"channel": 300, "fd": True}, {"channel": -1}, {"t_ns": -5}])
def test_what_a_blf_file_cannot_have(tmp_path, wrong):
    for native in (True, False):
        with pytest.raises((ValueError, struct.error)):
            written(tmp_path / "x.blf", native, START, [rows_of([{"data": b"\1"} | wrong])], None)


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="only on Linux")
def test_a_full_disk():
    writer = can_writer.meadas_native.Writer("/dev/full", False, [(0, 0, b"text")])
    with pytest.raises(OSError, match="No space left"):
        writer.finish()


def any_signal(rng: random.Random, name: str, size: int, **multiplexer) -> Signal:
    """Of every kind that is possible. Some do not fit into the message."""
    is_float = rng.random() < 0.2
    length = rng.choice([16, 32, 64]) if is_float else rng.choice([1, 2, 7, 8, 12, 16, 33, 63, 64])
    is_signed = is_float or rng.random() < 0.3
    lowest = -(1 << (length - 1)) if is_signed else 0
    highest = lowest + (1 << length) - 1
    scale = rng.choice([1, 1, 2, -3, 0.1, 0.5, 1e-3, 1 << 31])
    offset = rng.choice([0, 0, -40, 7, 0.25])
    minimum = maximum = choices = None
    if rng.random() < 0.6:
        ends = [x * scale + offset for x in sorted(rng.uniform(lowest, highest) for _ in range(2))]
        minimum, maximum = sorted(ends)
    if rng.random() < 0.5 and not is_float:
        texts = ["Off", "Invalid", "No error", "Error", "Not available"]
        numbers = [lowest, 0, 1, 2, highest - 1, highest, rng.randint(lowest, highest)]
        choices = OrderedDict((x, rng.choice(texts)) for x in rng.sample(numbers, 3))
    little = rng.random() < 0.5
    return Signal(
        name,
        rng.randrange(8 * size),
        length,
        "little_endian" if little else "big_endian",
        is_signed,
        conversion=BaseConversion.factory(scale, offset, choices, is_float),
        minimum=minimum,
        maximum=maximum,
        **multiplexer,
    )


def any_message(rng: random.Random) -> Message:
    size = rng.choice([1, 3, 8, 8, 20])
    signals = [any_signal(rng, f"S{i}", size) for i in range(6)]
    # A multiplexer, and another one in some of its pages
    signals.append(Signal("M0", rng.randrange(8), 2, is_signed=rng.random() < 0.3))
    signals.append(
        Signal("M1", rng.randrange(8), 1, multiplexer_ids=[1, 2], multiplexer_signal="M0")
    )
    for i in range(4):
        pages = {"multiplexer_ids": rng.choice([[0], [1], [0, 1]])}
        signals.append(
            any_signal(rng, f"P{i}", size, **pages, multiplexer_signal=rng.choice(["M0", "M1"]))
        )
    return Message(0x100, "M", size, signals, strict=False)


def any_payloads(rng: random.Random, size: int, count: int) -> list[bytes]:
    """Many bits are the same, so that reserved values, infinity and a long time range occur."""
    result = []
    while len(result) < count:
        kind = rng.randrange(5)
        data = [rng.randbytes(size), bytes(size), b"\xff" * size][min(kind, 2)]
        if kind > 2:
            data = bytes(rng.choice([0, 0x7F, 0x80, 0xF0, 0xFE, 0xFF]) for _ in range(size))
        data = data[: rng.choice([size, size, size, rng.randint(0, size)])]
        data += bytes(rng.choice([0, 0, 0, 3]))  # longer than the message
        result += [data] * rng.choice([1, 1, 2, 9])
    return result[:count]


def invalid_of(path, message: Message, j1939: bool, native: bool) -> tuple[list[dict], int]:
    """And how many signals were checked by Rust"""
    done = []

    class Check(native_values.Check):
        def found(self):
            done.append(len(self.signals))
            return super().found()

    with pytest.MonkeyPatch.context() as m:
        m.setattr(scan, "MOST_ROWS", 200)
        m.setattr(native_values, "Check", Check)
        if not native:
            m.setattr(native_values, "meadas_native", None)
        match = Match("a", message, 1 if j1939 else None)
        result = checks.analyze(path, {}, lambda *_: match)
    return result.messages[0]["invalid"], sum(done)


def test_invalid_values(tmp_path):
    """Random messages and frames"""
    reasons, by_rust, signals, longest = Counter(), 0, 0, 0
    for seed in range(100):
        rng = random.Random(seed)
        message, j1939 = any_message(rng), rng.random() < 0.5
        payloads = any_payloads(rng, message.length, 2500)
        # Some at the same time
        times = np.cumsum([rng.choice([0, 1, 1000, 1000, 7777]) for _ in payloads])
        path = log(tmp_path / "f", (0x100, times, payloads))
        found, n = invalid_of(path, message, j1939, True)
        expected, none = invalid_of(path, message, j1939, False)
        assert none == 0
        assert found == expected, seed
        by_rust, signals = by_rust + n, signals + len(message.signals)
        reasons.update(r["reason"] for x in found for r in x["list"])
        longest = max([longest, *(x["count"] for x in found)])
    assert set(reasons) == set(checks.REASONS[1:])
    assert longest > scan.KEEP  # so some were left out
    assert by_rust > signals / 3


def test_a_signal_that_does_not_fit_is_refused():
    bits = native_values.Bits(8, 0, False, 8, "unsigned", 8)
    signal = native_values.Values(bits, None, None, None, None, None, [])
    with pytest.raises(ValueError, match="fit"):
        native_values.meadas_native.InvalidValues(8, [], [signal])
    one = signal._replace(bits=bits._replace(byte=0, last=0))
    with pytest.raises(ValueError, match="fit"):
        native_values.meadas_native.InvalidValues(8, [], [one._replace(page=0)])
    check = native_values.meadas_native.InvalidValues(8, [], [one])
    eight = np.array([8]).tobytes()
    for start, content in ((1, bytes(8)), (-1, bytes(8)), (0, bytes(7))):
        with pytest.raises(ValueError, match="fit"):
            check.add(eight, np.array([start]).tobytes(), eight, content)
    with pytest.raises(ValueError, match="fit"):
        check.add(eight * 2, eight, eight, bytes(99))
