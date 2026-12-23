"""One path from everything: GPS knows the place, wheels and yaw rate know the exact movement.

A Kalman filter runs over the recording and then back again, so that every place also uses what
came later. On the way it finds out how much the speed and the yaw rate are wrong.
"""

from dataclasses import dataclass

import numpy as np

BETWEEN = 0.5  # s at least between two positions that are used. More of them have the same error
FILL = 1.0  # s, where GPS is missing
MOST_KEYS = 20_000
SCALE, SCALE_WALK = 0.03, 2e-5  # how wrong a speed can be, and how that changes in 1 s
DRIFT, DRIFT_WALK = np.radians(0.4), np.radians(0.002)
SLIDE = 0.03  # of the way, by which tyres slide
ROUGH = 0.02  # m, the best receiver
LEAST_WAY = 20.0  # m, to know the direction


@dataclass
class Fused:
    x: np.ndarray
    y: np.ndarray
    heading: np.ndarray
    scale: float  # true speed / speed of the signals
    drift: float  # rad/s that the yaw rate shows too much
    mirrored: bool  # GPS turns to the other side


def fuse(
    t: np.ndarray, v: np.ndarray, turn: np.ndarray, fixes: tuple[np.ndarray, ...]
) -> Fused | None:
    """`t` in seconds, evenly spaced. None if the car moved too little to know its direction."""
    ts, px, py = fixes
    inside = (ts >= t[0]) & (ts <= t[-1])
    ts, px, py = ts[inside], px[inside], py[inside]
    dt = np.diff(t)
    heading = _sum((turn[1:] + turn[:-1]) / 2 * dt)
    way, middle = (v[1:] + v[:-1]) / 2 * dt, (heading[1:] + heading[:-1]) / 2
    ox, oy = _sum(way * np.cos(middle)), _sum(way * np.sin(middle))
    driven = _sum(np.abs(way))
    if len(ts) < 3 or np.interp(ts[-1], t, driven) - np.interp(ts[0], t, driven) < LEAST_WAY:
        return None

    keys, seen = _keys(t, ts)
    # Not exactly at a time of the grid, so everything is taken between two of them.
    kx, ky, kh, kd = (np.interp(keys, t, a) for a in (ox, oy, heading, driven))
    gx, gy = np.full(len(keys), np.nan), np.full(len(keys), np.nan)
    gx[seen >= 0], gy[seen >= 0] = px[seen[seen >= 0]], py[seen[seen >= 0]]

    rough = _roughness(kx, ky, kd, gx, gy)
    noise = 2 * rough**2  # errors of GPS last longer than from one position to the next
    first = _direction(kx, ky, kd, gx, gy)
    states = _smooth(keys, kx, ky, kh, kd, gx, gy, np.full(len(keys), noise), first)
    # Positions far away from the path are reflections from houses. They count less.
    away = np.hypot(gx - states[:, 0], gy - states[:, 1])
    weight = np.maximum(np.nan_to_num(away) / (3 * rough), 1.0) ** 2
    states = _smooth(keys, kx, ky, kh, kd, gx, gy, noise * weight, states[0, 2] - kh[0])

    # Between two keys the car moves as its own sensors say, turned and moved to fit at both.
    k = np.clip(np.searchsorted(keys, t, side="right") - 1, 0, len(keys) - 2)
    span = keys[k + 1] - keys[k]
    part = np.clip((t - keys[k]) / span, 0, 1)
    turned = states[:, 2] - kh
    cos, sin, scale = np.cos(turned), np.sin(turned), states[:, 3]

    def moved(n, x, y):
        return (
            states[n, 0] + scale[n] * (cos[n] * (x - kx[n]) - sin[n] * (y - ky[n])),
            states[n, 1] + scale[n] * (sin[n] * (x - kx[n]) + cos[n] * (y - ky[n])),
        )

    (x0, y0), (x1, y1) = moved(k, ox, oy), moved(k + 1, ox, oy)
    return Fused(
        x0 + (x1 - x0) * part,
        y0 + (y1 - y0) * part,
        heading + turned[k] + (turned[k + 1] - turned[k]) * part,
        float(np.median(scale)),
        float(np.median(states[:, 4])),
        _roughness(kx, -ky, kd, gx, gy) < rough / 2,
    )


def _sum(steps: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(steps)])


