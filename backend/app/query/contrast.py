"""Which signals are different while something happens, compared with the rest of the recording.

For each signal this finds the simple condition that is true most of the time during the events and
rarely else, such as “above 12 bar” or “is Active”. Its score is the difference of both shares, from
0 to 1. A signal that drifts, or that changes all the time, can be different by chance. So the same
events are also put at other places of the recording: if the signal is as different there, it says
nothing.

All signals are looked at, at the same moments. Between two samples, the last value counts.

What begins before the events can be their cause. But a bus sends one message after the other, so a
short time between two of them does not say which was first, see `place`.
"""

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import Literal

import numpy as np

from app.processing.compute import read_columns, read_series
from app.query.series import samples_in

INSIDE = 2000  # moments during the events
OUTSIDE = 4000
PLACES = 40  # where the events are put to see what is chance
FEW = 400  # moments there. That is enough, and much faster
OVERLAP = 0.3  # of a place with the real events. More is no other place
LEAST_PLACES = 8
LEAST = 0.5  # of the score
USUAL = 0.1  # at more of the places it is as different, so it is chance
BAND = 0.1  # so much better must a condition with two limits be than one with a single limit
FAR_FROM = 0.02, 0.98  # of the other values. Some of them are from just before the events
STATES = 12  # a signal with so few values has states, also without names
AFTER = 1_000_000_000  # ns after its last sample, a signal is not there any more
SHORTEST = 1_000_000  # ns of an event
JOINED = 200_000_000  # ns. Events with a shorter time between them are one with some noise
MOST_VALUES = 10_000_000  # that are read at once
BUS_DELAY = 100_000_000  # ns. So much later than another one, a bus can tell what was first
MOST_MOVED = 1_000_000_000  # ns. What begins so long before something else also ends before it
MOST_BLUR = 1_000_000_000  # ns. A message that is sent more seldom is one that is sent on a change
MOSTLY = 0.9  # of the events

# When a condition begins: clearly before the events, clearly after them, or so close that the bus
# cannot tell. mixed: not the same each time. Empty: nobody has seen how it began.
Place = Literal["before", "together", "after", "mixed", ""]


@dataclass(frozen=True)
class Rule:
    """`value`: a state. Else more than `low`, and not more than `high`. Without all: invalid."""

    value: float | None = None
    low: float = -math.inf
    high: float = math.inf

    @property
    def invalid(self) -> bool:
        return self.value is None and self.low == -math.inf and self.high == math.inf

    @property
    def band(self) -> bool:
        return self.low > -math.inf and self.high < math.inf

    def holds(self, v: np.ndarray) -> np.ndarray:
        if self.invalid:
            return np.isnan(v)
        return v == self.value if self.value is not None else (v > self.low) & (v <= self.high)


@dataclass
class Difference:
    rule: Rule
    inside: float  # how much of the time it is true during the events
    outside: float
    usual: float | None  # at how many other places it is as different. None: there are too few
    usually: tuple[tuple[float, float], tuple[float, float]]  # most values during them, and else

    @property
    def score(self) -> float:
        return (self.inside - self.outside) * (1 - (self.usual or 0))


@dataclass
class Moments:
    """When all signals are looked at"""

    inside: np.ndarray
    outside: np.ndarray
    places: list[np.ndarray]  # the moments during the events, moved to other places

    @property
    def every(self) -> np.ndarray:
        return np.concatenate([self.inside, self.outside, *self.places])


def events(starts: np.ndarray, ends: np.ndarray, length: int) -> tuple[np.ndarray, np.ndarray]:
    """In the recording, in order, and none within another one"""
    order = np.argsort(starts, kind="stable")
    a = np.clip(np.asarray(starts, np.int64)[order], 0, length)
    b = np.clip(np.maximum(np.asarray(ends, np.int64)[order], a + SHORTEST), 0, length)
    b = np.maximum.accumulate(b)
    first = np.r_[True, a[1:] > b[:-1]][: len(a)]
    last = np.r_[first[1:], True][: len(a)]
    a, b = a[first], b[last]
    return a[b > a], b[b > a]


