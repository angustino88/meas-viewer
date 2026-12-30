"""The BLF reader in Rust (backend/native) has to give the same as the one in Python."""

import random
import struct
import zlib

import pyarrow as pa
import pytest
from test_parsers import FRAME, blf_object, error_ext, write_blf

from app.parsers import can_log
from app.parsers.bus_frames import BLF_OBJECTS

pytest.importorskip("meadas_native", reason="Built with: pip install ./native")


def read(path, native: bool, batch=1000):
    """Frames, states and warnings, or None and the kind of error when nothing can be read."""
    with pytest.MonkeyPatch.context() as m:
        if not native:
            m.setattr(can_log, "meadas_native", None)
        reader = can_log.CanLogReader(path, "blf")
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
