"""How long a signal had which values: the histogram of values, and the time in each state.

A value counts from its sample until the next one, like the probes with "Last sample" and
the event search. Signals that are only sent when they change are therefore right too.
"""

import math

import numpy as np

from app.processing.formula import Series

MOST_STATES = 100  # whole numbers with more values than this get bars like all others


def round_step(least: float) -> float:
    """The next larger 1, 2 or 5 times a power of ten."""
    power = 10.0 ** math.floor(math.log10(least))
    return next(m * power for m in (1, 2, 5, 10) if m * power >= least * 0.9999)


def distribution(s: Series, start: int, end: int, bars: int, states: bool) -> dict:
    """`s` has the samples in [start, end] and one more on each side, see `read_series`."""
    inside = (s.t >= start) & (s.t <= end)
    # Nobody knows how long the last sample of a recording holds.
    until = np.r_[s.t[1:], s.t[-1:]]
    time = np.maximum(np.minimum(until, end) - np.maximum(s.t, start), 0)
    used = inside | (time > 0)
    v, t, time, inside = s.v[used], s.t[used], time[used], inside[used]
    good = np.isfinite(v)
    result = {
        "samples": int(np.count_nonzero(inside & good)),
        "invalid": int(np.count_nonzero(inside & ~good)),
        "time_ns": int(time[good].sum()),
        "invalid_ns": int(time[~good].sum()),
        "kind": "values",
        "bars": [],
        **dict.fromkeys(("min", "max", "mean", "p5", "median", "p95")),
    }
    if not good.any():
        return result
    result |= _summary(v[good], time[good])
    distinct = np.unique(v[good]) if states else np.array([])
    if states and len(distinct) <= MOST_STATES:
        return result | {"kind": "states", "bars": _states(v, t, time, inside, good, distinct)}
    whole = states and bool(np.all(v[good] == np.floor(v[good])))
    return result | {"bars": _bars(v[good], time[good], inside[good], bars, whole)}


def _summary(v: np.ndarray, time: np.ndarray) -> dict:
    """Weighted with the time. Without any time, such as with one sample, every sample counts."""
    weight = time.astype("float64") if time.any() else np.ones(len(v))
    order = np.argsort(v, kind="stable")
    total = np.cumsum(weight[order])

    def part(p: float) -> float:
        return float(v[order[min(np.searchsorted(total, p * total[-1]), len(v) - 1)]])

    mean = float(np.average(v, weights=weight))
    return {
        "min": float(v.min()), "max": float(v.max()), "mean": mean,
        "p5": part(0.05), "median": part(0.5), "p95": part(0.95),
    }  # fmt: skip


def _states(v, t, time, inside, good, distinct) -> list[dict]:
    """One bar for each value, with how often and how long in one piece it was there."""
    begins = np.r_[True, (v[1:] != v[:-1])] & good  # NaN is never equal, so it ends a state
    run = np.cumsum(begins | ~good) - 1
    lasted = np.bincount(run, weights=time)
    at = np.searchsorted(distinct, np.where(good, v, distinct[0]))
    longest = np.zeros(len(distinct))
    np.maximum.at(longest, at[good], lasted[run[good]])
    n = len(distinct)
    times = np.bincount(at[good], weights=time[good], minlength=n)
    samples = np.bincount(at[good & inside], minlength=n)
    count = np.bincount(at[begins], minlength=n)
    return [
        {
            "low": float(distinct[i]),
            "high": float(distinct[i]),
            "time_ns": int(times[i]),
            "samples": int(samples[i]),
            "count": int(count[i]),
            "longest_ns": int(longest[i]),
        }
        for i in range(n)
    ]


def _bars(v, time, inside, bars: int, whole: bool) -> list[dict]:
    """Bars with round limits. Each has its lower limit, and only the last one its upper."""
    low, high = float(v.min()), float(v.max())
    if low == high:
        edges = np.array([low, high])
        at = np.zeros(len(v), "int64")
    else:
        step = round_step((high - low) / bars)
        if whole:
            step = max(step, 1.0)
        first = math.floor(low / step + 1e-9)
        n = max(math.ceil(high / step - 1e-9) - first, 1)
        digits = max(0, 1 - math.floor(math.log10(step)))
        edges = np.array([round((first + i) * step, digits) for i in range(n + 1)])
        at = np.clip(np.floor(v / step + 1e-9).astype("int64") - first, 0, n - 1)
    n = len(edges) - 1
    times = np.bincount(at, weights=time, minlength=n)
    samples = np.bincount(at[inside], minlength=n)
    return [
        {
            "low": float(edges[i]),
            "high": float(edges[i + 1]),
            "time_ns": int(times[i]),
            "samples": int(samples[i]),
        }
        for i in range(n)
    ]
