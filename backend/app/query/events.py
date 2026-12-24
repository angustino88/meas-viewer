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
    # More numbers with the same meaning, for "=" and "!="
    others: tuple[float, ...] = ()


@dataclass
class Track:
    """Where a condition becomes true (or false again), as a step function. It ends with false."""

    t: np.ndarray
    state: np.ndarray
    lasts: np.ndarray  # time of the last sample, of each signal


@dataclass
class Found:
    starts: np.ndarray
    ends: np.ndarray
    # The first time at which each event is over. That is its end, or 1 ns later if the last
    # sample of a signal still belongs to it.
    stops: np.ndarray
    # Of every condition, the signals that can make it true
    tracks: list[list[Track]]


@dataclass
class Part:
    """When one of the signals of a condition was true during the events."""

    events: np.ndarray  # positions of these events
    times: int
    total_ns: int
    first: tuple[int, int] | None  # start and end


def find(conditions: list[list[Condition]], match_all: bool, least_ns: int = 0) -> Found:
    """Every event that lasts at least `least_ns`.

    An event ends at the first sample where the conditions are no longer true, or at the last
    sample of a signal. A condition on several signals is true while one of them makes it true.
    """
    each = [_read(members) for members in conditions]
    tracks = [_any(members) for members in each]
    times = np.unique(np.concatenate([x.t for x in tracks]))
    combine = np.logical_and if match_all else np.logical_or
    state = combine.reduce([_state_at(x, times) for x in tracks])
    starts, stops = _ranges(times, state)
    # A track ends 1 ns after its last sample, so that this sample counts too.
    ends = stops - np.isin(stops, np.concatenate([x.lasts for x in tracks]) + 1)
    long_enough = ends - starts >= least_ns
    return Found(starts[long_enough], ends[long_enough], stops[long_enough], each)


def during(track: Track, found: Found) -> Part:
    """What one signal has to do with the events."""
    starts, stops = _ranges(track.t, track.state)
    # Both lists are sorted and do not overlap, so each range meets a run of events.
    first = np.searchsorted(found.stops, starts, side="right")
    count = np.maximum(np.searchsorted(found.starts, stops, side="left") - first, 0)
    mine = np.repeat(np.arange(len(starts)), count)
    if not len(mine):
        return Part(mine, 0, 0, None)
    before = np.cumsum(count) - count
    event = np.arange(len(mine)) - before[mine] + first[mine]
    begin = np.maximum(starts[mine], found.starts[event])
    end = np.minimum(stops[mine], found.stops[event])
    end = end - np.isin(end, track.lasts + 1)
    total = int((end - begin).sum())
    return Part(np.unique(event), len(mine), total, (int(begin[0]), int(end[0])))


def _ranges(times: np.ndarray, state: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # Every track ends with false, so each start has an end.
    edges = np.flatnonzero(np.diff(state, prepend=False, append=False))
    return times[edges[::2]], times[edges[1::2]]


def _state_at(track: Track, times: np.ndarray) -> np.ndarray:
    at = np.searchsorted(track.t, times, side="right") - 1
    return np.where(at < 0, False, track.state[at])  # false before the first sample


def _any(tracks: list[Track]) -> Track:
    """True while one of them is. Counts how many are, because there can be hundreds."""
    if len(tracks) == 1:
        return tracks[0]
    times, at = np.unique(np.concatenate([x.t for x in tracks]), return_inverse=True)
    change = np.concatenate([np.diff(x.state.astype("int8"), prepend=0) for x in tracks])
    active = np.cumsum(np.bincount(at, weights=change, minlength=len(times)))
    return Track(times, active > 0, np.concatenate([x.lasts for x in tracks]))


def _read(conditions: list[Condition]) -> list[Track]:
    """Signals of one file are read together, because they share their sample times."""
    files: dict[Path, list[int]] = {}
    for i, c in enumerate(conditions):
        files.setdefault(c.path, []).append(i)
    tracks: dict[int, Track] = {}
    total = 0
    for path, members in files.items():
        times, states = [[] for _ in members], [[] for _ in members]
        before, last = [False] * len(members), 0
        for t, k, state in _states(path, [conditions[i] for i in members]):
            changed = np.flatnonzero(state != np.r_[before[k], state[:-1]])
            times[k].append(t[changed])
            states[k].append(state[changed])
            before[k], last = state[-1], int(t[-1])
            total += len(changed)
            if total > MAX_CHANGES:
                raise TooManyChanges
        for k, i in enumerate(members):
            tracks[i] = Track(
                np.concatenate([*times[k], np.array([last + 1], dtype="int64")]),
                np.concatenate([*states[k], [False]]),
                np.array([last], dtype="int64"),
            )
    return [tracks[i] for i in range(len(conditions))]


def _states(
    path: Path, conditions: list[Condition]
) -> Iterator[tuple[np.ndarray, int, np.ndarray]]:
    """Sample times, the position of a condition and whether it is true there, one row group at
    a time."""
    file = pq.ParquetFile(path, memory_map=True)
    # Of several samples with one time stamp the last one counts, also across batches.
    held_t = np.array([], dtype="int64")
    held = [np.array([], dtype=bool)] * len(conditions)
    for i in range(file.metadata.num_row_groups):
        if not file.metadata.row_group(i).num_rows:
            continue
        t = np.r_[held_t, file.read_row_group(i, columns=["t_ns"])["t_ns"].to_numpy()]
        final = np.r_[t[1:] != t[:-1], False]
        some = final.any()
        for k, c in enumerate(conditions):
            # One column after the other: together, those of hundreds of signals are too large.
            column = file.read_row_group(i, columns=[c.column])[c.column].combine_chunks()
            state = np.r_[held[k], _test(column, c)]
            held[k] = state[-1:]
            if some:
                yield t[final], k, state[final]
        held_t = t[-1:]
    if len(held_t):
        for k in range(len(conditions)):
            yield held_t, k, held[k]


def _test(column: pa.Array, c: Condition) -> np.ndarray:
    if pa.types.is_boolean(column.type):
        column = pc.cast(column, pa.uint8())
    v = pc.fill_null(column, 0).to_numpy(zero_copy_only=False)
    valid = column.is_valid().to_numpy(zero_copy_only=False) & np.isfinite(v)
    if c.operator == "invalid":
        return ~valid
    x = c.value
    equal = _equal(v, x)
    for other in c.others:
        equal = equal | _equal(v, other)
    result = {
        "=": lambda: equal,
        "!=": lambda: ~equal,
        "<": lambda: (v < x) & ~equal,
        "<=": lambda: (v < x) | equal,
        ">": lambda: (v > x) & ~equal,
        ">=": lambda: (v > x) | equal,
    }[c.operator]()
    return result & valid


def _equal(v: np.ndarray, x: float) -> np.ndarray:
    # 8001 * 0.01 is not exactly 80.01, but it is what the user sees and types.
    if v.dtype.kind != "f":
        return v == x
    relative, absolute = (1e-9, 1e-12) if v.dtype.itemsize == 8 else (1e-6, 0.0)
    with np.errstate(invalid="ignore", over="ignore"):
        return np.abs(v - x) <= absolute + relative * abs(x)
