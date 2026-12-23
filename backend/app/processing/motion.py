"""The movement of the vehicle from its own signals, for the view from above.

x is to the right, y is up, both in metres. Angles are in radians and grow to the left, as in
ISO 8855. All inputs are original samples in SI units.
"""

from dataclasses import dataclass, field

import numpy as np

from app.processing.formula import Series, held

NS = 1e9
STEP = 0.02  # s between two calculated positions
MOST_STEPS = 1_000_000  # a longer recording gets longer steps
GAP = 1.0  # s without a valid sample, after which nobody knows how the car moved
GAP_GPS = 5.0
STILL = 0.1  # m/s
STILL_FOR = 1.0  # s
SETTLE = 0.3  # s after stopping and before driving, in which the car still rocks
MOST_OFFSET = np.radians(3)  # more is no error of a sensor
EARTH = 6_371_000.0  # m


@dataclass
class Inputs:
    speed: Series | None = None
    yaw_rate: Series | None = None
    steering: Series | None = None  # at the wheels on the road
    latitude: Series | None = None
    longitude: Series | None = None
    reverse: Series | None = None  # 1 while driving backwards
    wheelbase: float = 2.7


@dataclass
class Motion:
    method: str  # gps | yaw_rate | steering | straight
    t_ns: np.ndarray
    x: np.ndarray  # NaN where the movement is not known
    y: np.ndarray
    heading: np.ndarray
    offsets: list[float] = field(default_factory=list)  # of the yaw rate, one for each stop
    gaps: int = 0


def methods(i: Inputs) -> list[str]:
    """How the path can be calculated, the best one first."""
    found = ["gps"] if i.latitude and i.longitude else []
    if i.speed:
        found += [name for name in ("yaw_rate", "steering") if getattr(i, name)]
        found += ["straight"]
    return found


def calculate(i: Inputs, method: str) -> Motion:
    if method == "gps":
        return _from_gps(i)
    t = _grid(i.speed.t)
    v, known = _at(i.speed, t, GAP)
    if i.reverse:
        v = np.where(held(i.reverse, t) == 1, -np.abs(v), v)
    turn, offsets = np.zeros(len(t)), []
    if method == "yaw_rate":
        turn, sure = _at(i.yaw_rate, t, GAP)
        offset, offsets = _offset(t, v, turn, known & sure)
        turn, known = turn - offset, known & sure
    elif method == "steering":
        angle, sure = _at(i.steering, t, GAP)
        turn, known = v * np.tan(np.clip(angle, -1.2, 1.2)) / i.wheelbase, known & sure
    v, turn = np.where(known, v, 0.0), np.where(known, turn, 0.0)
    dt = np.diff(t) / NS
    heading = np.pi / 2 + _sum((turn[1:] + turn[:-1]) / 2 * dt)
    way, middle = (v[1:] + v[:-1]) / 2 * dt, (heading[1:] + heading[:-1]) / 2
    x, y = _sum(way * np.cos(middle)), _sum(way * np.sin(middle))
    return _motion(method, t, x, y, heading, known, offsets)


def _motion(method, t, x, y, heading, known, offsets=None) -> Motion:
    gaps = int(np.count_nonzero(np.diff(known.astype("int8")) == -1))
    # Before the first and after the last position there is nothing, which is no gap.
    if len(known) and not known[-1] and gaps:
        gaps -= 1
    x, y = np.where(known, x, np.nan), np.where(known, y, np.nan)
    return Motion(method, t, x, y, heading, offsets or [], gaps)


def _sum(steps: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(steps)])


def _grid(t: np.ndarray) -> np.ndarray:
    length = (t[-1] - t[0]) / NS
    step = max(STEP, length / MOST_STEPS)
    return t[0] + np.round(np.arange(int(length / step) + 1) * step * NS).astype("int64")


