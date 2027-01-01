"""Samples as plain numbers. See app/query/unpacked.py. They must never change an answer."""

import os
import shutil
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, query, signals_by_name, wait_for

from app.core.config import get_settings
from app.processing.compute import read_series
from app.query import series, unpacked
from app.services import cleanup, maintenance
from app.storage.local import LocalStorage, get_storage

N = 60_000


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path)


def converted(storage, name="s", rows=N, measurement="m"):
    """All kinds of numbers, with gaps, and several samples at one time also between row groups"""
    rng = np.random.default_rng(7)
    t = np.sort(rng.integers(0, rows // 2, rows)) * 1000
    v, none = rng.normal(0, 5, rows), rng.random(rows) < 0.01
    odd = v.copy()
    odd[5::97], odd[6::97], odd[7::97] = np.nan, np.inf, -np.inf
    columns = {
        "f8": pa.array(odd, mask=none),
        "f4": pa.array(odd.astype("f4"), mask=none),
        "i2": pa.array((v * 1000).astype("i2"), mask=none),
        "u4": pa.array(rng.integers(0, 2**32, rows, "u4")),
        "i8": pa.array(rng.integers(-(2**62), 2**62, rows), mask=none),
        "yes": pa.array(v > 0, mask=none),
        "text": pa.array(["a"] * rows),
    }
    path = storage.processed_dir(measurement) / "groups" / "g" / f"{name}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"t_ns": t, **columns}), path, row_group_size=7000)
    return path, t


NUMBERS = ["f8", "f4", "i2", "u4", "i8", "yes"]


def plain_view(path, column, t, start, end):
    """What `view` has to find, without anything clever"""
    before, after = t[t < start], t[t > end]
    lo = before[-1] if len(before) else start
    hi = after[0] if len(after) else end
    rows = np.flatnonzero((t >= lo) & (t <= hi))
    v = pq.read_table(path, columns=[column])[column].cast(pa.float64(), safe=False).to_numpy()
    return rows, v[rows], int(np.sum((t >= start) & (t <= end)))


def test_a_view_is_the_same_with_and_without_them(storage):
    path, t = converted(storage)
    unpacked.unpack(storage, path, NUMBERS)
    fast = unpacked.find(storage, path, NUMBERS)
    assert fast is not None
    rng, last = np.random.default_rng(3), int(t[-1])
    ranges = [(0, 2**62), (-5, -1), (last + 1, last + 9), (0, 0), (last, last), (-(2**70), 2**70)]
    for length in (0, 1, 900, 50_000, last // 3):
        ranges += [(int(a), int(a) + length) for a in rng.integers(-2000, last + 2000, 8)]
        ranges += [(int(a), int(a) + length) for a in rng.choice(t, 4)]  # exactly at a sample
    for start, end in ranges:
        slow = series.view(path, NUMBERS, start, end, 500)
        quick = series.view(path, NUMBERS, start, end, 500, fast)
        for a, b in zip(slow, quick, strict=True):
            assert np.array_equal(a.t_ns, b.t_ns) and np.array_equal(a.index, b.index)
            assert np.array_equal(a.values, b.values, equal_nan=True), (start, end)
            assert b.values.dtype == "float64"
            assert (a.samples_in_range, a.reduced) == (b.samples_in_range, b.reduced)
        for column in ("f8", "i8"):
            rows, values, inside = plain_view(path, column, t, start, end)
            found = series.view(path, [column], start, end, N, fast)[0]
            assert np.array_equal(found.index, rows) and found.samples_in_range == inside
            assert np.array_equal(found.values, values, equal_nan=True)


def test_neighbours_of_a_range(storage):
    path, t = converted(storage)
    for start, end in ((0, 10), (7_000_500, 7_100_500), (int(t[-1]), 2**62), (-9, -5)):
        found = read_series(path, "u4", start, end, neighbours=True)
        rows, values, _ = plain_view(path, "u4", t, start, end)
        assert np.array_equal(found.t, t[rows]) and np.array_equal(found.v, values)


def test_what_is_not_unpacked(storage, monkeypatch):
    path, _ = converted(storage)
    few, _ = converted(storage, "few", 1000)
    asked = []
    monkeypatch.setattr(unpacked, "_later", lambda *x: asked.append(x))
    assert unpacked.find(storage, path, ["f4", "text"]) is None  # no numbers
    assert unpacked.find(storage, few, ["f4"]) is None
    assert not asked
    assert unpacked.find(storage, path, ["f4"]) is None and len(asked) == 1
    monkeypatch.setattr(get_settings(), "sample_cache_bytes", 0)
    assert unpacked.find(storage, path, ["f4"]) is None and len(asked) == 1


def test_more_columns_come_later(storage):
    path, _ = converted(storage)
    unpacked.unpack(storage, path, ["f4"])
    times = storage.unpacked_dir(path) / "t_ns.i8"
    before = times.stat().st_ino
    unpacked.unpack(storage, path, ["f4", "f8"])
    assert {x.name for x in times.parent.iterdir()} == {"t_ns.i8", "f4.f4", "f8.f8"}
    assert times.stat().st_ino == before


def age(folder, seconds):
    for file in folder.iterdir():
        os.utime(file, (time.time() - seconds,) * 2)


def test_the_ones_not_used_for_long_go_first(storage, monkeypatch):
    paths = [converted(storage, f"s{i}")[0] for i in range(4)]
    folders = [storage.unpacked_dir(p) for p in paths]
    monkeypatch.setattr(get_settings(), "sample_cache_bytes", 2 * N * 12)  # times and one column
    for path in paths[:2]:
        unpacked.unpack(storage, path, ["f4"])
    age(folders[0], 5000)
    age(folders[1], 9000)
    assert unpacked.find(storage, paths[1], ["f4"])  # so it is used now
    unpacked.unpack(storage, paths[2], ["f4"])
    assert [len(list(f.glob("*"))) for f in folders[:3]] == [0, 2, 2]
    # Everything is used now. Then nothing goes, or many people would only wait for each other.
    unpacked.unpack(storage, paths[3], ["f4"])
    assert [f.exists() and len(list(f.glob("*"))) for f in folders] == [0, 2, 2, False]


def test_nothing_is_unpacked_on_a_full_disk(storage, monkeypatch):
    path, _ = converted(storage)
    monkeypatch.setattr(get_settings(), "disk_warn_percent", 80)
    monkeypatch.setattr(LocalStorage, "disk_usage", lambda _: (100 * N, 19 * N))
    unpacked.unpack(storage, path, ["f4"])
    assert not storage.unpacked_dir(path).exists()


def test_another_process_is_unpacking(storage):
    path, _ = converted(storage)
    folder = storage.unpacked_dir(path)
    folder.mkdir(parents=True)
    part = folder / "f4.f4.part"
    part.write_bytes(b"half")
    unpacked.unpack(storage, path, ["f4"])
    assert part.read_bytes() == b"half" and not (folder / "f4.f4").exists()
    os.utime(part, (time.time() - 2 * unpacked.STUCK,) * 2)  # it has ended before it was done
    unpacked.unpack(storage, path, ["f4"])
    assert not part.exists() and unpacked.find(storage, path, ["f4"])


def test_nothing_stays_of_a_deleted_recording(storage, monkeypatch):
    path, _ = converted(storage)
    unpacked.unpack(storage, path, ["f4"])
    fast = unpacked.find(storage, path, ["f4"])
    storage.delete_measurement("m")
    assert not list(storage.unpacked.iterdir())
    assert len(series._view_of_unpacked(fast, ["f4"], 0, 2**62, 100)) == 1  # who has it, has it

    path, _ = converted(storage)
    write = unpacked._write

    def slow(*args):
        write(*args)
        shutil.rmtree(storage.processed_dir("m"))
        shutil.rmtree(storage.unpacked / "m")

    monkeypatch.setattr(unpacked, "_write", slow)
    unpacked._try(storage, path, ["f4"])
    assert not storage.unpacked_dir(path).exists() and not unpacked._waiting


def test_they_go_first_when_the_disk_is_full(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "disk_warn_percent", 80)
    storage = get_storage()
    path, _ = converted(storage)
    try:
        unpacked.unpack(storage, path, ["f4"])
        used = lambda: 99 if any(storage.unpacked.rglob("*.f4")) else 50  # noqa: E731
        monkeypatch.setattr(cleanup, "used_percent", used)
        released = []
        monkeypatch.setattr(maintenance, "_release_converted", lambda: released.append(1) or 1)
        assert maintenance.run()["released"] == 0 and not released
        assert not any(storage.unpacked.rglob("*.f4")) and path.exists()
    finally:
        storage.delete_measurement("m")


def test_the_next_view_uses_them(client, mf4, monkeypatch):
    monkeypatch.setattr(unpacked, "FEW", 1)
    signals = [
        x["id"] for x in signals_by_name(client, mf4["id"]).values() if x["kind"] == "numeric"
    ][:3]
    query(client, mf4["id"], signals)
    url, used = f"{API}/measurements/{mf4['id']}/signals/query", []
    fast = series._view_of_unpacked
    monkeypatch.setattr(series, "_view_of_unpacked", lambda *x: used.append(1) or fast(*x))
    body = {"signal_ids": signals, "start_ns": 1_000_000_000, "end_ns": 9_000_000_000}
    monkeypatch.setattr(get_settings(), "sample_cache_bytes", 0)
    before = client.post(url, json={**body, "max_points": 300}).json()
    assert not used
    monkeypatch.setattr(get_settings(), "sample_cache_bytes", 10**9)

    def ready():  # another range each time, or the answer is known already
        body["start_ns"] -= 1
        assert client.post(url, json=body).status_code == 200
        return used

    wait_for(ready)
    # The same question as before, which is not remembered with another number of points
    from app.api import reads

    reads.desk().kept.clear()
    body["start_ns"], used[:] = 1_000_000_000, []
    assert client.post(url, json={**body, "max_points": 300}).json() == before and used


def test_blocks_have_a_limit(storage):
    path, _ = converted(storage)
    one = series._read(path, "u4", 0).nbytes
    blocks = series._Blocks(3 * one)
    for i in (0, 1, 2, 0, 3):
        assert blocks.get(path, "u4", i).equals(series._read(path, "u4", i))
    assert [k[2] for k in blocks.kept] == [2, 0, 3] and blocks.free == 0