def _keys(t: np.ndarray, ts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The times of the filter, and which position belongs to them, or -1."""
    between = max(BETWEEN, (t[-1] - t[0]) / MOST_KEYS)
    kept, last = [], -np.inf
    for i, x in enumerate(ts.tolist()):
        if x - last >= between * 0.99:
            kept.append(i)
            last = x
    known = np.concatenate([[t[0]], ts[kept], [t[-1]]])
    fill = max(FILL, between)
    more = [
        np.arange(1, int(b - a) // fill + 1) * fill + a
        for a, b in zip(known[:-1], known[1:], strict=True)
        if b - a > 1.5 * fill
    ]
    times = np.concatenate([known, *more])
    which = np.concatenate([[-1], kept, [-1], np.full(sum(map(len, more)), -1)]).astype("int64")
    order = np.lexsort((-which, times))
    times, which = times[order], which[order]
    new = np.concatenate([[True], np.diff(times) > 1e-3])
    return times[new], which[new]


def _fit(ax, ay, bx, by) -> tuple[float, np.ndarray]:
    """The angle that turns a onto b, and how far each point is away then."""
    a = (ax - ax.mean()) + 1j * (ay - ay.mean())
    b = (bx - bx.mean()) + 1j * (by - by.mean())
    angle = float(np.angle(np.sum(np.conj(a) * b)))
    return angle, np.abs(b - a * np.exp(1j * angle))


def _direction(kx, ky, kd, gx, gy) -> float:
    """How far the path of the sensors is turned at the start."""
    good = np.flatnonzero(np.isfinite(gx))
    until = np.searchsorted(kd[good], kd[good[0]] + 3 * LEAST_WAY) + 1
    some = good[: max(until, 3)]
    return _fit(kx[some], ky[some], gx[some], gy[some])[0]


def _roughness(kx, ky, kd, gx, gy) -> float:
    """How exact the receiver is, seen over pieces of the way that are too short to drift."""
    good = np.flatnonzero(np.isfinite(gx))
    found = []
    for piece in np.array_split(good, max(len(good) // 30, 1)):
        if len(piece) > 3 and kd[piece[-1]] - kd[piece[0]] > LEAST_WAY:
            found.append(np.sqrt(np.mean(_fit(kx[piece], ky[piece], gx[piece], gy[piece])[1] ** 2)))
    return max(float(np.median(found)) if found else 1.5, ROUGH)


def _smooth(keys, kx, ky, kh, kd, gx, gy, noise, first) -> np.ndarray:
    n = len(keys)
    start = int(np.flatnonzero(np.isfinite(gx))[0])
    c, s = np.cos(first), np.sin(first)
    dx, dy = kx[0] - kx[start], ky[0] - ky[start]
    state = np.array(
        [gx[start] + c * dx - s * dy, gy[start] + s * dx + c * dy, kh[0] + first, 1.0, 0.0]
    )
    far = 25.0 + noise[start]
    spread = np.diag([far, far, 0.3**2, SCALE**2, DRIFT**2])
    before, before_spread = np.empty((n, 5)), np.empty((n, 5, 5))
    after, after_spread = np.empty((n, 5)), np.empty((n, 5, 5))
    steps = np.empty((n, 5, 5))
    for k in range(n):
        if k:
            dt, way = keys[k] - keys[k - 1], kd[k] - kd[k - 1]
            h, scale, drift = state[2], state[3], state[4]
            a = h - kh[k - 1] - drift * dt / 2  # it already turns a little on this way
            c, s = np.cos(a), np.sin(a)
            dx, dy = kx[k] - kx[k - 1], ky[k] - ky[k - 1]
            mx, my = c * dx - s * dy, s * dx + c * dy
            f = np.eye(5)
            f[0, 2], f[1, 2] = -scale * my, scale * mx
            f[0, 3], f[1, 3] = mx, my
            f[0, 4], f[1, 4] = scale * my * dt / 2, -scale * mx * dt / 2
            f[2, 4] = -dt
            state = np.array(
                [
                    state[0] + scale * mx,
                    state[1] + scale * my,
                    h + kh[k] - kh[k - 1] - drift * dt,
                    scale,
                    drift,
                ]
            )
            spread = f @ spread @ f.T
            slide = (SLIDE**2) * way + 1e-8
            spread[(0, 1, 2, 3, 4), (0, 1, 2, 3, 4)] += (
                slide, slide, 1e-6 * dt + 1e-7 * way, SCALE_WALK**2 * dt, DRIFT_WALK**2 * dt,
            )  # fmt: skip
            steps[k] = f
        before[k], before_spread[k] = state, spread
        if gx[k] == gx[k]:
            gain = spread[:, :2] @ np.linalg.inv(spread[:2, :2] + noise[k] * np.eye(2))
            state = state + gain @ (np.array([gx[k], gy[k]]) - state[:2])
            spread = spread - gain @ spread[:2, :]
            spread = (spread + spread.T) / 2
        after[k], after_spread[k] = state, spread
    for k in range(n - 2, -1, -1):
        back = np.linalg.solve(before_spread[k + 1], steps[k + 1] @ after_spread[k]).T
        after[k] = after[k] + back @ (after[k + 1] - before[k + 1])
    return after