def _at(s: Series, t: np.ndarray, gap: float) -> tuple[np.ndarray, np.ndarray]:
    """Values between the samples, and whether there are samples close enough."""
    good = np.isfinite(s.v)
    ts, vs = s.t[good], s.v[good]
    if not len(ts):
        return np.zeros(len(t)), np.zeros(len(t), bool)
    period = float(np.median(np.diff(ts))) if len(ts) > 1 else 0.0
    limit = max(gap * NS, 3 * period)
    after = np.searchsorted(ts, t)
    before = np.maximum(after - 1, 0)
    after = np.minimum(after, len(ts) - 1)
    # Messages do not start at the same time, so the first value counts a little earlier too.
    away = np.where(t < ts[0], ts[0] - t, np.where(t > ts[-1], t - ts[-1], ts[after] - ts[before]))
    return np.interp(t, ts, vs), away <= limit


def _offset(t, v, turn, known) -> tuple[np.ndarray, list[float]]:
    """What the sensor says while the car stands, when the true yaw rate is 0."""
    still = known & (np.abs(v) < STILL)
    edges = np.flatnonzero(np.diff(still, prepend=False, append=False))
    times, offsets = [], []
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        if (t[b - 1] - t[a]) / NS < STILL_FOR:
            continue
        first, last = np.searchsorted(t, [t[a] + SETTLE * NS, t[b - 1] - SETTLE * NS])
        if last <= first:
            continue
        offset = float(np.median(turn[first:last]))
        if abs(offset) <= MOST_OFFSET:
            times.append((t[a] + t[b - 1]) / 2)
            offsets.append(offset)
    if not offsets:
        return np.zeros(len(t)), []
    return np.interp(t, times, offsets), offsets


def _fixes(i: Inputs) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The times at which a new position came. On a bus the last one is often repeated."""
    t, lat = i.latitude.t, i.latitude.v
    lon = _nearest(i.longitude, t)
    good = (np.abs(lat) <= 90) & (np.abs(lon) <= 180) & ((lat != 0) | (lon != 0))
    t, lat, lon = t[good], lat[good], lon[good]
    if not len(t):
        raise ValueError("The GPS signals have no valid position in this recording.")
    new = np.concatenate([[True], (np.diff(lat) != 0) | (np.diff(lon) != 0)])
    changes = np.flatnonzero(new)
    if len(changes) > 1:
        usual = np.median(np.diff(t[changes]))
        # When the same position comes for longer, the car stands there until the next one.
        # Without these samples it would creep to the next position all the time.
        k = np.cumsum(new) - 1
        ends = np.append(t[changes[1:]], t[-1] + 2 * usual)
        new |= (ends[k] - t[changes][k] > 1.5 * usual) & (ends[k] - t >= usual)
    else:
        new[:] = True
    return t[new], lat[new], lon[new]


def _nearest(s: Series, t: np.ndarray) -> np.ndarray:
    """The sample closest in time: latitude and longitude can come in two messages."""
    if not len(s.t):
        return np.full(len(t), np.nan)
    after = np.minimum(np.searchsorted(s.t, t), len(s.t) - 1)
    before = np.maximum(after - 1, 0)
    return s.v[np.where(np.abs(s.t[after] - t) < np.abs(t - s.t[before]), after, before)]


def _from_gps(i: Inputs) -> Motion:
    ts, lat, lon = _fixes(i)
    # Flat around the first position. Over 100 km this is wrong by less than the drawn car.
    px = np.radians(lon - lon[0]) * EARTH * np.cos(np.radians(lat[0]))
    py = np.radians(lat - lat[0]) * EARTH
    t = _grid(ts)
    x, known = _at(Series(ts, px), t, GAP_GPS)
    y, _ = _at(Series(ts, py), t, GAP_GPS)
    # The course, from positions that are far enough apart to tell a direction.
    kept = [0]
    for k in range(1, len(ts)):
        if np.hypot(px[k] - px[kept[-1]], py[k] - py[kept[-1]]) >= 1.5:
            kept.append(k)
    if len(kept) < 2:
        return _motion("gps", t, x, y, np.full(len(t), np.pi / 2), known)
    kept = np.array(kept)
    course = np.arctan2(np.diff(py[kept]), np.diff(px[kept]))
    # After a stop, the way between two positions belongs to the second one.
    at = np.maximum((ts[kept[1:]] + ts[kept[:-1]]) // 2, ts[kept[1:]] - int(NS))
    if i.reverse:
        course = course + np.pi * (held(i.reverse, ts[kept[1:]]) == 1)
    return _motion("gps", t, x, y, np.interp(t, at, np.unwrap(course)), known)
