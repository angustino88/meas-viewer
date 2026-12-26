"""Reading signal series from Parquet: viewports, exact probe values, statistics."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow.parquet as pq

from app.processing.downsample import display_indices
from app.query.duck import cursor

Method = Literal["previous", "nearest", "linear", "exact"]
JS_SAFE_INT = 2**53
COLUMNS_PER_SCAN = 16
SCAN_BYTES = 250_000_000  # of samples in one scan, so a very long range is read in more of them


@dataclass
class View:
    t_ns: np.ndarray
    values: np.ndarray  # float64, NaN where invalid
    index: np.ndarray  # position of each sample in the recording
    samples_in_range: int
    reduced: bool


def _columns_at_once(samples: int) -> int:
    fitting = SCAN_BYTES // (8 * max(samples, 1)) - 1  # one is for the times
    return min(max(fitting, 1), COLUMNS_PER_SCAN)


def memory_of_view(path: Path, columns: int, start: int, end: int) -> int:
    """Bytes that `view` needs for a while: the samples of one scan, and twice as much for the
    copies and marks that are made of them, as measured."""
    samples = samples_in(path, start, end)
    return 3 * 8 * samples * (1 + min(columns, _columns_at_once(samples)))


def view(path: Path, columns: list[str], start: int, end: int, max_points: int) -> list[View]:
    """Samples in [start, end], plus one on each side so lines reach the plot edge.

    Signals of one group share a file, so many of them cost a single scan.
    """
    con = cursor()
    lo, hi = con.execute(
        "SELECT max(t_ns) FILTER (t_ns < $a), min(t_ns) FILTER (t_ns > $b) FROM read_parquet($p)",
        {"p": str(path), "a": start, "b": end},
    ).fetchone()
    lo, hi = (start if lo is None else lo), (end if hi is None else hi)
    first = con.execute(
        "SELECT min(file_row_number) FROM read_parquet($p, file_row_number = true) "
        "WHERE t_ns >= $a",
        {"p": str(path), "a": lo},
    ).fetchone()[0]
    result, at_once = [], _columns_at_once(samples_in(path, lo, hi))
    for i in range(0, len(columns), at_once):
        part = columns[i : i + at_once]
        selected = ", ".join(f'"{c}"::DOUBLE AS v{k}' for k, c in enumerate(part))
        data = con.execute(
            # Files are written sorted by time and DuckDB keeps their order. Sorting again
            # could swap samples that share a time stamp.
            f"SELECT t_ns, {selected} FROM read_parquet($p) WHERE t_ns BETWEEN $a AND $b",
            {"p": str(path), "a": lo, "b": hi},
        ).fetchnumpy()
        t = data["t_ns"]
        inside = int(np.count_nonzero((t >= start) & (t <= end)))
        for k in range(len(part)):
            v = np.ma.filled(data[f"v{k}"], np.nan)
            keep = display_indices(t, v, max_points)
            result.append(View(t[keep], v[keep], keep + (first or 0), inside, len(keep) < len(t)))
    return result


@dataclass
class _Index:
    file: pq.ParquetFile
    first: np.ndarray
    last: np.ndarray
    rows: np.ndarray


@lru_cache(maxsize=256)
def _index(path: Path) -> _Index:
    """Time range of each row group, from the Parquet footer. Files are immutable."""
    file = pq.ParquetFile(path, memory_map=True)
    if not file.metadata.num_rows:
        return _Index(file, np.array([]), np.array([]), np.array([], "int64"))
    groups = [file.metadata.row_group(i) for i in range(file.metadata.num_row_groups)]
    stats = [g.column(0).statistics for g in groups]
    return _Index(
        file,
        np.array([s.min for s in stats]),
        np.array([s.max for s in stats]),
        np.array([g.num_rows for g in groups]),
    )


def samples_in(path: Path, start: int, end: int) -> int:
    """At most this many are in the range."""
    index = _index(path)
    return int(index.rows[(index.first <= end) & (index.last >= start)].sum())


def extent(path: Path) -> tuple[int, int] | None:
    """Times of the first and the last sample."""
    index = _index(path)
    return (int(index.first[0]), int(index.last[-1])) if len(index.first) else None


@lru_cache(maxsize=64)
def _row_group(path: Path, column: str, i: int):
    # A fresh ParquetFile: one instance must not be read from several threads.
    table = pq.ParquetFile(path, memory_map=True).read_row_group(i, columns=["t_ns", column])
    return table["t_ns"].to_numpy(), table[column].combine_chunks()


def _sample(path: Path, column: str, i: int, k: int):
    t, v = _row_group(path, column, i)
    return int(t[k]), v[k].as_py()


@dataclass
class Probe:
    quality: str  # exact | held | nearest | interpolated | invalid | unavailable
    value: object = None
    sample_t_ns: int | None = None
    next_t_ns: int | None = None


def probe(path: Path, column: str, t: int, method: Method) -> Probe:
    """Value at time t from the full-resolution series.

    When several samples share a time stamp, the last one counts.
    """
    index = _index(path)
    if not len(index.first) or t < index.first[0] or t > index.last[-1]:
        return Probe("unavailable")
    # Last row group that starts at or before t.
    i = int(np.searchsorted(index.first, t, side="right")) - 1
    times, _ = _row_group(path, column, i)
    k = int(np.searchsorted(times, t, side="right")) - 1
    before_t, before = _sample(path, column, i, k)

    if before_t == t:
        return Probe("invalid" if _bad(before) else "exact", _clean(before), before_t)
    if method == "exact":
        return Probe("unavailable")

    if k + 1 < len(times):
        after_t, after = _sample(path, column, i, k + 1)
    else:
        after_t, after = _sample(path, column, i + 1, 0)

    if method == "linear" and isinstance(before, (int, float)):
        if _bad(before) or _bad(after):
            return Probe("invalid", None, before_t, after_t)
        ratio = (t - before_t) / (after_t - before_t)
        return Probe("interpolated", before + (after - before) * ratio, before_t, after_t)
    if method == "nearest" and after_t - t < t - before_t:
        return Probe("invalid" if _bad(after) else "nearest", _clean(after), after_t)
    quality = "nearest" if method == "nearest" else "held"
    return Probe("invalid" if _bad(before) else quality, _clean(before), before_t, after_t)


def step(path: Path, column: str, t: int, forward: bool) -> int | None:
    """Time of the next or previous valid sample."""
    pick, sign = ("min", ">") if forward else ("max", "<")
    return (
        cursor()
        .execute(
            f'SELECT {pick}(t_ns) FROM read_parquet($p) WHERE t_ns {sign} $t AND "{column}" '
            "IS NOT NULL",
            {"p": str(path), "t": t},
        )
        .fetchone()[0]
    )


def _bad(value) -> bool:
    return value is None or (isinstance(value, float) and not np.isfinite(value))


def _clean(value):
    return None if _bad(value) else value


def statistics(path: Path, columns: list[str], start: int, end: int) -> list[dict]:
    """Sample-weighted statistics over the original samples in [start, end]."""
    parts = []
    for c in columns:
        v = f'"{c}"::DOUBLE'
        ok = f"FILTER (isfinite({v}))"
        parts.append(
            f"count({v}) {ok}, min({v}) {ok}, max({v}) {ok}, avg({v}) {ok}, "
            f"sqrt(avg({v} * {v}) {ok}), stddev_pop({v}) {ok}"
        )
    row = (
        cursor()
        .execute(
            f"SELECT count(*), {', '.join(parts)} FROM read_parquet($p) "
            "WHERE t_ns BETWEEN $a AND $b",
            {"p": str(path), "a": start, "b": end},
        )
        .fetchone()
    )
    total, result = row[0], []
    for i in range(1, len(row), 6):
        valid, low, high, mean, rms, deviation = row[i : i + 6]
        result.append(
            {
                "count": valid,
                "invalid": total - valid,
                "min": low,
                "max": high,
                "mean": mean,
                "rms": rms,
                "deviation": deviation,
            }
        )
    return result


def extremes(path: Path, column: str, start: int, end: int) -> tuple[int | None, int | None]:
    """When the smallest and the largest value of [start, end] were there for the first time."""
    v = f'"{column}"::DOUBLE'
    ok = f"FILTER (isfinite({v}))"
    return (
        cursor()
        .execute(
            f"SELECT arg_min(t_ns, ({v}, t_ns)) {ok}, arg_max(t_ns, ({v}, -t_ns)) {ok} "
            "FROM read_parquet($p) WHERE t_ns BETWEEN $a AND $b",
            {"p": str(path), "a": start, "b": end},
        )
        .fetchone()
    )


def shares(path: Path, column: str, start: int, end: int, most: int) -> list[tuple[float, float]]:
    """The most common values of a state in [start, end], each with its share of the samples."""
    v = f'"{column}"::DOUBLE'
    return (
        cursor()
        .execute(
            f"SELECT {v} AS x, count(*) / sum(count(*)) OVER () AS n FROM read_parquet($p) "
            f"WHERE t_ns BETWEEN $a AND $b AND isfinite({v}) "
            "GROUP BY x ORDER BY n DESC, x LIMIT $m",
            {"p": str(path), "a": start, "b": end, "m": most},
        )
        .fetchall()
    )
