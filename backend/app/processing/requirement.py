"""Is a requirement met? Each time when its situation is there, something has to be true.

This is no comparison in both directions as in code_rule.py: outside of the situation, nothing can
be wrong. And a violation counts however short it is, because "never below 11 V" is also broken by a
moment below. Only at the borders of the situation there is time, because signals come one after the
other.
"""

from dataclasses import dataclass

import numpy as np

from app.processing.code_rule import ALWAYS, FALSE, TRUE, Steps, together


@dataclass
class Checked:
    starts: np.ndarray  # of the violations
    ends: np.ndarray
    applied: int  # situations that were long enough to say something
    short: int  # and those that ended before it had to be true
    unclear: int  # situations in which it was not recorded
    unknown_ns: int
    known_ns: int


def check(when: Steps | None, must: Steps, start: int, end: int, delay: int, slack: int) -> Checked:
    """`delay`: how long it may take after the situation has begun. Without `when`, how long it may
    be untrue at a time. `slack`: so much later the end of the situation can come over the bus."""
    t, (a, b) = together([when or ALWAYS, must])
    until = np.append(t[1:], max(int(t[-1]), end) + 1)
    first, last = _runs(a == TRUE)
    of = np.zeros(len(t), np.int64)  # the situation of each part
    of[first] = 1
    of = np.cumsum(of) - 1
    begins, stops = t[first], until[last - 1]

    x, y = _runs((a == TRUE) & (b == FALSE))
    starts, ends, at = t[x], until[y - 1], of[x]
    if when is None:
        fine = ends - starts <= delay
    else:
        later = (starts > begins[at]) & (ends == stops[at]) & (ends - starts <= slack)
        fine = (ends <= begins[at] + delay) | later
    wrong = ~fine & (ends > start) & (starts < end)

    here = (stops > start) & (begins < end)
    good = np.zeros(len(first), bool)
    seen = (until > start) & (t < end) & (a == TRUE)
    good[of[seen & (b == TRUE)]] = True
    good[at[wrong]] = True
    late = np.zeros(len(first), bool)
    late[at[fine & (ends > start) & (starts < end)]] = True
    long = np.maximum(np.minimum(until, end) - np.maximum(t, start), 0)
    known = (a == FALSE) | (b == TRUE) | ((a == TRUE) & (b == FALSE))
    before = max(int(t[0]) - start, 0)  # nothing is known there
    return Checked(
        np.maximum(starts[wrong], start), np.minimum(ends[wrong], end), int((good & here).sum()),
        int((late & ~good & here).sum()), int((~late & ~good & here).sum()),
        int(long[~known].sum()) + min(before, end - start),
        int(long[known].sum()),
    )  # fmt: skip


def _runs(true: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The first part of each run, and the one after its last"""
    edges = np.diff(true.astype(np.int8), prepend=0, append=0)
    return np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
