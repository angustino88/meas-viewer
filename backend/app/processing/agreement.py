"""Whether two signals say the same, such as a value inside a control unit and on the bus.

What is sent on the bus is a bit later, and a sample of each comes at another moment. So one signal
may be late, and what lasts no longer than two samples is no difference.
"""

from dataclasses import dataclass

import numpy as np

from app.processing.formula import Series, held

LATEST = 1_000_000_000  # ns that one can be late
STEP = 10_000_000  # ns between two delays that are tried
MOST_TRIED = 20_000  # samples for each of them
CLEARLY = 0.9  # a delay counts if it leaves less than this part of the difference
LEAST = 50_000_000  # ns that a difference has to last
FEWEST = 10  # values, so that their steps are those of the rounding
SHARE = 0.02  # of the range of the values, which is no difference yet


@dataclass
class Agreement:
    start_ns: int  # what both have in common
    end_ns: int
    delay_ns: int  # how much later the first one is
    largest: float  # the first one minus the second one, where they are farthest apart
    at_ns: int
    mean: float  # without a sign
    limit: float  # what is a difference
    differ_ns: int  # how long they are different in all
    differ: list[tuple[int, int]]


def compare(a: Series, b: Series, state: bool) -> Agreement | None:
    """None if they have no time in common."""
    a, b = _valid(a), _valid(b)
    if min(len(a.t), len(b.t)) < 2:
        return None
    start, end = max(a.t[0], b.t[0]), min(a.t[-1], b.t[-1])
    t = a.t[(a.t >= start) & (a.t <= end)]
    if len(t) < 2:
        return None
    delay = _delay(a, b, t, state)
    t = t[(t - delay >= b.t[0]) & (t - delay <= b.t[-1])]
    left, right = held(a, t), held(b, t - delay)
    apart = left - right
    limit = 0.0 if state else _limit(a.v)
    differs = np.abs(apart) > limit
    least = max(LEAST, 2 * int(max(np.median(np.diff(x.t)) for x in (a, b))))
    edges = np.flatnonzero(np.diff(np.concatenate(([False], differs, [False])).astype("int8")))
    ends = np.append(t, t[-1])
    runs = [(i, j) for i, j in zip(edges[::2], edges[1::2], strict=True) if ends[j] - t[i] >= least]
    # At a step, one sample can be far apart although nothing is wrong.
    counts = np.ones(len(t), bool) if differs.all() else ~differs
    if runs:
        counts[:] = False
    for i, j in runs:
        counts[i:j] = True
    at = int(np.where(counts, np.abs(apart), -1).argmax())
    return Agreement(
        start_ns=int(t[0]),
        end_ns=int(t[-1]),
        delay_ns=delay,
        largest=float(apart[at]),
        at_ns=int(t[at]),
        mean=float(np.abs(apart).mean()),
        limit=limit,
        differ_ns=sum(int(ends[j] - t[i]) for i, j in runs),
        differ=[(int(t[i]), int(ends[j])) for i, j in runs],
    )


def _valid(x: Series) -> Series:
    good = np.isfinite(x.v)
    return Series(x.t[good], x.v[good])


def _limit(v: np.ndarray) -> float:
    """Also at least one step of the value: on the bus, it is often rounded."""
    values = np.unique(v)
    step = float(np.diff(values).min()) if len(values) >= FEWEST else 0.0
    usual = SHARE * float(values[-1] - values[0])
    return max(usual, min(step, 5 * usual) * 1.01, 1e-6 * float(np.abs(values).max()))


def _delay(a: Series, b: Series, t: np.ndarray, state: bool) -> int:
    """0 if no other one is clearly better, such as when nothing changes"""
    some = t[:: len(t) // MOST_TRIED + 1]
    left = held(a, some)

    def cost(delay: int) -> float:
        there = some - delay
        inside = (there >= b.t[0]) & (there <= b.t[-1])
        if inside.sum() < len(some) / 2:
            return np.inf
        apart = np.abs(left[inside] - held(b, there[inside]))
        return float((apart > 0).mean() if state else apart.mean())

    delays = np.arange(-LATEST, LATEST + 1, STEP)
    costs = np.array([cost(int(d)) for d in delays])
    now = cost(0)
    best = costs.min()
    if not best < CLEARLY * now:
        return 0
    good = delays[costs <= best + 0.02 * (now - best)]
    return int(good[np.abs(good).argmin()])
