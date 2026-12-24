"""The movement of the vehicle from its own signals, for the view from above.

x is to the right, y is up, both in metres. Angles are in radians and grow to the left, as in
ISO 8855. All inputs are original samples in SI units.
"""

from dataclasses import dataclass, field, replace

import numpy as np

from app.processing import acceleration, fusion, wheels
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
    acceleration_x: Series | None = None  # ahead, less than 0 while braking forwards
    acceleration_y: Series | None = None  # to the left
    wheels: dict[str, Series] = field(default_factory=dict)  # by the names in wheels.WHEELS
    from_wheels: bool = True  # the speed, if there are wheels
    wheelbase: float = 2.7
    track: float = 1.55  # m between the left and the right wheel


@dataclass
class Motion:
    method: str  # all | gps | yaw_rate | wheels | lateral | steering | straight
    t_ns: np.ndarray
    x: np.ndarray  # NaN where the movement is not known
    y: np.ndarray
    heading: np.ndarray
    offsets: list[float] = field(default_factory=list)  # of the yaw rate, one for each stop
    gaps: int = 0
    speed: np.ndarray | None = None  # m/s of the middle of the rear axle, less than 0 backwards
    slips: dict[str, np.ndarray] = field(default_factory=dict)
    scale: float | None = None  # true speed / speed of the signals, measured with GPS
    mirrored: bool = False  # GPS says that the yaw rate has the other sign
    helped: float | None = None  # s in which the speed is from the acceleration. None: not used
    problems: dict[str, str] = field(default_factory=dict)  # of the accelerations, by their name


def methods(i: Inputs) -> list[str]:
    """How the path can be calculated, the best one first."""
    gps = bool(i.latitude and i.longitude)
    moves = bool(i.speed) or wheels.usable(i.wheels)
    turns = _turns(i) if moves else []
    found = ["all"] if gps and turns else []
    found += ["gps"] if gps else []
    return found + turns + (["straight"] if moves else [])


def _turns(i: Inputs) -> list[str]:
    rear = {"wheel_speed_rl", "wheel_speed_rr"} <= set(i.wheels)
    there = {
        "yaw_rate": i.yaw_rate, "wheels": rear, "lateral": i.acceleration_y,
        "steering": i.steering,
    }  # fmt: skip
    return [name for name, x in there.items() if x]


def calculate(i: Inputs, method: str) -> Motion:
    if method == "gps":
        return _from_gps(i)
    turns = _turns(i)
    by = method if method in turns else turns[0] if turns else "straight"
    t, v, turn, known, sure, offsets, slips, about = _own(i, by)
    if method == "all":
        found = _from_all(i, t, v, turn, known & sure, offsets, slips)
        return replace(found, **about)
    if method == "straight":
        turn = np.zeros(len(t))
    else:
        known = known & sure
    v, turn = np.where(known, v, 0.0), np.where(known, turn, 0.0)
    dt = np.diff(t) / NS
    heading = np.pi / 2 + _sum((turn[1:] + turn[:-1]) / 2 * dt)
    way, middle = (v[1:] + v[:-1]) / 2 * dt, (heading[1:] + heading[:-1]) / 2
    x, y = _sum(way * np.cos(middle)), _sum(way * np.sin(middle))
    found = _motion(method, t, x, y, heading, known, offsets if method == "yaw_rate" else [])
    found.speed, found.slips = np.where(known, v, np.nan), slips
    return replace(found, **about)


