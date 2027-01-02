"""Rows of samples: the values of several signals at the sample times of one of them."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from app.query.series import JS_SAFE_INT, _index, _row_group
from app.storage import series_file

MOST_CHANGES = 20_000_000  # samples in which changes are looked for


class TooLong(Exception):
    pass


@lru_cache(maxsize=256)
def _starts(path: Path) -> np.ndarray:
    """The number of the first row of each row group, and of the end."""
    meta = pq.read_metadata(path)
    sizes = [meta.row_group(i).num_rows for i in range(meta.num_row_groups)]
    return np.r_[0, np.cumsum(sizes, dtype="int64")].astype("int64")


@lru_cache(maxsize=8)
def _changes(path: Path, column: str) -> tuple[np.ndarray, np.ndarray]:
    """Rows and times at which the value is not the one before. The first row is one of them."""
    if _starts(path)[-1] > MOST_CHANGES:
        raise TooLong
    table = series_file.read(path, ["t_ns", column])
    v = table[column].combine_chunks()
    if not len(v):
        return np.array([], "int64"), np.array([], "int64")
    if pa.types.is_floating(v.type):
        v = pc.if_else(pc.is_finite(v), v, pa.scalar(None, v.type))
    now, before = v[1:], v[:-1]
    differs = pc.fill_null(pc.not_equal(now, before), False).to_numpy(zero_copy_only=False)
    gone = (now.is_null().to_numpy(False)) != (before.is_null().to_numpy(False))
    rows = np.flatnonzero(np.r_[True, differs | gone])
    return rows, table["t_ns"].to_numpy()[rows]


def count(path: Path, column: str, changes: bool) -> int:
    return len(_changes(path, column)[0]) if changes else int(_starts(path)[-1])


def seek(path: Path, column: str, changes: bool, t: int) -> int:
    """The last row at or before a time, or the first one."""
    if changes:
        return max(int(np.searchsorted(_changes(path, column)[1], t, side="right")) - 1, 0)
    at = _held(path, column, np.array([t]))
    return max(int(at[0]), 0)


def _held(path: Path, column: str, t: np.ndarray) -> np.ndarray:
    """The row of the last sample at or before each time, -1 where there is none."""
    index, starts = _index(path), _starts(path)
    result = np.full(len(t), -1, "int64")
    if not len(index.first):
        return result
    group = np.searchsorted(index.first, t, side="right") - 1
    for i in np.unique(group[group >= 0]):
        times, _ = _row_group(path, column, int(i))
        here = group == i
        result[here] = starts[i] + np.searchsorted(times, t[here], side="right") - 1
    return result


def _read(path: Path, column: str, rows: np.ndarray) -> tuple[np.ndarray, list]:
    """Times and values of rows, which are in the order of time. -1 is no row."""
    times, values = np.full(len(rows), -1, "int64"), [None] * len(rows)
    group = np.searchsorted(_starts(path), rows, side="right") - 1
    for i in np.unique(group[rows >= 0]):
        t, v = _row_group(path, column, int(i))
        here = np.flatnonzero((group == i) & (rows >= 0))
        at = rows[here] - _starts(path)[i]
        times[here] = t[at]
        for k, value in zip(here, v.take(pa.array(at)).to_pylist(), strict=True):
            # A JS number would silently round it.
            large = isinstance(value, int) and abs(value) > JS_SAFE_INT
            values[k] = str(value) if large else value
    return times, values


@dataclass
class Column:
    values: list  # None where it is invalid, or has no samples yet or any more
    fresh: np.ndarray  # whether the signal has a sample at exactly this time


def page(
    path: Path, column: str, changes: bool, others: list[tuple[Path, str]], offset: int, limit: int
) -> tuple[np.ndarray, list[Column]]:
    """Some rows of the table: their times, and a column for each of `others`."""
    total = count(path, column, changes)
    rows = np.arange(min(offset, total), min(offset + limit, total), dtype="int64")
    if changes:
        rows = _changes(path, column)[0][rows]
    t, _ = _read(path, column, rows)
    columns = []
    for file, name in others:
        # Of several samples at one time, those of the same message belong to their row.
        own = rows if file == path else _held(file, name, t)
        at, values = _read(file, name, own)
        if len(t) and file != path:
            ends = _index(file).last
            over = t > ends[-1] if len(ends) else np.ones(len(t), bool)
            values = [None if o else v for o, v in zip(over, values, strict=True)]
        columns.append(Column(values, at == t))
    return t, columns
