"""What signals do at a moment, compared with the time right before it."""

from dataclasses import dataclass
from itertools import batched
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from app.processing.compute import read_columns, read_series
from app.query.series import around, samples_in
from app.storage import series_file

LEAST = 0.05  # of the score. Below, it is only what the signal always does
AROUND = 300_000_000_000  # so much before and after a moment tells what a signal usually does
MOST_PLACES = 200  # there that are compared with the moment
USUAL = 0.2  # a state that begins at more of the places is nothing special
MOST_VALUES = 10_000_000  # that are read at once


@dataclass
class Change:
    before: list[float]  # the values, each once
    during: list[float]
    new: list[float]  # only during
    new_at: int  # when the first of them was there
    new_usual: float  # at how many of the places around it also begins, 0 to 1. Of the rarest one
    numbers: tuple[tuple[float, float, float], tuple[float, float, float]]  # min, max and mean
    # 0 to 1: how much of its whole range it has moved, if it does not move like this all the time
    score: float

    def told(self, part: int) -> str:
        low, high, mean = self.numbers[part]
        return f"{low:.6g}" if low == high else f"{low:.6g} to {high:.6g} (mean {mean:.6g})"


def changes(path: Path, column: str, start: int, end: int) -> tuple[np.ndarray, np.ndarray]:
    """When a state begins, with its value, or NaN for invalid. The first is that at the start."""
    x = read_series(path, column, start, end, neighbours=True)
    inside = x.t <= end
    t, v = x.t[inside], x.v[inside]
    last = np.r_[t[1:] != t[:-1], True][: len(t)]  # of samples with one time, the last one counts
    t, v = t[last], v[last]
    if not len(t):
        return t, v
    same = (v[1:] == v[:-1]) | (np.isnan(v[1:]) & np.isnan(v[:-1]))
    first = np.r_[True, ~same]
    return np.maximum(t[first], start), v[first]


def compare(path: Path, columns: list[str], before: int, start: int, end: int) -> dict[str, Change]:
    """Of signals with the same times. Those without values in one of the two times are left out."""
    low, high = around(path, min(before, start - AROUND), end + AROUND)
    whole = _ranges(path, columns)
    at_once = max(MOST_VALUES // max(samples_in(path, low, high), 1), 1)
    found = {}
    for names in batched(columns, at_once, strict=False):
        for name, x in read_columns(path, list(names), low, high).items():
            good = np.isfinite(x.v)
            if change := _change(x.t[good], x.v[good], before, start, end, whole.get(name)):
                found[name] = change
    return found


def _change(
    t: np.ndarray, v: np.ndarray, before: int, start: int, end: int, whole: float | None
) -> Change | None:
    # The last value before the time still counts there, which matters for slow signals.
    first = max(int(np.searchsorted(t, before, side="right")) - 1, 0)
    at, stop = np.searchsorted(t, start), np.searchsorted(t, end, side="right")
    old, new = v[first:at], v[at:stop]
    if not len(old) or not len(new):
        return None
    a, b = _numbers(old), _numbers(new)
    if a == b:
        return None
    moved = max(abs(p - q) for p, q in zip(a, b, strict=True))
    span = whole or float(v.max() - v.min())
    clear = min(1.0, moved / (2 * float(old.std()) + 1e-12))
    others = new[~np.isin(new, old)]
    states = list(dict.fromkeys(others.tolist()))[:20]

    # The same comparison at other places
    step = max(end - start, (int(t[-1]) - int(t[0])) // MOST_PLACES, 1)
    places = np.arange(int(t[0]) + start - before, int(t[-1]) - (end - start) + 1, step)
    p = np.searchsorted(t, places - (start - before))
    q = np.searchsorted(t, places)
    r = np.searchsorted(t, places + (end - start), side="right")
    some = (p < q) & (q < r)
    p, q, r = p[some], q[some], r[some]
    usual = new_usual = 0.0
    if len(p):
        there, then = _all_numbers(v, p, q), _all_numbers(v, q, r)
        usual = float((np.abs(there - then).max(axis=0) >= moved * (1 - 1e-9)).mean())
        begins = []
        for x in states:
            count = np.r_[0, np.cumsum(v == x)]
            begins.append(float(((count[q] == count[p]) & (count[r] > count[q])).mean()))
        new_usual = min(begins, default=0.0)
    return Change(
        before=np.unique(old).tolist(),
        during=np.unique(new).tolist(),
        new=states,
        new_at=int(t[at + np.flatnonzero(new == states[0])[0]]) if states else 0,
        new_usual=new_usual,
        numbers=(a, b),
        score=min(1.0, moved / span) * clear * (1 - usual) ** 4 if span else 0.0,
    )


def _numbers(v: np.ndarray) -> tuple[float, float, float]:
    return float(v.min()), float(v.max()), float(v.mean())


def _all_numbers(v: np.ndarray, first: np.ndarray, stop: np.ndarray) -> np.ndarray:
    """Minimum, maximum and mean of many parts, none of which is empty"""
    pairs = np.c_[first, stop].ravel()
    longer = np.r_[v, 0.0]  # a stop can be the end
    total = np.r_[0.0, np.cumsum(v)]
    return np.stack(
        [
            np.minimum.reduceat(longer, pairs)[::2],
            np.maximum.reduceat(longer, pairs)[::2],
            (total[stop] - total[first]) / (stop - first),
        ]
    )


def _ranges(path: Path, columns: list[str]) -> dict[str, float]:
    """Between the smallest and the largest value of the whole recording, from the notes in the
    file. Not every file has them."""
    meta = pq.read_metadata(path)
    at = {meta.schema.column(i).name: i for i in range(meta.num_columns)}
    found = {}
    for name in columns:
        stored = series_file.stored_name(path, name)
        parts = [
            meta.row_group(i).column(at[stored]).statistics for i in range(meta.num_row_groups)
        ]
        known = [x for x in parts if x is not None and x.has_min_max]
        if known and len(known) == len(parts):
            low, high = min(x.min for x in known), max(x.max for x in known)
            low, high = series_file.limits(path, name, float(low), float(high))
            if np.isfinite(high - low):
                found[name] = high - low
    return found
