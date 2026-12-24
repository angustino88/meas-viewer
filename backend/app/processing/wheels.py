"""The speed of the car from its four wheels.

All of it is for the middle of the rear axle, which is the point that follows the path. In a
curve every wheel has its own speed: the outer ones are faster, and the front ones go a longer way.
"""

from dataclasses import dataclass

import numpy as np

WHEELS = ("wheel_speed_fl", "wheel_speed_fr", "wheel_speed_rl", "wheel_speed_rr")
SIDE = {"l": 0.5, "r": -0.5}  # of the track width, the left is positive
FASTEST = 150.0  # m/s. More is a number that means "not available"
STEADY = 0.7  # m/s2. With more force on them, all wheels slip a little
SLIP, SLIP_PART = 0.25, 0.02  # m/s, and the part of the speed, by which wheels can differ
PAUSE, LONGEST = 0.3, 8.0  # s, between two slips, and of one that is looked at as a whole
SMOOTH = 0.2  # s, for the acceleration


@dataclass
class Wheels:
    speed: np.ndarray
    slips: dict[str, np.ndarray]  # whether this wheel turns faster or slower than the car drives
    each: dict[str, np.ndarray]  # the speed that each wheel alone says


def usable(there) -> bool:
    """One wheel is not enough: both of an axle are needed."""
    return any({f"wheel_speed_{a}l", f"wheel_speed_{a}r"} <= set(there) for a in "rf")


def turning(rolled: dict[str, np.ndarray], track: float) -> np.ndarray:
    """The yaw rate, from the difference of the rear wheels."""
    left, right = rolled["wheel_speed_rl"], rolled["wheel_speed_rr"]
    # Tyres are never equally large. Roads are straight most of the time, so there it shows.
    fast = (left > 8) & (right > 8)
    ratio = float(np.median(left[fast] / right[fast])) if fast.sum() > 500 else 1.0
    if not 0.97 < ratio < 1.03:
        ratio = 1.0
    return (right * np.sqrt(ratio) - left / np.sqrt(ratio)) / track


def combine(
    rolled: dict[str, np.ndarray], turn: np.ndarray, wheelbase: float, track: float, step: float
) -> Wheels:
    """`rolled` has the speeds of the wheels in m/s, at evenly spaced times, NaN if not known.

    `turn` is the yaw rate, with the other sign while the car drives backwards.
    """
    names = [x for x in WHEELS if x in rolled]
    main = [x for x in names if x[-2] == "r"]
    main = main if len(main) == 2 else [x for x in names if x[-2] == "f"]
    each = {}
    for name in names:
        v, side = rolled[name], turn * SIDE[name[-1]] * track
        if name[-2] == "f":  # steers, and moves sideways too
            v = np.sqrt(np.maximum(v**2 - (turn * wheelbase) ** 2, 0))
        each[name] = np.where(rolled[name] == 0, 0.0, v + side)
    speed = sum(each[x] for x in main) / 2
    for name in names:  # a wheel without samples does not say anything
        each[name] = np.where(np.isfinite(each[name]), each[name], speed)
    speeding = _acceleration(speed, step)
    steady = (speed > 5) & (np.abs(speeding) < STEADY)
    if steady.sum() * step > 5:
        for name in names:
            each[name] = each[name] / np.median(each[name][steady] / speed[steady])
        speed = sum(each[x] for x in main) / 2
        speeding = _acceleration(speed, step)
    all_of_them = np.array([each[x] for x in names])
    slowest, fastest = all_of_them.min(0), all_of_them.max(0)
    apart = fastest - slowest > np.maximum(SLIP, SLIP_PART * fastest)
    # A braked wheel turns too slowly, and a driven one too fast. So the other end is right.
    speed = np.where(apart, np.where(_braking(apart, speed, step), fastest, slowest), speed)
    slips = {x: apart & slipping(each[x], speed) for x in names}
    return Wheels(np.maximum(speed, 0.0), slips, each)


def slipping(wheel: np.ndarray, speed: np.ndarray) -> np.ndarray:
    return (speed > 1) & (np.abs(wheel - speed) > np.maximum(SLIP, SLIP_PART * speed))


def _braking(apart: np.ndarray, speed: np.ndarray, step: float) -> np.ndarray:
    """Whether the car gets slower while its wheels do not agree.

    The wheels cannot tell it then, because the slipping ones change their speed too. So the
    speeds before and after it are compared, when all of them agreed.
    """
    slower = _acceleration(speed, step) < 0
    edges = np.flatnonzero(np.diff(apart, prepend=False, append=False))
    first, last = edges[::2], edges[1::2]  # the sample before is first - 1, the one after is last
    if not len(first):
        return slower
    # The brake lets a wheel go again and again. This is still the same stop.
    new = np.concatenate([[True], (first[1:] - last[:-1]) * step > PAUSE])
    for a, b in zip(first[new], last[np.append(new[1:], True)], strict=True):
        if (b - a) * step <= LONGEST:
            slower[a:b] = speed[min(b, len(speed) - 1)] < speed[max(a - 1, 0)]
    return slower


def _acceleration(v: np.ndarray, step: float) -> np.ndarray:
    if len(v) < 2:
        return np.zeros(len(v))
    n = max(int(SMOOTH / step) // 2, 1)
    wide = np.concatenate([np.full(n, v[0]), v, np.full(n, v[-1])])
    return (wide[2 * n :] - wide[: -2 * n]) / (2 * n * step)
