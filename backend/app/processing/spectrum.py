"""Which frequencies are in a signal.

The result is an amplitude spectrum: a sine with the amplitude 3 V is a peak of 3 V, however
long the time range is. Samples on a bus never come at exactly equal distances, so they are
first brought to equal ones with straight lines between them.
"""

import math
from dataclasses import dataclass

import numpy as np

from app.processing.formula import Series

LEAST = 16  # samples
MOST = 2**23  # equal steps
POINTS = 2000  # that are sent
PEAKS = 5
WEAKEST = 0.05  # of the strongest peak. The window makes small peaks beside a large one.
NOISE = 4  # how far a peak stands above the usual level, see `_peaks`


class SpectrumError(ValueError):
    """The message is for the user."""


@dataclass
class _Steps:
    v: np.ndarray
    interval: float  # s
    samples: int
    bridged: float  # part of the time in which there were no samples


def _equal_steps(s: Series) -> _Steps:
    good = np.isfinite(s.v)
    t, v = s.t[good], s.v[good]
    last = np.r_[t[1:] != t[:-1], True] if len(t) else good[:0]  # of several at one time
    t, v = t[last], v[last]
    if len(t) < LEAST:
        raise SpectrumError(
            f"There are only {len(t)} samples in this time range. At least {LEAST} are needed."
        )
    steps = np.diff(t)
    interval = float(np.median(steps))
    length = float(t[-1] - t[0])
    n = int(length / interval) + 1
    if n > MOST:
        raise SpectrumError("This time range has too many samples. Zoom in first.")
    # Relative to the start, so that no digits are lost.
    values = np.interp(np.arange(n) * interval, (t - t[0]).astype("float64"), v)
    bridged = float(steps[steps > 3 * interval].sum()) / length
    return _Steps(values, interval / 1e9, len(t), bridged)


def _without_trend(v: np.ndarray) -> np.ndarray:
    """A slow drift would hide the low frequencies."""
    x = np.arange(len(v)) - (len(v) - 1) / 2
    v = v - v.mean()
    return v - x * (np.dot(x, v) / np.dot(x, x))


def spectrum(s: Series, smooth: bool, low: float | None = None, high: float | None = None) -> dict:
    """`smooth` averages overlapping parts: less noise, but frequencies are less exact."""
    steps = _equal_steps(s)
    n = len(steps.v)
    size = 2 ** int(math.log2(n / 8)) if smooth and n >= 8 * LEAST else n
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(size) / size)
    power = np.zeros(size // 2 + 1)
    starts = range(0, n - size + 1, max(size // 2, 1))
    for i in starts:
        power += np.abs(np.fft.rfft(_without_trend(steps.v[i : i + size]) * window)) ** 2
    amplitude = 2 * np.sqrt(power / len(starts)) / window.sum()
    if size % 2 == 0:
        amplitude[-1] /= 2  # the highest frequency has no mirror image
    resolution = 1 / (size * steps.interval)
    hz = np.arange(len(amplitude)) * resolution
    shown = np.arange(len(hz)) >= 1  # nothing is left at 0 Hz
    if low is not None:
        shown &= hz >= low
    if high is not None:
        shown &= hz <= high
    at = np.flatnonzero(shown)
    keep = _highest(at, amplitude)
    return {
        "samples": steps.samples,
        "interval_ns": steps.interval * 1e9,
        "resolution_hz": resolution,
        "highest_hz": float(hz[-1]),
        "parts": len(starts),
        "bridged": steps.bridged,
        "hz": hz[keep],
        "amplitude": amplitude[keep],
        "peaks": _peaks(at, amplitude, resolution, len(starts)),
    }


def _highest(at: np.ndarray, amplitude: np.ndarray) -> np.ndarray:
    """At most POINTS of them, with every peak that is the highest of its neighbours."""
    if len(at) <= POINTS:
        return at
    first = np.linspace(0, len(at), POINTS + 1).astype("int64")
    parts = [slice(a, b) for a, b in zip(first[:-1], first[1:], strict=True)]
    return np.array([at[p][np.argmax(amplitude[at[p]])] for p in parts])


def _peaks(at: np.ndarray, amplitude: np.ndarray, resolution: float, parts: int) -> list[dict]:
    """The strongest ones. Their exact place between two frequencies comes from both of them.

    Noise has peaks too. In a single spectrum they reach about four times the usual level, and
    less far the more parts are averaged. Those say nothing, so they are left out.
    """
    k = at[(at >= 2) & (at < len(amplitude) - 1)]
    a = amplitude
    k = k[(a[k] > a[k - 1]) & (a[k] >= a[k + 1])]
    k = k[a[k] > np.median(a[1:]) * (1 + NOISE / math.sqrt(parts))]
    k = k[np.argsort(-a[k], kind="stable")][:PEAKS]
    found = []
    for i in k:
        if a[i] < WEAKEST * a[k[0]]:
            break
        side = 1 if a[i + 1] > a[i - 1] else -1
        ratio = a[i + side] / a[i]
        # Exact for a sine with this window. The highest value is up to 15% too small.
        d = min(max((2 * ratio - 1) / (ratio + 1), 0.0), 0.5)
        size = a[i] if d < 1e-6 else a[i] * math.pi * d * (1 - d * d) / math.sin(math.pi * d)
        found.append({"hz": float((i + side * d) * resolution), "amplitude": float(size)})
    return sorted(found, key=lambda p: -p["amplitude"])
