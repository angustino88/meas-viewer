"""How a value goes in a short time, in a few words, such as "from 52: falls to 39.8 at 66.5 s,
rises to 55.1 at 66.9 s". A range alone does not say whether a value rises or falls at a moment.

It is no curve: only the points where the value turns, and only if there are few of them."""

from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.query import series

MOST_POINTS = 8  # with the first and the last one
LOOKED_AT = 1000  # samples, with the largest and smallest ones of a longer time
# So much of the range in this time a value has to move back before it counts as a turn. Smaller
# turns are told if there are not too many of them.
TURNS = (0.15, 0.25, 0.35)


def course(path: Path, column: str, start: int, end: int) -> list[tuple[int, float]]:
    """The points where the value turns, with the first and the last one. Empty if it stays as it
    is, or goes up and down too often to say it in a few words."""
    x = series.view(path, [column], start, end, LOOKED_AT)[0]
    # The value at the start is that of the sample before it.
    first = max(int(np.searchsorted(x.t_ns, start, side="right")) - 1, 0)
    stop = int(np.searchsorted(x.t_ns, end, side="right"))
    t, v = np.maximum(x.t_ns[first:stop], start), x.values[first:stop]
    t, v = t[np.isfinite(v)], v[np.isfinite(v)]
    if len(v) < 2 or not (span := float(v.max() - v.min())):
        return []
    for part in TURNS:
        points = _turns(v, part * span)
        if len(points) <= MOST_POINTS:
            return [(int(t[i]), float(v[i])) for i in points]
    return []


def _turns(v: np.ndarray, least: float) -> list[int]:
    """The highest and lowest points with at least so much between them, in the order of time"""
    points: list[int] = []
    high = low = 0
    up: bool | None = None
    for i, x in enumerate(v.tolist()):
        if up is not False and x > v[high]:
            high = i
        if up is not True and x < v[low]:
            low = i
        if up is None and v[high] - v[low] >= least:
            up = high > low
            points.append(low if up else high)
        elif up and v[high] - x >= least:
            points.append(high)
            up, low = False, i
        elif up is False and x - v[low] >= least:
            points.append(low)
            up, high = True, i
    return [*points, high if up else low]


def told(points: list[tuple[int, float]], time: Callable[[int], str]) -> str:
    if not points:
        return ""
    parts = [
        f"{'rises' if b > a else 'falls'} to {b:.6g} at {time(t)}"
        for (_, a), (t, b) in zip(points, points[1:], strict=False)
    ]
    return f"from {points[0][1]:.6g}: {', '.join(parts)}"
