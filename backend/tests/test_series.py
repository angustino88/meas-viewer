import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.processing.downsample import display_indices
from app.query import series


@pytest.fixture
def path(tmp_path):
    t = pa.array([0, 100, 200, 200, 300, 400, 500], pa.int64())
    v = pa.array([0.0, 10.0, 20.0, 25.0, None, 40.0, 50.0])
    file = tmp_path / "s.parquet"
    # Tiny row groups, so probes and duplicates fall on their borders.
    pq.write_table(pa.table({"t_ns": t, "v": v}), file, row_group_size=3)
    return file


@pytest.mark.parametrize(
    ("t", "method", "quality", "value"),
    [
        (100, "previous", "exact", 10.0),
        (150, "previous", "held", 10.0),
        (150, "linear", "interpolated", 15.0),
        (190, "nearest", "nearest", 20.0),
        (110, "nearest", "nearest", 10.0),
        (150, "exact", "unavailable", None),
        (200, "previous", "exact", 25.0),  # duplicate time stamp: the last sample counts
        (250, "previous", "held", 25.0),
        (250, "linear", "invalid", None),  # never interpolate into an invalid sample
        (300, "previous", "invalid", None),
        (350, "linear", "invalid", None),
        (0, "previous", "exact", 0.0),
        (500, "linear", "exact", 50.0),
        (-1, "previous", "unavailable", None),
        (501, "previous", "unavailable", None),
    ],
)
def test_probe(path, t, method, quality, value):
    p = series.probe(path, "v", t, method)
    assert (p.quality, p.value) == (quality, value)


def test_probe_matches_a_plain_search(tmp_path):
    rng = np.random.default_rng(5)
    t = np.sort(rng.integers(0, 10_000, 5000))
    v = rng.normal(size=5000)
    file = tmp_path / "r.parquet"
    pq.write_table(pa.table({"t_ns": t, "v": v}), file, row_group_size=77)
    for x in rng.integers(t[0], t[-1], 500):
        k = np.searchsorted(t, x, side="right") - 1
        p = series.probe(file, "v", int(x), "previous")
        assert (p.value, p.sample_t_ns) == (v[k], t[k])


def test_view_includes_neighbours_and_marks_gaps(path):
    v = series.view(path, ["v"], 120, 320, 100)[0]
    assert v.t_ns.tolist() == [100, 200, 200, 300, 400]
    assert v.index.tolist() == [1, 2, 3, 4, 5]
    assert np.isnan(v.values[3]) and v.samples_in_range == 3 and not v.reduced


def test_statistics_skip_invalid_samples(path):
    s = series.statistics(path, ["v"], 100, 400)[0]
    assert (s["count"], s["invalid"], s["min"], s["max"]) == (4, 1, 10, 40)
    assert s["mean"] == pytest.approx(23.75)
    assert s["rms"] == pytest.approx(np.sqrt(np.mean(np.square([10, 20, 25, 40]))))


def test_downsampling_keeps_peaks_and_gaps():
    n = 1_000_000
    t, v = np.arange(n), np.random.default_rng(1).normal(size=n)
    v[123_456], v[777_777] = 99, -99
    v[500_000:500_010] = np.nan
    keep = display_indices(t, v, 2000)
    assert len(keep) <= 2000 and np.all(np.diff(keep) > 0)
    assert {0, 123_456, 500_000, 777_777, n - 1} <= set(keep.tolist())


@pytest.mark.parametrize("invalid", [slice(None), slice(None, None, 2)])
def test_downsampling_mostly_invalid_data(invalid):
    v = np.ones(100_000)
    v[invalid] = np.nan
    assert 0 < len(display_indices(np.arange(100_000), v, 1000)) <= 1000


def test_every_drawn_point_is_a_real_sample(tmp_path):
    rng = np.random.default_rng(2)
    t = np.sort(rng.integers(0, 10**9, 300_000))  # with duplicate time stamps
    v = rng.normal(size=len(t))
    file = tmp_path / "r.parquet"
    pq.write_table(pa.table({"t_ns": t, "v": v}), file, row_group_size=10_000)
    for start, end in ((0, 10**9), (400_000_000, 400_100_000), (999_000_000, 2 * 10**9)):
        view = series.view(file, ["v"], start, end, 1000)[0]
        assert np.array_equal(t[view.index], view.t_ns)
        assert np.array_equal(v[view.index], view.values)


def test_step_goes_from_sample_to_sample(path):
    # 300 is invalid, so it is skipped in both directions.
    assert [series.step(path, "v", t, True) for t in (0, 150, 200, 500)] == [100, 200, 400, None]
    assert [series.step(path, "v", t, False) for t in (0, 100, 400, 999)] == [None, 0, 200, 500]


def test_a_series_without_samples(tmp_path):
    """For example a multiplexer page that never occurs in the recording."""
    file = tmp_path / "e.parquet"
    empty = pa.table({"t_ns": pa.array([], pa.int64()), "v": pa.array([], pa.float64())})
    pq.write_table(empty, file)
    assert len(series.view(file, ["v"], 0, 100, 1000)[0].t_ns) == 0
    assert series.probe(file, "v", 5, "previous").quality == "unavailable"
    assert series.step(file, "v", 5, True) is None
    assert series.statistics(file, ["v"], 0, 100)[0]["count"] == 0


def test_many_columns_give_the_same_result_as_single_ones(tmp_path):
    rng = np.random.default_rng(4)
    columns = {f"c{i}": rng.normal(i, 1, 20_000) for i in range(40)}
    columns["c7"][100:200] = np.nan
    file = tmp_path / "many.parquet"
    pq.write_table(pa.table({"t_ns": np.arange(20_000), **columns}), file)
    names = list(columns)
    together = series.view(file, names, 50, 15_000, 500)
    stats = series.statistics(file, names, 50, 15_000)
    assert len(together) == len(stats) == 40
    for i in (0, 7, 16, 39):
        alone = series.view(file, [names[i]], 50, 15_000, 500)[0]
        assert np.array_equal(alone.index, together[i].index)
        assert np.array_equal(alone.values, together[i].values, equal_nan=True)
        assert series.statistics(file, [names[i]], 50, 15_000)[0] == stats[i]


def test_a_long_range_is_read_in_more_scans(tmp_path, monkeypatch):
    """So one request does not need more memory for more signals. What it gives is the same."""
    rng, n, names = np.random.default_rng(4), 10_000, [f"c{i}" for i in range(20)]
    table = pa.table({"t_ns": np.arange(n), **{x: rng.normal(size=n) for x in names}})
    file = tmp_path / "long.parquet"
    pq.write_table(table, file, row_group_size=1000)
    before = series.view(file, names, 0, n, 500)
    assert series.memory_of_view(file, 20, 0, n) == 3 * 8 * n * 17
    assert series.memory_of_view(file, 2, 0, n) == 3 * 8 * n * 3
    assert series.memory_of_view(file, 2, 2500, 2600) == 3 * 8 * 1000 * 3  # one row group
    assert series.memory_of_view(file, 2, n, 2 * n) == 0

    monkeypatch.setattr(series, "SCAN_BYTES", 8 * n * 4)
    assert series.memory_of_view(file, 20, 0, n) == 3 * 8 * n * 4
    for a, b in zip(before, series.view(file, names, 0, n, 500), strict=True):
        assert np.array_equal(a.t_ns, b.t_ns) and np.array_equal(a.values, b.values)
    monkeypatch.setattr(series, "SCAN_BYTES", 1)  # longer than ever: one signal after the other
    assert len(series.view(file, names, 0, n, 500)) == 20
