"""The speed while the wheels do not say it, from the acceleration of the car.

When all four wheels slip in the same way, they still agree, and nobody can see it from them alone.
And many of them send 0 while the car still rolls slowly. An acceleration sensor does not depend on
the tyres. But it also measures hills, and its error grows with time. So it is only used for these
moments, and starts and ends with the speed of the wheels.
"""

from dataclasses import dataclass

import numpy as np

HARD = 2.5  # m/s2. With more, tyres can slip
APART = 0.7  # m/s2, by which the wheels and the sensor can differ
BEFORE, AFTER = 0.3, 0.5  # s around these moments
LONGEST = 12.0  # s. After that, the error of the sensor is too large
CALM = 4.0  # s before and after, in which the slope of the road is measured
SMOOTH = 0.3  # s
WRONG, WRONG_PART = 0.15, 0.015  # m/s, and the part of the speed. Less can be the sensor itself
CUT, CUT_MOST = 0.3, 1.5  # m/s, from which wheels jump to 0
ROLLS = 3.0  # s, in which the car stops then
FITS = (0.7, 1.4)  # how large its changes are, compared with those of the wheels
FAST = 8.0  # m/s
SLOWEST = 3.0  # m/s. Below, a small error to the side would be a sharp curve


@dataclass
class Corrected:
    speed: np.ndarray
    used: np.ndarray  # where the speed comes from the acceleration
    problem: str = ""  # turned: the other sign is right. wrong: it does not fit, and is not used


def _mean(v: np.ndarray, n: int, weight: np.ndarray | None = None) -> np.ndarray:
    """Over n samples to both sides, NaN without any weight."""
    weight = np.ones(len(v)) if weight is None else weight.astype("float64")
    ends = np.arange(len(v))
    low, high = np.maximum(ends - n, 0), np.minimum(ends + n + 1, len(v))
    sums = [np.concatenate([[0.0], np.cumsum(x)]) for x in (np.where(weight > 0, v, 0), weight)]
    total, count = (x[high] - x[low] for x in sums)
    return np.where(count > 0, total / np.maximum(count, 1), np.nan)


def _fill(v: np.ndarray) -> np.ndarray:
    good = np.flatnonzero(np.isfinite(v))
    return np.interp(np.arange(len(v)), good, v[good]) if len(good) else np.zeros(len(v))


def _wider(on: np.ndarray, before: int, after: int) -> np.ndarray:
    ends = np.arange(len(on))
    total = np.concatenate([[0], np.cumsum(on)])
    return total[np.minimum(ends + before + 1, len(on))] > total[np.maximum(ends - after, 0)]


def _parts(on: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(on, prepend=False, append=False))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def fit(changes: np.ndarray, measured: np.ndarray, step: float, good: np.ndarray) -> float | None:
    """measured / changes, from their ups and downs. None when there are too few of them."""
    n = max(round(CALM / step), 1)
    a, b = (x - _fill(_mean(x, n, good)) for x in (changes, measured))
    a, b = a[good], b[good]
    if len(a) * step < 5 or a.std() < 0.15:
        return None
    return float((a * b).sum() / (a * a).sum())


def _jumps(v: np.ndarray, known: np.ndarray, step: float) -> list[tuple[int, int, int]]:
    """Where the wheels jump to 0 or from 0 while the car rolls slowly.

    The sample outside, the direction to the zeros, and how many zeros there are.
    """
    found, size = [], np.abs(v)
    back = max(round(0.1 / step), 3)
    for i, k in _parts(known & (size < 1e-3)):
        for edge, way in ((i - 1, 1), (k, -1)):
            if not 0 <= edge < len(v):
                continue
            # Between two samples of the wheels there can be a value in the middle of the jump.
            near = np.arange(edge, edge - way * back, -way)
            near = near[(near >= 0) & (near < len(v))]
            outside = int(near[:2][np.argmax(size[near[:2]])])
            # Wheels that lock at a higher speed get to 0 fast too, but not from a slow one.
            if size[outside] > CUT and size[near].max() < CUT_MOST:
                found.append((outside, way, k - i + abs(outside - edge)))
    return found


