"""Event search: the time ranges in which conditions on signals are true.

Signals can have different sample times. As for the probes, a value counts from its
sample until the next one, so signals of different groups can be combined.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

Operator = Literal["<", "<=", "=", "!=", ">=", ">", "invalid"]
MAX_CHANGES = 5_000_000  # limits the memory of one request


class TooManyChanges(Exception):
    pass


@dataclass
class Condition:
    path: Path
    column: str
    operator: Operator
    value: float = 0.0


@dataclass
class _Track:
    """Where a condition becomes true (or false again), as a step function."""

    t: np.ndarray
    state: np.ndarray
    last: int  # time of the last sample


def search(
    conditions: list[Condition], match_all: bool, least_ns: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Start and end of every event that lasts at least `least_ns`.

    An event ends at the first sample where the conditions are no longer true, or at
    the last sample of a signal.
    """
    starts, ends, _ = spans(conditions, match_all, least_ns)
    return starts, ends


def spans(
    conditions: list[Condition], match_all: bool, least_ns: int = 0
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The same, and the first time at which each event is over.

    That is its end, or 1 ns later if the last sample of a signal still belongs to it.
    """
    tracks = [_track(c) for c in conditions]
    times = np.unique(np.concatenate([x.t for x in tracks]))
    combine = np.logical_and if match_all else np.logical_or
    state = combine.reduce([_state_at(x, times) for x in tracks])
    # Every track ends with false, so each start has an end.
    edges = np.flatnonzero(np.diff(state, prepend=False, append=False))
    starts, stops = times[edges[::2]], times[edges[1::2]]
    # A track ends 1 ns after its last sample, so that this sample counts too.
    ends = stops - np.isin(stops, [x.last + 1 for x in tracks])
    long_enough = ends - starts >= least_ns
    return starts[long_enough], ends[long_enough], stops[long_enough]


def _state_at(track: _Track, times: np.ndarray) -> np.ndarray:
    at = np.searchsorted(track.t, times, side="right") - 1
    return np.where(at < 0, False, track.state[at])  # false before the first sample


def _track(c: Condition) -> _Track:
    times, states, total = [], [], 0
    before, last = False, 0
    for t, state in _states(c):
        changed = np.flatnonzero(state != np.r_[before, state[:-1]])
        times.append(t[changed])
        states.append(state[changed])
        before, last = state[-1], int(t[-1])
        total += len(changed)
        if total > MAX_CHANGES:
            raise TooManyChanges
    end = np.array([last + 1], dtype="int64")
    return _Track(np.concatenate([*times, end]), np.concatenate([*states, [False]]), last)


def _states(c: Condition) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Sample times and whether the condition is true there, one row group at a time."""
    file = pq.ParquetFile(c.path, memory_map=True)
    # Of several samples with one time stamp the last one counts, also across batches.
    held_t, held_state = np.array([], dtype="int64"), np.array([], dtype=bool)
    for i in range(file.metadata.num_row_groups):
        if not file.metadata.row_group(i).num_rows:
            continue
        table = file.read_row_group(i, columns=["t_ns", c.column])
        t = np.r_[held_t, table["t_ns"].to_numpy()]
        state = np.r_[held_state, _test(table[c.column].combine_chunks(), c)]
        final = np.r_[t[1:] != t[:-1], False]
        held_t, held_state = t[-1:], state[-1:]
        if final.any():
            yield t[final], state[final]
    if len(held_t):
        yield held_t, held_state


def _test(column: pa.Array, c: Condition) -> np.ndarray:
    if pa.types.is_boolean(column.type):
        column = pc.cast(column, pa.uint8())
    v = pc.fill_null(column, 0).to_numpy(zero_copy_only=False)
    valid = column.is_valid().to_numpy(zero_copy_only=False) & np.isfinite(v)
    if c.operator == "invalid":
        return ~valid
    x = c.value
    # 8001 * 0.01 is not exactly 80.01, but it is what the user sees and types.
    equal = v == x
    if v.dtype.kind == "f":
        relative, absolute = (1e-9, 1e-12) if v.dtype.itemsize == 8 else (1e-6, 0.0)
        with np.errstate(invalid="ignore", over="ignore"):
            equal = np.abs(v - x) <= absolute + relative * abs(x)
    result = {
        "=": lambda: equal,
        "!=": lambda: ~equal,
        "<": lambda: (v < x) & ~equal,
        "<=": lambda: (v < x) | equal,
        ">": lambda: (v > x) & ~equal,
        ">=": lambda: (v > x) | equal,
    }[c.operator]()
    return result & valid
