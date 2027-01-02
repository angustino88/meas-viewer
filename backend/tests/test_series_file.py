"""How samples are packed. However small a file gets, every sample comes back exactly."""

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from asammdf import MDF, Signal
from conftest import API, query, signals_by_name, upload_ready

from app.agent.context import with_offset
from app.processing.compute import read_columns, read_series
from app.query import events, hits, series, table, unpacked
from app.query.before_during import _ranges
from app.storage import series_file
from app.storage.local import LocalStorage, get_storage
from app.storage.series_file import Steps, steps_of

N = 250_000  # more than two row groups


def same(a: pa.ChunkedArray, b: pa.Array) -> bool:
    """The bits of each sample, also of NaN and -0.0, and which of them are invalid"""
    a = a.combine_chunks()
    if a.type != b.type or not a.is_null().equals(b.is_null()):
        return False
    x, y = (v.drop_null().to_numpy(zero_copy_only=False) for v in (a, b))
    return x.tobytes() == y.tobytes()


def stored(path) -> list[str]:
    return pq.read_schema(path).names


def encodings(path, name: str) -> tuple:
    meta = pq.read_metadata(path)
    return meta.row_group(0).column(pq.read_schema(path).names.index(name)).encodings


@pytest.fixture
def recorded(tmp_path):
    """The same signals as Meadas writes them, and as it did before"""
    rng = np.random.default_rng(5)
    t = np.sort(rng.integers(0, N // 2, N)) * 1000
    raw, none = np.cumsum(rng.integers(-3, 4, N)), rng.random(N) < 0.01
    columns = {
        "hundredths": pa.array(raw * 0.01, mask=none),
        "falling": pa.array(raw * -0.1 + 7.3),
        "celsius": pa.array((raw % 200) * 0.5 - 40),
        "noise": pa.array(rng.normal(0, 1, N).astype("f4"), mask=none),
        "count": pa.array(raw),
        "state": pa.array(rng.choice([0, 9, 200], N).astype("u1"), mask=none),
        "yes": pa.array(raw > 0),
    }
    steps = {
        "hundredths": Steps(0.01, 0.0),
        "falling": Steps(-0.1, 7.3),
        "celsius": Steps(0.5, -40),
    }
    new, old = tmp_path / "new.parquet", tmp_path / "old.parquet"
    series_file.write(new, t, columns, steps)
    pq.write_table(pa.table({"t_ns": t, **columns}), old, row_group_size=100_000)
    return new, old, t, columns


def test_every_sample_comes_back(recorded):
    new, old, t, columns = recorded
    for path in (new, old):  # one from before is read as it is
        found = series_file.read(path, ["t_ns", *columns])
        assert np.array_equal(found["t_ns"].to_numpy(), t)
        for name, values in columns.items():
            assert same(found[name], values), name
            assert series_file.type_of(path, pq.read_schema(path), name) == values.type
    assert new.stat().st_size < old.stat().st_size / 2


def test_whole_numbers_have_another_name_so_nobody_reads_them_without_their_factor(recorded):
    new, *_ = recorded
    names = stored(new)
    assert {"hundredths", "falling", "celsius"}.isdisjoint(names)
    assert {"noise", "count", "state", "yes"} <= set(names)
    assert pq.read_schema(new).field("celsius in steps").type == pa.int16()


def test_each_column_gets_what_makes_it_small(recorded):
    new, *_ = recorded
    assert "DELTA_BINARY_PACKED" in encodings(new, "t_ns")
    assert "DELTA_BINARY_PACKED" in encodings(new, "hundredths in steps")
    assert "BYTE_STREAM_SPLIT" in encodings(new, "noise")
    assert "RLE_DICTIONARY" in encodings(new, "state")


@pytest.mark.parametrize(
    "odd",
    [0.015, np.nan, np.inf, -np.inf, -0.0, 1e300, np.nextafter(0.07, 1)],
    ids=["between", "nan", "inf", "-inf", "-0", "large", "last bit"],
)
@pytest.mark.parametrize("at", [0, N - 1])
def test_one_sample_that_does_not_fit_leaves_the_column_as_it_is(tmp_path, odd, at):
    values = np.arange(N) % 500 * 0.01
    values[at] = odd
    path = tmp_path / "x.parquet"
    series_file.write(path, np.arange(N), {"v": values}, {"v": Steps(0.01, 0.0)})
    assert stored(path) == ["t_ns", "v"]
    assert same(series_file.read(path, ["v"])["v"], pa.array(values))


@pytest.mark.parametrize("raw", [[2**53 + 2, 0], [2**40, -(2**40)], [], [None, None], [None, 3]])
def test_large_and_missing_numbers(tmp_path, raw):
    values = pa.array([None if x is None else x * 0.5 for x in raw], pa.float64())
    path = tmp_path / "x.parquet"
    series_file.write(path, np.arange(len(raw)), {"v": values}, {"v": Steps(0.5, 0.0)})
    assert same(series_file.read(path, ["v"])["v"], values)


@pytest.mark.parametrize(
    "a, b", [(0, 1), (np.nan, 0), (1, np.inf), (None, 0), ("x", 0), (1, None), (10**400, 0)]
)
def test_numbers_of_a_file_that_are_no_factor(a, b):
    assert steps_of(a, b) is None


def test_all_answers_are_the_same_as_before(recorded, tmp_path):
    new, old, t, columns = recorded
    numbers, end = list(columns), int(t[-1])
    low, high = end // 3, end // 2
    for a, b in ((0, end), (low, high), (low, low), (-9, -5)):
        for x, y in zip(*(series.view(p, numbers, a, b, 900) for p in (new, old)), strict=True):
            assert x.values.tobytes() == y.values.tobytes() and np.array_equal(x.index, y.index)
        for name in numbers:
            x, y = (read_series(p, name, a, b, neighbours=True) for p in (new, old))
            assert np.array_equal(x.v, y.v, equal_nan=True) and np.array_equal(x.t, y.t)
            assert series.extremes(new, name, a, b) == series.extremes(old, name, a, b)
            assert series.shares(new, name, a, b, 5) == series.shares(old, name, a, b, 5)
        for x, y in zip(*(series.statistics(p, numbers, a, b) for p in (new, old)), strict=True):
            # DuckDB adds in several threads, so the last digits of a sum are never the same.
            assert [v is None for v in x.values()] == [v is None for v in y.values()]
            x, y = ({k: v for k, v in z.items() if v is not None} for z in (x, y))
            assert x == pytest.approx(y, rel=1e-12, abs=1e-9)
    for name in numbers:
        for time in (0, low, low + 1, high, end, end + 1):
            for how in ("previous", "nearest", "linear", "exact"):
                assert series.probe(new, name, time, how) == series.probe(old, name, time, how)
            for forward in (True, False):
                x, y = (series.step(p, name, time, forward) for p in (new, old))
                assert x == y
        for operator in ("<", "<=", "=", "!=", ">=", ">", "invalid"):
            x, y = (
                events.find([[events.Condition(p, name, operator, 1.5)]], True) for p in (new, old)
            )
            assert np.array_equal(x.starts, y.starts) and np.array_equal(x.ends, y.ends)
        x, y = (hits.measure(p, name, np.array([low]), np.array([high])) for p in (new, old))
        assert repr(x) == repr(y)
        for changes in (True, False):
            x, y = (table.page(p, name, changes, [(p, "celsius")], 5, 40) for p in (new, old))
            assert np.array_equal(x[0], y[0]) and x[1][0].values == y[1][0].values
    x, y = (read_columns(p, numbers, low, high) for p in (new, old))
    assert all(np.array_equal(x[k].v, y[k].v, equal_nan=True) for k in numbers)
    of = [x for x in numbers if x != "yes"]
    assert _ranges(new, of) == _ranges(old, of)
    x, y = (with_offset(p, numbers, -low, tmp_path / f"{p.stem}-moved") for p in (new, old))
    assert pq.read_table(x).equals(pq.read_table(y))


def test_the_unpacked_samples_are_the_same(recorded, tmp_path):
    new, _, t, columns = recorded
    storage = LocalStorage(tmp_path / "data")
    path = storage.processed_dir("m") / "groups" / "g" / "s.parquet"
    path.parent.mkdir(parents=True)
    new.rename(path)
    unpacked.unpack(storage, path, list(columns))
    found = unpacked.find(storage, path, list(columns))
    assert found is not None
    assert np.array_equal(found.t_ns, t)
    for name in ("hundredths", "falling", "celsius"):
        assert found.columns[name].dtype == "f8"
        expected = columns[name].to_numpy(zero_copy_only=False)
        assert np.array_equal(found.columns[name], expected, equal_nan=True)


def in_steps(mid: str) -> set[str]:
    """Columns of all files of a recording that have whole numbers instead of their values"""
    folder = get_storage().processed_dir(mid)
    files = [x for x in folder.rglob("*.parquet") if x.parent != folder]
    return {name for x in files for name in stored(x) if name.endswith(" in steps")}


def test_an_mf4_file_is_converted_to_them(client, tmp_path):
    t, raw = np.arange(1000) / 100, (np.arange(1000) % 90).astype("i2")
    speed = Signal(raw, t, name="Speed", conversion={"a": 0.01, "b": -2.0})
    with MDF(version="4.10") as mdf:
        mdf.append([speed])
        mdf.save(tmp_path / "steps.mf4")
    m = upload_ready(client, tmp_path / "steps.mf4")
    (signal,) = signals_by_name(client, m["id"]).values()
    found = query(client, m["id"], [signal["id"]], start_ns=0, end_ns=10**11)
    assert found["signals"][0]["values"] == (raw * 0.01 - 2.0).tolist()
    assert len(in_steps(m["id"])) == 1
    client.delete(f"{API}/measurements/{m['id']}")


def test_signals_of_a_bus_log_are_decoded_to_them(client, blf):
    signals = signals_by_name(client, blf["id"])
    query(client, blf["id"], [x["id"] for x in signals.values() if x["kind"] == "numeric"][:30])
    assert in_steps(blf["id"])