def correct(v: np.ndarray, known: np.ndarray, a: np.ndarray, there: np.ndarray, step: float
            ) -> Corrected:  # fmt: skip
    """`v` is less than 0 backwards. `known` and `there` say where the two of them are known."""
    nothing = np.zeros(len(v), bool)
    good = known & there
    if len(v) < 3 or not good.any():
        return Corrected(v, nothing)
    n = max(round(SMOOTH / step / 2), 1)
    slow = np.nan_to_num(_mean(a, n, there))
    changes = np.nan_to_num(_mean(np.gradient(np.where(known, v, 0.0), step), n, known))
    ordinary = good & (np.abs(changes) < HARD) & (np.abs(v) > CUT)
    # In a short recording of one hard stop, there is nothing else to compare.
    size, problem = fit(changes, slow, step, ordinary) or fit(changes, slow, step, good), ""
    if size is None:  # nobody knows whether the sensor is right
        return Corrected(v, nothing)
    if size < 0:
        a, slow, size, problem = -a, -slow, -size, "turned"
    if not FITS[0] < size < FITS[1]:
        return Corrected(v, nothing, "wrong")

    speed, used = np.where(known, v, 0.0), nothing.copy()
    jumps, rolls = _jumps(speed, known, step), round(ROLLS / step)
    near = nothing.copy()
    for edge, way, zeros in jumps:
        ends = sorted((edge - way * 2 * n, edge + way * min(rolls, zeros)))
        near[max(ends[0], 0) : ends[1] + 1] = True

    calm, doubt = round(CALM / step), near
    for _ in range(3):  # the slope is better known when the doubtful moments are left out
        slope = _fill(_mean(slow - changes, calm, good & ~doubt))
        apart = np.abs(changes - (slow - slope)) > APART
        doubt = (np.abs(slow - slope) > HARD) | (apart & ~near)
        doubt = (_wider(doubt, round(BEFORE / step), round(AFTER / step)) & good) | near
    summed = np.concatenate([[0.0], np.cumsum((a - slope)[:-1] * step)])

    for edge, way, zeros in jumps:  # until the car stands, or since it moves again
        at = edge + way * np.arange(min(rolls, zeros) + 1)
        if not good[at].all():
            continue
        sign = np.sign(speed[edge])
        rest = abs(speed[edge]) + sign * (summed[at] - summed[edge])
        stands = np.flatnonzero(rest <= 0)
        end = int(stands[0]) if len(stands) else int(np.argmin(rest))
        if end:
            rest = rest[: end + 1] - max(rest[end], 0) * np.linspace(0, 1, end + 1)
            speed[at[1 : end + 1]] = sign * np.maximum(rest[1:], 0)
            used[at[1:end]] = True

    for i, k in _parts(doubt):
        first, last = i - 1, k
        if first < 0 or last >= len(v) or (k - i) * step > LONGEST:
            continue
        if not good[first : last + 1].all():
            continue
        way = summed[first : last + 1] - summed[first]
        # The error of the sensor is the same all the time, so it is spread evenly.
        way += speed[first] + (speed[last] - speed[first] - way[-1]) * np.linspace(0, 1, len(way))
        if speed[first] * speed[last] >= 0:  # it does not turn round within this time
            sign = np.sign(speed[first] + speed[last]) or 1.0
            way = np.maximum(way * sign, 0) * sign
        off = np.abs(way - speed[first : last + 1])
        if (off > np.maximum(WRONG, WRONG_PART * np.abs(way))).sum() * step >= 0.1:
            speed[first : last + 1], used[i:k] = way, True
    return Corrected(np.where(known, speed, v), used, problem)


def turning(v: np.ndarray, side: np.ndarray, step: float) -> np.ndarray:
    """The yaw rate from the acceleration to the side: it is speed * yaw rate.

    Roads are straight most of the time. What the sensor shows there is its own error, and the
    slope of the road to the side.
    """
    fast = np.abs(v) > FAST
    error = float(np.median(side[fast])) if fast.sum() * step > 10 else 0.0
    return np.where(np.abs(v) > SLOWEST, (side - error) / np.where(v == 0, 1, v), 0.0)
