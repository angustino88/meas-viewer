"""Whether the sensors for the movement of the car can be right.

Two things say it without any other recording. Physics: a wheel is heavy, so it cannot stop from one
sample to the next. And the other sensors: the wheels, the acceleration, the yaw rate and the
steering all see the same movement, so one that is wrong stands alone.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from app.processing.formula import Series
from app.processing.wheels import FASTEST, WHEELS

NS, G = 1e9, 9.81
STEP = 0.02  # s
MOST_STEPS = 500_000  # a longer recording gets longer steps
GAP = 1.0  # s without a sample, after which nobody knows the value
FAST = 15 / 3.6  # m/s. Below, wheels are not exact, and nobody can tell much
FAR = 0.4  # of the speed of the other wheels, that one is away from them

# A brake can stop a wheel fast when the road is ice, and the road can turn it again as fast: about
# 3000 Nm on 1.2 kg m2 with a radius of 0.32 m, of which the pressure of the brake can only build up
# a part until the wheel stands. Without the brake, there is much less that could stop it.
IMPOSSIBLE = 50 * G  # m/s2
NOT_BRAKED = 10 * G
BRAKED = 0.5  # s. So long after the brake was used, it can still be the brake

LASTS = 1.0  # s. Two sensors that do not agree for a shorter time can have a delay
PAUSE = 0.5  # s between two parts that count as one
SPEED_APART, SPEED_PART = 2.5, 0.15  # m/s, and the part of the speed
SCALE = 0.1  # by which the speed can be different the whole time. Many cars show too much
AHEAD_APART = 2.5  # m/s2. A steep road alone is 1 to 2
SIDE_APART = 1.5  # m/s2 to the side
SMOOTH = 0.25  # s to both sides
MOVES = 0.3  # m/s2, by which it has to change, so that two sensors can be compared
LEAST = 5.0  # s of driving that are needed for this
FITS = 0.6, 1.6  # how large the changes of one are, compared with those of the other
ALIKE = 0.6  # the correlation of two that measure the same
VERY = 0.95  # then only their size is different, and no part of the time


@dataclass
class Part:
    start_ns: int
    end_ns: int
    own: float  # what the sensor said, where it is most different
    others: float  # and what it should have said


@dataclass
class Checked:
    """state: impossible, differs, one_of (it or the only other one), fits, turned (it has the other
    sign), size (its changes have another size), or unknown"""

    role: str
    state: str
    by: list[str] = field(default_factory=list)  # with which others it was compared
    parts: list[Part] = field(default_factory=list)
    share: float = 0  # of the time that was compared, in which it does not fit
    jump: float = 0  # m/s2, the largest one
    jump_ns: int = 0
    of_jump: tuple[float, float, float] = (0, 0, 0)  # from, to, and in how many seconds
    braked: bool | None = None  # when it jumped. None: nobody knows
    scale: float = 1  # its size compared with the others


def check(there: Mapping[str, Series], braked: Series | None = None) -> list[Checked]:
    """`there`: by role, in m/s, m/s2 and rad. `braked`: above 0 while the brake is used."""
    there = {k: x for k, x in there.items() if len(x.t) > 1}
    if not there:
        return []
    start, end = min(x.t[0] for x in there.values()), max(x.t[-1] for x in there.values())
    step = max(STEP, (end - start) / NS / MOST_STEPS)
    t = start + np.round(np.arange(int((end - start) / NS / step) + 1) * step * NS).astype("int64")
    at = {k: _at(x, t, k == "speed" or k in WHEELS) for k, x in there.items()}
    names = [x for x in WHEELS if x in at]
    found, sure = [], np.ones(len(t), bool)
    if len(names) >= 3:
        for name in names:
            others = np.nanmedian(_rows([at[x] for x in names if x != name]), axis=0)
            one = _wheel(name, there[name], at[name], others, t, braked)
            one.by = [x for x in names if x != name]
            found.append(one)
            for p in one.parts:
                sure &= (t < p.start_ns) | (t > p.end_ns)
    rolled = np.nanmedian(_rows([at[x] for x in names]), axis=0) if len(names) >= 2 else None
    if rolled is not None and "speed" in at:
        found.append(_speed(at["speed"], rolled, t, step, names))
    v = rolled if rolled is not None else at.get("speed")
    if v is None:
        return found
    of_speed = names if rolled is not None else ["speed"]
    if "acceleration_x" in at:
        found.append(_ahead(at["acceleration_x"], v, t, step, of_speed))
    return found + _turns(at, v, sure, t, step)


def _rows(parts: list[np.ndarray]) -> np.ndarray:
    rows = np.array(parts)
    rows[:, np.isnan(rows).all(axis=0)] = 0.0  # else numpy warns about it. Nothing is known there
    return rows


def _at(x: Series, t: np.ndarray, speed: bool) -> np.ndarray:
    """Values between the samples, NaN where there are none for a while"""
    good = np.isfinite(x.v) & (np.abs(x.v) < FASTEST if speed else True)
    ts, vs = x.t[good], np.abs(x.v[good]) if speed else x.v[good]
    if len(ts) < 2:
        return np.full(len(t), np.nan)
    after = np.clip(np.searchsorted(ts, t), 1, len(ts) - 1)
    limit = max(GAP * NS, 3 * float(np.median(np.diff(ts))))
    known = (ts[after] - ts[after - 1] <= limit) & (t >= ts[0]) & (t <= ts[-1])
    return np.where(known, np.interp(t, ts, vs), np.nan)


def _slow(v: np.ndarray, step: float) -> np.ndarray:
    """The mean over a short time, NaN where nobody knows it"""
    n = max(round(SMOOTH / step), 1)
    good = np.isfinite(v)
    sums = [np.r_[0.0, np.cumsum(x)] for x in (np.where(good, v, 0.0), good.astype(float))]
    low = np.maximum(np.arange(len(v)) - n, 0)
    high = np.minimum(np.arange(len(v)) + n + 1, len(v))
    total, count = (x[high] - x[low] for x in sums)
    return np.where(count > n, total / np.maximum(count, 1), np.nan)


def _parts(on: np.ndarray, own: np.ndarray, others: np.ndarray, t: np.ndarray, least: float
           ) -> list[Part]:  # fmt: skip
    """The times that last for `least` seconds. A short time between two of them does not count."""
    edges = np.flatnonzero(np.diff(on, prepend=False, append=False))
    joined: list[list[int]] = []
    for a, b in zip(edges[::2].tolist(), (edges[1::2] - 1).tolist(), strict=True):
        if joined and t[a] - t[joined[-1][1]] <= PAUSE * NS:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    parts = []
    for a, b in joined:
        if (t[b] - t[a]) / NS < least:
            continue
        i = a + int(np.nanargmax(np.abs(own - others)[a : b + 1]))
        parts.append(Part(int(t[a]), int(t[b]), float(own[i]), float(others[i])))
    return parts


def _wheel(
    name: str, x: Series, own: np.ndarray, others: np.ndarray, t: np.ndarray, braked: Series | None
) -> Checked:
    fast = (others > FAST) & np.isfinite(own)
    away = fast & (np.abs(own - others) > FAR * others)
    one = Checked(name, "fits" if fast.sum() * (t[1] - t[0]) / NS > LEAST else "unknown")
    one.parts = _parts(away, own, others, t, 0)
    if not one.parts:
        return one
    one.state, one.share = "differs", float(away.sum() / max(fast.sum(), 1))
    good = np.isfinite(x.v) & (np.abs(x.v) < FASTEST)
    ts, vs = x.t[good], np.abs(x.v[good])
    # Two messages can come late and close together, but they were measured one cycle apart.
    took = np.maximum(np.diff(ts), np.median(np.diff(ts))) / NS
    jumps = np.diff(vs) / took
    for p in one.parts:
        a, b = np.searchsorted(ts, [p.start_ns - 0.3 * NS, p.end_ns + 0.3 * NS])
        some = jumps[a : max(b - 1, a)]
        if not len(some):
            continue
        i = a + int(np.argmax(np.abs(some)))
        used = _braked(braked, int(ts[i]))
        falls = jumps[i] < 0
        if abs(jumps[i]) > (NOT_BRAKED if used is False and falls else IMPOSSIBLE):
            one.state = "impossible"
        elif one.state == "impossible":
            continue
        if one.state == "impossible" and abs(jumps[i]) <= one.jump:
            continue
        one.jump, one.jump_ns, one.braked = float(abs(jumps[i])), int(ts[i + 1]), used
        one.of_jump = float(vs[i]), float(vs[i + 1]), float(took[i])
    return one


def _braked(braked: Series | None, at: int) -> bool | None:
    if braked is None or not len(braked.t):
        return None
    a, b = np.searchsorted(braked.t, [at - BRAKED * NS, at + 1], side="right")
    some = braked.v[max(a - 1, 0) : b]
    return bool((some > 0).any()) if len(some) and np.isfinite(some).all() else None


def _speed(own: np.ndarray, rolled: np.ndarray, t: np.ndarray, step: float, by: list[str]
           ) -> Checked:  # fmt: skip
    good = (rolled > FAST) & np.isfinite(own)
    one = Checked("speed", "unknown", by)
    if good.sum() * step < LEAST:
        return one
    scale = float(np.median(own[good] / rolled[good]))
    one.scale = scale
    if scale < 0.05:
        one.state, one.parts, one.share = "differs", _parts(good, own, rolled, t, LASTS), 1.0
        return one
    should = rolled * scale
    apart = np.maximum(SPEED_APART, SPEED_PART * should)
    away = np.isfinite(own) & (np.abs(own - should) > apart)
    one.parts = _parts(away, own, should, t, LASTS)
    one.state = "differs" if one.parts else "size" if abs(scale - 1) > SCALE else "fits"
    one.share = float((away & good).sum() / good.sum())
    return one


def _fit(own: np.ndarray, should: np.ndarray, good: np.ndarray, step: float
         ) -> tuple[float, float] | None:  # fmt: skip
    """How large the changes of one are, compared with those of the other, and how alike they are.
    None: there was too little movement to say it."""
    if good.sum() * step < LEAST:
        return None
    a, b = own[good], should[good]
    a, b = a - np.median(a), b - np.median(b)
    if b.std() < MOVES:
        return None
    alike = float((a * b).sum() / np.sqrt(max((a * a).sum() * (b * b).sum(), 1e-12)))
    return float((a * b).sum() / (b * b).sum()), alike


def _ahead(own: np.ndarray, v: np.ndarray, t: np.ndarray, step: float, by: list[str]) -> Checked:
    """A sensor for the acceleration also measures the hills, but these are not steep."""
    one = Checked("acceleration_x", "unknown", by)
    moving = np.where(np.isfinite(v) & (v > 1), v, np.nan)
    own, should = _slow(own, step), _slow(np.gradient(moving, step), step)
    good = np.isfinite(own) & np.isfinite(should)
    fit = _fit(own, should, good, step)
    if fit is None:
        return one
    one.scale, alike = fit
    if alike > VERY and not FITS[0] < one.scale < FITS[1]:
        one.state = "size"
        return one
    if alike < -ALIKE:
        one.state, own, one.scale = "turned", -own, -one.scale
    offset = float(np.median((own - should)[good]))
    away = good & (np.abs(own - should - offset) > AHEAD_APART)
    one.parts = _parts(away, own, should + offset, t, LASTS)
    one.share = float(away.sum() / good.sum())
    if one.parts:  # several wheels say the same, so it is not all of them
        one.state = "differs" if len(one.by) > 1 else "one_of"
    elif one.state != "turned":
        one.state = "fits"
    return one


def _turns(at: dict[str, np.ndarray], v: np.ndarray, sure: np.ndarray, t: np.ndarray, step: float
           ) -> list[Checked]:  # fmt: skip
    """Four ways to know how fast the car turns. All are compared as an acceleration to the side,
    because this has the same limits at each speed."""
    drives = np.isfinite(v) & (v > FAST) & sure
    v = np.where(drives, v, np.nan)
    ways: dict[str, np.ndarray] = {}
    if "acceleration_y" in at:
        ways["acceleration_y"] = _slow(at["acceleration_y"], step)
    if "yaw_rate" in at:
        ways["yaw_rate"] = _slow(at["yaw_rate"] * v, step)
    if "steering" in at:  # the car turns by the speed and the angle, with a ratio that nobody knows
        ways["steering"] = _slow(at["steering"] * v**2, step)
    if len(ways) < 2:
        return []
    good = np.all([np.isfinite(x) for x in ways.values()], axis=0)
    # The one that moves most like the others says which sign and size is right for all.
    alike = {a: sum(abs(fit[1]) for b, y in ways.items() if b != a
                    and (fit := _fit(x, y, good, step))) for a, x in ways.items()}  # fmt: skip
    main = max((x for x in ways if x != "steering"), key=lambda x: alike[x])
    known = {main: ways[main]}
    turned, sizes, wrong_size = {main: False}, {main: 1.0}, set()
    for name, x in ways.items():
        if name == main or (fit := _fit(x, ways[main], good, step)) is None:
            continue
        turned[name] = fit[1] < -ALIKE
        sizes[name] = _size(x, ways[main], good) if abs(fit[1]) > ALIKE else 1.0
        # Physics says how large the others are. That of the steering has a ratio.
        other = abs(fit[1]) > VERY and not FITS[0] < abs(sizes[name]) < FITS[1]
        whole = name == "steering" or other
        known[name] = x / (sizes[name] if whole else -1 if turned[name] else 1)
        if other and name != "steering":
            wrong_size.add(name)
    if len(known) < 2:
        return [Checked(x, "unknown", [y for y in ways if y != x]) for x in ways]
    known = {k: x - np.median(x[good]) for k, x in known.items()}
    pairs = {frozenset((a, b)): good & (np.abs(known[a] - known[b]) > SIDE_APART)
             for a in known for b in known if a < b}  # fmt: skip
    found = []
    for name in ways:
        others = [x for x in known if x != name]
        one = Checked(name, "unknown", others)
        found.append(one)
        if name not in known:
            continue
        away = np.all([pairs[frozenset((name, x))] for x in others], axis=0)
        alone = away
        if len(others) > 1:  # the others have to say the same
            alone = away & ~pairs[frozenset(others)]
        should = np.mean([known[x] for x in others], axis=0)
        one.parts = _parts(alone, known[name], should, t, LASTS)
        one.share, one.scale = float(alone.sum() / max(good.sum(), 1)), abs(sizes[name])
        if one.parts:
            one.state = "differs" if len(others) > 1 else "one_of"
        else:
            one.state = "turned" if turned[name] else "size" if name in wrong_size else "fits"
    return found


def _size(x: np.ndarray, y: np.ndarray, good: np.ndarray) -> float:
    """From the median, because a part of them can be wrong"""
    much = good & (np.abs(y) > MOVES)
    return float(np.median(x[much] / y[much])) if much.any() else 1.0
