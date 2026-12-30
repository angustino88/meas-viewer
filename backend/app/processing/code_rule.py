"""Does the recording do what the code says? Compares both over the whole time.

Each condition is a step function with true, false or not known, so that something that was not
recorded, or that is missing for a while, never looks like a fault.
"""

from dataclasses import dataclass

import numpy as np

from app.processing.formula import Series

FALSE, UNKNOWN, TRUE = 0, 1, 2
GAP = 1_000_000_000  # ns. Without a value for longer than this, it is not known


@dataclass
class Steps:
    """`state` counts from `t` until the next one. Before the first one, it is not known."""

    t: np.ndarray
    state: np.ndarray


@dataclass
class Compared:
    starts: np.ndarray
    ends: np.ndarray
    more: np.ndarray  # recorded, although the code says no. Else the other way round
    short: int  # differences that a delay can explain
    same_ns: int
    different_ns: int
    unknown_ns: int
    expected: int  # how often the code says yes
    seen: int  # how often it was recorded


NOT_KNOWN = Steps(np.zeros(1, np.int64), np.array([UNKNOWN], np.int8))
ALWAYS = Steps(np.zeros(1, np.int64), np.array([TRUE], np.int8))


def cycle_of(t: np.ndarray) -> int:
    return int(np.median(np.diff(t[:1000]))) if len(t) > 1 else 0


def steps_of(s: Series) -> Steps:
    """When a condition was true"""
    if not len(s.t):
        return NOT_KNOWN
    state = np.where(np.isnan(s.v), UNKNOWN, np.where(s.v != 0, TRUE, FALSE)).astype(np.int8)
    return _shorter(np.append(s.t, s.t[-1] + max(cycle_of(s.t), 1)), np.append(state, UNKNOWN))


def there(t: np.ndarray) -> Steps:
    """True while a signal is on the bus"""
    if not len(t):
        return NOT_KNOWN
    longest = max(GAP, 10 * cycle_of(t))
    gaps = np.flatnonzero(np.diff(t) > longest)
    starts = np.append(t[0], t[gaps + 1])
    ends = np.append(t[gaps] + longest, t[-1] + max(cycle_of(t), 1))
    state = np.tile(np.array([TRUE, UNKNOWN], np.int8), len(starts))
    return Steps(np.stack([starts, ends], 1).ravel(), state)


def known_with(x: Steps, signals: list[Steps]) -> Steps:
    """Only where all of its signals are there"""
    if not signals:
        return x
    t, states = together([x, *signals])
    return _shorter(t, np.where((states[1:] == TRUE).all(axis=0), states[0], UNKNOWN))


def joined(conditions: list[Steps], match_all: bool) -> Steps:
    """One that is false decides an "and", also when another one is not known."""
    t, states = together(conditions)
    return _shorter(t, states.min(axis=0) if match_all else states.max(axis=0))


def compare(code: Steps, seen: Steps, start: int, end: int, delay: int) -> Compared:
    """`delay`: the bus tells of a decision later, so shorter differences are none."""
    t, (a, b) = together([code, seen])
    # The part to look at. Its limits are steps too.
    at = np.unique(np.clip(np.append(t, [start, end]), start, end))
    i = np.searchsorted(t, at[:-1], side="right") - 1
    a, b = (np.where(i < 0, UNKNOWN, x[i]) for x in (a, b))
    long = np.diff(at)
    known = (a != UNKNOWN) & (b != UNKNOWN)
    kind = np.where(known & (a != b), np.where(b == TRUE, 2, 1), 0)
    edges = np.flatnonzero(np.diff(kind, prepend=-1, append=-1))
    first, last = edges[:-1], edges[1:]
    differs = kind[first] > 0
    starts, ends, kinds = at[first][differs], at[last][differs], kind[first][differs]
    real = ends - starts > delay
    different = int((ends - starts)[real].sum())
    return Compared(
        starts[real], ends[real], kinds[real] == 2, int((~real).sum()),
        int(long[known].sum()) - different, different, int(long[~known].sum()),
        _times(a), _times(b),
    )  # fmt: skip


def _times(state: np.ndarray) -> int:
    return int((np.diff((state == TRUE).astype(np.int8), prepend=0) == 1).sum())


def together(each: list[Steps]) -> tuple[np.ndarray, np.ndarray]:
    t = np.unique(np.concatenate([x.t for x in each]))
    states = np.full((len(each), len(t)), UNKNOWN, np.int8)
    for row, x in zip(states, each, strict=True):
        at = np.searchsorted(x.t, t, side="right") - 1
        row[:] = np.where(at < 0, UNKNOWN, x.state[at])
    return t, states


def _shorter(t: np.ndarray, state: np.ndarray) -> Steps:
    changed = np.flatnonzero(np.diff(state, prepend=-1))
    return Steps(t[changed], state[changed])