def joined(starts: np.ndarray, ends: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Of `events`: a value that is close to its limit crosses it many times. To count the events,
    and to say what begins before them, this is one."""
    apart = starts[1:] - ends[:-1] >= JOINED
    return starts[np.r_[True, apart]], ends[np.r_[apart, True]]


def moments(starts: np.ndarray, ends: np.ndarray, length: int) -> Moments:
    """Of `events`. Each moment stands for the same part of the time."""
    middle = (starts + ends) // 2
    inside = _spread(starts, ends, INSIDE)
    # Short events between two moments would be missed.
    missed = np.searchsorted(inside, starts) == np.searchsorted(inside, ends, side="right")
    inside = np.sort(np.r_[inside, middle[missed][:: max(len(middle) // INSIDE, 1)]])
    outside = _spread(np.r_[0, ends], np.r_[starts, length], OUTSIDE)
    few = inside[:: max(len(inside) // FEW, 1)]
    places = []
    for i in range(1, PLACES + 1):
        there = (few + length * i // (PLACES + 1)) % length
        if _during(there, starts, ends).mean() <= OVERLAP:
            places.append(there)
    return Moments(inside, outside, places)


def _spread(starts: np.ndarray, ends: np.ndarray, count: int) -> np.ndarray:
    before = np.r_[0, np.cumsum(ends - starts)]
    if not before[-1]:
        return np.empty(0, np.int64)
    at = ((np.arange(count) + 0.5) * before[-1] / count).astype(np.int64)
    i = np.searchsorted(before, at, side="right") - 1
    return starts[i] + at - before[i]


def _during(t: np.ndarray, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
    i = np.searchsorted(starts, t, side="right") - 1
    return (i >= 0) & (t < ends[np.maximum(i, 0)])


def compare(
    path: Path, columns: Collection[str], states: Collection[str], at: Moments
) -> dict[str, Difference]:
    """Of signals with the same times. `states`: those whose numbers are only names."""
    every = at.every
    n, m = len(at.inside), len(at.inside) + len(at.outside)
    begin, end = int(every.min()), int(every.max())
    at_once = max(MOST_VALUES // max(samples_in(path, 0, end), 1), 1)
    found = {}
    for names in batched(columns, at_once, strict=False):
        rows = None
        for name, x in read_columns(path, list(names), min(begin, 0), end).items():
            if rows is None:
                if not len(x.t):
                    return found
                rows = np.searchsorted(x.t, every, side="right") - 1
                there = (rows >= 0) & (every <= x.t[-1] + AFTER)
            v = x.v[rows]
            if there[:n].mean() < 0.5 or there[n:m].mean() < 0.5:
                break  # of all signals here
            inside, outside = v[:n][there[:n]], v[n:m][there[n:m]]
            best = _best(inside, outside, name in states)
            if best is None or best[1] - best[2] < LEAST:
                continue
            usual = _usual(v[m:], there[m:], len(at.places), inside, outside, name in states)
            if usual and name not in states and _far(best[0], inside, outside):
                usual = 0.0
            if usual is None or usual <= USUAL:
                most = _most_values(inside), _most_values(outside)
                found[name] = Difference(*best, usual, most)
    return found


def _usual(
    v: np.ndarray, there: np.ndarray, places: int, inside: np.ndarray, outside: np.ndarray,
    state: bool,
) -> float | None:  # fmt: skip
    if places < LEAST_PLACES:
        return None
    few_in = inside[:: max(len(inside) // FEW, 1)]
    few_out = outside[:: max(len(outside) // (2 * FEW), 1)]
    real = _best(few_in, few_out, state)
    wanted = real[1] - real[2] if real else 0.0
    as_much, looked = 0, 0
    for x, here in zip(np.split(v, places), np.split(there, places), strict=True):
        if here.mean() < 0.5:
            continue
        looked += 1
        other = _best(x[here], few_out, state)
        as_much += other is not None and other[1] - other[2] >= wanted * 0.95
    return as_much / looked if looked >= LEAST_PLACES else None


def _far(rule: Rule, inside: np.ndarray, outside: np.ndarray) -> bool:
    """A temperature that moves slowly has values of its own at each time, so this alone is chance.
    It is none when they are far away from all others: farther than these are from each other."""
    good, usual = inside[rule.holds(inside)], outside[~np.isnan(outside)]
    if rule.invalid or rule.band or len(good) < 2 or len(usual) < 2:
        return False
    low, high = np.quantile(usual, FAR_FROM)
    return bool(max(np.median(good) - high, low - np.median(good)) > high - low > 0)


def _best(a: np.ndarray, b: np.ndarray, state: bool) -> tuple[Rule, float, float] | None:
    """The condition that is true more often in `a` than in `b`, with both shares"""
    if not len(a) or not len(b):
        return None
    good_a, good_b = a[~np.isnan(a)], b[~np.isnan(b)]
    found = [(Rule(), 1 - len(good_a) / len(a), 1 - len(good_b) / len(b))]
    if len(good_a) and len(good_b):
        values = np.unique(np.r_[good_a, good_b])
        if len(values) > 1 and (state or len(values) <= STATES):
            in_a = np.bincount(np.searchsorted(values, good_a), minlength=len(values)) / len(a)
            in_b = np.bincount(np.searchsorted(values, good_b), minlength=len(values)) / len(b)
            i = int(np.argmax(in_a - in_b))
            found.append((Rule(value=float(values[i])), float(in_a[i]), float(in_b[i])))
        elif len(values) > 1:
            found.append(_limits(np.sort(good_a), np.sort(good_b), values))
    return max(found, key=lambda x: x[1] - x[2])


def _limits(a: np.ndarray, b: np.ndarray, values: np.ndarray) -> tuple[Rule, float, float]:
    """Which part of the values is best: with one limit, or with two if that is much better"""
    of_a = np.r_[0, np.searchsorted(a, values, side="right") / len(a)]
    of_b = np.r_[0, np.searchsorted(b, values, side="right") / len(b)]
    more = of_a - of_b  # up to each value. At both ends it is 0
    low, high = int(np.argmin(more)), int(np.argmax(more))
    lowest = np.minimum.accumulate(more)
    to = int(np.argmax(more - lowest))
    since = int(np.argmin(more[: to + 1]))
    one = (low, len(values)) if -more[low] > more[high] else (0, high)
    if more[to] - more[since] > more[one[1]] - more[one[0]] + BAND:
        one = since, to

    def limit(i: int) -> float:
        return float((values[i - 1] + values[i]) / 2)

    rule = Rule(
        low=limit(one[0]) if one[0] else -math.inf,
        high=limit(one[1]) if one[1] < len(values) else math.inf,
    )
    return rule, float(of_a[one[1]] - of_a[one[0]]), float(of_b[one[1]] - of_b[one[0]])


def _most_values(v: np.ndarray) -> tuple[float, float]:
    """Without the 5% at both ends, because one wrong value says nothing"""
    good = v[~np.isnan(v)]
    if not len(good):
        return math.nan, math.nan
    low, high = np.quantile(good, [0.05, 0.95], method="nearest")
    return float(low), float(high)


@dataclass
class Order:
    count: int  # events in which the condition is true at least for a moment
    after: list[int]  # ns after the beginning of each it has begun. Negative: before
    cycle: int = 0  # ns between two samples of its signal
    # Part of the time without the events in which it is true. What it is just before them, or while
    # it is the first to end, does not speak against a cause.
    alone: float = 0


def cycle(t: np.ndarray) -> int:
    """How long something can have been true before the bus tells it"""
    return min(int(np.median(np.diff(t))), MOST_BLUR) if len(t) > 1 else 0


def place(after: Sequence[int], of_events: int = 0, own: int = 0) -> Place:
    """Of the times of an `Order`. `of_events` and `own`: the cycles of the signals that the events
    were found with, and of the one with the condition. The events can have begun one cycle before
    they were seen, and so can the condition."""
    if not len(after):
        return ""
    t = np.asarray(after)
    first, last = -max(BUS_DELAY, of_events), max(BUS_DELAY, own)
    if (t < first).mean() >= MOSTLY:
        return "before"
    if (t > last).mean() >= MOSTLY:
        return "after"
    return "together" if first <= np.median(t) <= last else "mixed"


def overlap(a: np.ndarray, b: np.ndarray, p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """How long the times `p` to `q` are there in each of `a` to `b`. Neither overlaps with another
    of its own kind."""
    before = np.r_[0, np.cumsum(q - p)]

    def until(t: np.ndarray) -> np.ndarray:
        i = np.searchsorted(p, t, side="right")
        over = np.where(i > 0, np.maximum(q[np.maximum(i - 1, 0)] - t, 0), 0)
        return before[i] - over

    return until(b) - until(a)


def order(
    path: Path, column: str, rule: Rule, starts: np.ndarray, ends: np.ndarray, length: int
) -> Order:
    """An event that has begun with the recording, or a condition that was true from the first
    sample on, does not say which of both was first."""
    x = read_series(path, column)
    if not len(x.t):
        return Order(0, [])
    holds = rule.holds(x.v)
    begins = np.flatnonzero(np.r_[holds[0], holds[1:] & ~holds[:-1]])
    stops = np.flatnonzero(np.r_[holds[:-1] & ~holds[1:], False]) + 1
    since = x.t[begins]
    until = np.r_[x.t[stops], np.full(len(begins) - len(stops), x.t[-1] + AFTER)]
    count, after = 0, []
    for start, end in zip(starts.tolist(), ends.tolist(), strict=True):
        i = int(np.searchsorted(until, start, side="right"))  # the first that ends after it begins
        if i == len(since) or since[i] >= end:
            continue
        count += 1
        if start > 0 and begins[i] > 0:
            after.append(int(since[i]) - start)
    if not len(since):
        return Order(count, after, cycle(x.t))
    earlier = min(max(-int(np.median(after)) if after else 0, 0), MOST_MOVED)
    a, b = joined(np.maximum(starts - earlier, 0), ends)
    without = int((until - since).sum() - overlap(a, b, since, until).sum())
    rest = max(length - int((b - a).sum()), 1)
    return Order(count, after, cycle(x.t), min(without / rest, 1))