def _own(i: Inputs, by: str) -> tuple:
    """Speed and yaw rate from the sensors of the car, and where they are known."""
    from_wheels = wheels.usable(i.wheels) and (i.from_wheels or not i.speed)
    axle = "r" if {"wheel_speed_rl", "wheel_speed_rr"} <= set(i.wheels) else "f"
    main = i.wheels[f"wheel_speed_{axle}l"] if from_wheels else i.speed
    t = _grid(main.t)
    rolled, there = {}, {}
    for name, s in i.wheels.items():
        good = np.abs(s.v) < wheels.FASTEST  # everything else means "not available"
        v, there[name] = _at(Series(s.t, np.where(good, np.abs(s.v), np.nan)), t, GAP)
        rolled[name] = np.where(there[name], v, np.nan)
    back = held(i.reverse, t) == 1 if i.reverse else np.zeros(len(t), bool)
    sign = np.where(back, -1.0, 1.0)
    if from_wheels:
        pair = [f"wheel_speed_{axle}l", f"wheel_speed_{axle}r"]
        known = there[pair[0]] & there[pair[1]]
        v = np.nan_to_num(rolled[pair[0]] + rolled[pair[1]]) / 2
    else:
        v, known = _at(i.speed, t, GAP)
        sign = np.where(back, -np.sign(v), 1.0)  # can be less than 0 backwards already

    turn, sure, offsets = np.zeros(len(t)), np.ones(len(t), bool), []
    if by == "yaw_rate":
        turn, sure = _at(i.yaw_rate, t, GAP)
        offset, offsets = _offset(t, v, turn, known & sure)
        turn = turn - offset
    elif by == "wheels":
        sure = there["wheel_speed_rl"] & there["wheel_speed_rr"]
        turn = np.nan_to_num(wheels.turning(rolled, i.track)) * np.where(back, -1.0, 1.0)
    elif by == "steering":
        bend, sure = _bend(i, t)
        turn = v * sign * bend
    elif by == "lateral":
        turn, sure = _from_the_side(i, t, v * sign)
    slips, each = {}, {}
    if from_wheels:
        found = wheels.combine(
            rolled, np.where(sure, turn, 0.0) * sign, i.wheelbase, i.track, _step(t)
        )
        v, slips, each = np.nan_to_num(found.speed), found.slips, found.each
    v, about = _with_acceleration(i, t, v * sign, known, slips, each)
    if by == "steering":
        turn = v * bend
    elif by == "lateral":
        turn, _ = _from_the_side(i, t, v)
    if by == "yaw_rate" and i.acceleration_y:
        side, there_too = _at(i.acceleration_y, t, GAP)
        size = acceleration.fit(v * turn, side, _step(t), known & sure & there_too)
        if size is not None and size < 0:
            about["problems"]["acceleration_y"] = "turned"
    return t, v, turn, known, sure, offsets, slips, about


def _from_the_side(i: Inputs, t: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The yaw rate from the acceleration to the side."""
    side, sure = _at(i.acceleration_y, t, GAP)
    turn = acceleration.turning(v, side, _step(t))
    if i.steering:  # while parking, the force to the side is too small to be measured
        bend, there = _bend(i, t)
        turn = np.where(there & (np.abs(v) <= acceleration.SLOWEST), v * bend, turn)
    return turn, sure


def _bend(i: Inputs, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """1 / radius of the curve, from the steering."""
    angle, sure = _at(i.steering, t, GAP)
    return np.tan(np.clip(angle, -1.2, 1.2)) / i.wheelbase, sure


def _with_acceleration(i: Inputs, t, v, known, slips: dict, each: dict) -> tuple[np.ndarray, dict]:
    """The speed, where the wheels or the signal cannot say it. Marks the wheels that slip then."""
    about = {"helped": None, "problems": {}}
    if not i.acceleration_x:
        return v, about
    a, there = _at(i.acceleration_x, t, GAP)
    found = acceleration.correct(v, known, a, there, _step(t))
    if found.problem:
        about["problems"]["acceleration_x"] = found.problem
    if found.problem != "wrong":
        about["helped"] = float(found.used.sum() * _step(t))
    for name, wheel in each.items():
        slips[name] = np.where(found.used, wheels.slipping(wheel, np.abs(found.speed)), slips[name])
    return found.speed, about


def _step(t: np.ndarray) -> float:
    return (t[1] - t[0]) / NS if len(t) > 1 else STEP


def _from_all(i: Inputs, t, v, turn, known, offsets, slips) -> Motion:
    """GPS and the sensors of the car together. Where one is missing, the other one goes on."""
    ts, px, py = _flat(i)
    gps = _from_gps(i)
    inside = (t >= gps.t_ns[0]) & (t <= gps.t_ns[-1])
    x, y = (np.where(inside, np.interp(t, gps.t_ns, a), np.nan) for a in (gps.x, gps.y))
    heading = np.interp(t, gps.t_ns, gps.heading)
    speed, results = np.where(known, v, np.nan), []
    edges = np.flatnonzero(np.diff(known, prepend=False, append=False))
    seconds, fixes = (t - t[0]) / NS, ((ts - t[0]) / NS, px, py)
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        part = slice(a, b)
        if b - a > 2 and (one := fusion.fuse(seconds[part], v[part], turn[part], fixes)):
            x[part], y[part], heading[part] = one.x, one.y, one.heading
            speed[part] = v[part] * one.scale
            results.append((b - a, one))
    found = _motion("all", t, x, y, heading, np.isfinite(x), offsets)
    found.speed, found.slips = speed, slips
    if results:
        longest = max(results, key=lambda r: r[0])[1]
        found.scale, found.mirrored = longest.scale, longest.mirrored
    return found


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


def _flat(i: Inputs) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Flat around the first position. Over 100 km this is wrong by less than the drawn car."""
    ts, lat, lon = _fixes(i)
    px = np.radians(lon - lon[0]) * EARTH * np.cos(np.radians(lat[0]))
    return ts, px, np.radians(lat - lat[0]) * EARTH


def _from_gps(i: Inputs) -> Motion:
    ts, px, py = _flat(i)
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
