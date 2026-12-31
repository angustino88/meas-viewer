"""Can something be the cause of something else? Both are times in a recording. This counts how they
go together, and says what a cause must not do: be missing when its effect begins, or be there all
the time when the effect is not.

It never says that something is the cause. Two effects of the same cause go together as well.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.query import contrast

LATER = 300_000_000  # ns after its effect, a cause can still begin: the bus sends both in turn
EARLIER = 1_000_000_000  # and so long before it, it can have ended
AT_FIRST = 200_000_000  # of the recording. What is there already has begun before
WHOLE = 0.9  # of the time
FEW = 0.2  # of the effects. Less can be there by chance
MOST_MISSED = 5  # times that are told

# fits: there at each beginning, and as long as the effect.
# starts: there at each beginning, but it ends before.
# partly: missing at some of them, or the effect is described too broadly.
# always: there nearly the whole time, so it does not say why just then.
# no: missing at nearly all of them. never: the effect is not in the recording
State = Literal["fits", "starts", "partly", "always", "no", "never"]


@dataclass
class Tested:
    state: State
    effects: int = 0
    met: int = 0  # effects at whose beginning it was there
    during: float = 0  # part of the time of the effects in which it was there
    share: float = 0  # part of the recording in which it was there
    causes: int = 0
    alone: int = 0  # how often it was there without the effect
    begins_ns: int | None = None  # after its effect, the middle of all. Negative: before
    missed: tuple[tuple[int, int], ...] = ()  # the first effects without it


def test(
    effects: tuple[np.ndarray, np.ndarray],
    causes: tuple[np.ndarray, np.ndarray],
    length: int,
    start: int = 0,
    end: int | None = None,
) -> Tested:
    """`start` and `end`: only effects that are there in this time. The cause is looked at in the
    whole recording."""
    a, b = contrast.joined(*contrast.events(*effects, length)) if len(effects[0]) else effects
    p, q = contrast.joined(*contrast.events(*causes, length)) if len(causes[0]) else causes
    every = a, b
    here = (b >= start) & (a <= (length if end is None else end))
    a, b = a[here], b[here]
    if not len(a):
        return Tested("never", causes=len(p))
    if not len(p):
        missed = tuple(zip(a[:MOST_MISSED].tolist(), b[:MOST_MISSED].tolist(), strict=True))
        return Tested("no", len(a), missed=missed)

    first = np.searchsorted(q, a - EARLIER)  # the first cause that has not ended long before
    there = first < len(p)
    there[there] = p[first[there]] <= a[there] + LATER
    both = _together(a, b, p, q)
    at_first = a <= AT_FIRST  # when these began, nobody has seen
    begins = [(int(p[_last_before(p, x + LATER)]), x) for x in a[there & ~at_first].tolist()]
    begun = [since - x for since, x in begins if since > AT_FIRST]
    during, share = float(both.sum() / (b - a).sum()), float((q - p).sum() / length)
    near = np.searchsorted(every[1], p - LATER)
    alone = near == len(every[0])
    alone[~alone] = every[0][near[~alone]] > q[~alone] + EARLIER
    middle = int(np.median(begun)) if begun else None
    # What comes later than its cause also ends later.
    late = min(max(-(middle or 0), LATER), EARLIER)
    with_late = _together(a, b, *contrast.joined(p, q + late))
    lasts = with_late >= WHOLE * (b - a)

    good = there & (lasts | ~at_first)
    met = int(good.sum())
    if share >= WHOLE and float((every[1] - every[0]).sum() / length) < WHOLE:
        state: State = "always"
    elif met < FEW * len(a):
        state = "no"
    elif met < len(a):
        state = "partly"
    else:
        state = "fits" if with_late.sum() >= WHOLE * (b - a).sum() else "starts"
    missed = list(zip(a[~good].tolist(), b[~good].tolist(), strict=True))[:MOST_MISSED]
    return Tested(state, len(a), met, during, share, len(p), int(alone.sum()), middle,
                  tuple(missed))  # fmt: skip


def _last_before(p: np.ndarray, at: int) -> int:
    return max(int(np.searchsorted(p, at, side="right")) - 1, 0)


def _together(a: np.ndarray, b: np.ndarray, p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """How long the causes `p` to `q` are there in each effect. Neither overlaps with another of its
    own kind."""
    before = np.r_[0, np.cumsum(q - p)]

    def until(t: np.ndarray) -> np.ndarray:
        i = np.searchsorted(p, t, side="right")
        over = np.where(i > 0, np.maximum(q[np.maximum(i - 1, 0)] - t, 0), 0)
        return before[i] - over

    return until(b) - until(a)
