"""How far apart two recordings of the same drive are, found from signals that are in both.

Their clocks can be anything: one file begins at 0 s, another one at the time since the control unit
was switched on, or at the date. So every place is tried at which both overlap long enough. Only the
shapes are compared, so units, factors and offsets of the values do not matter.
"""

from dataclasses import dataclass

import numpy as np

from app.processing.formula import Series

MOST_STEPS = 2**17  # that the longer recording is divided into
SMALLEST_STEP = 10_000_000  # ns
MOST_COMPARED = 20_000  # samples of a signal for the exact place
EXACT = 500_000  # ns
SHARE = 0.2  # of the shorter recording has to overlap
LEAST = 3 * 10**9  # ns that overlap, if the recordings are that long
CHANGES = 0.02  # of the usual changes have to be in the part that overlaps
FITS = 0.8  # correlation, from which on two signals belong together
CLOSEST = 0.999  # closer to 1, only noise decides
OTHER = 0.9  # another place that is nearly as good as the best one


@dataclass
class Alignment:
    offset_ns: int  # time in the first recording = time in the second one + offset
    fits: list[
        float
    ]  # for each pair of signals: 1 is the same shape, NaN if nothing changes in one


class NothingFits(ValueError):
    """The message is for the user, after the names of the files."""


def align(pairs: list[tuple[Series, Series]]) -> Alignment:
    """The pairs are signals of the first and of the second recording that show the same."""
    pairs = [(_valid(a), _valid(b)) for a, b in pairs]
    usable = [i for i, pair in enumerate(pairs) if all(map(_changes, pair))]
    if not usable:
        raise NothingFits("The signals that are in both files do not change.")
    chosen = [pairs[i] for i in usable]
    starts = [min(int(pair[k].t[0]) for pair in chosen) for k in (0, 1)]
    lengths = [max(int(pair[k].t[-1]) for pair in chosen) - start for k, start in enumerate(starts)]
    step = max(max(lengths) // MOST_STEPS, SMALLEST_STEP)
    counts = [length // step + 1 for length in lengths]
    size = 2 ** int(np.ceil(np.log2(sum(counts))))
    lags = np.concatenate([np.arange(counts[0]), np.arange(-counts[1] + 1, 0)])
    score = np.zeros(len(lags))
    found = []
    for pair in chosen:
        grids = [_grid(x, start, step, n) for x, start, n in zip(pair, starts, counts, strict=True)]
        fit, share = _correlation(*grids, size, lags, step)
        found.append(fit)
        score += np.arctanh(np.minimum(fit, CLOSEST)) * np.sqrt(share) / len(chosen)

    order = np.argsort(lags)
    lags, score, found = lags[order], score[order], [x[order] for x in found]
    best = int(score.argmax())
    good = [i for i, fit in enumerate(found) if fit[best] >= FITS]
    if len(good) * 2 < len(chosen):
        raise NothingFits("The signals that are in both files do not fit at any time.")
    left, right = _peak(score, best)
    others = max(score[:left].max(initial=0), score[right:].max(initial=0))
    if others > OTHER * score[best]:
        raise NothingFits("The signals fit equally well at several times, so none of them is sure.")
    # Its top is flat, because nothing counts as closer than CLOSEST.
    best = left + int(sum(found[i][left:right] for i in good).argmax())

    apart = starts[0] - starts[1]  # in whole numbers, because a date in ns is too large for a float
    moved = [(_since(chosen[i][0], starts[0]), _since(chosen[i][1], starts[1])) for i in good]
    exact = _exact(moved, float(lags[best] * step), float(step))
    fits = [float("nan")] * len(pairs)
    for i, (a, b) in zip(usable, chosen, strict=True):
        fits[i] = _fit_at(_since(a, starts[0]), _since(b, starts[1]), exact)
    whole = 1_000_000  # ns. More digits would only look exact
    return Alignment((apart + round(exact) + whole // 2) // whole * whole, fits)


def _valid(x: Series) -> Series:
    good = np.isfinite(x.v)
    return Series(x.t[good], x.v[good])


def _changes(x: Series) -> bool:
    return len(x.t) > 1 and x.v.min() < x.v.max()


def _since(x: Series, start: int) -> Series:
    return Series((x.t - start).astype("float64"), x.v)


def _grid(x: Series, start: int, step: int, count: int) -> tuple[np.ndarray, np.ndarray]:
    """The values at regular times, 0 on average and 1 far from it, and where there are some."""
    own = _since(x, start)
    t = np.arange(count) * float(step)
    there = (t >= own.t[0]) & (t <= own.t[-1])
    values = np.interp(t, own.t, own.v)
    if not there.any():
        return np.zeros(count), there.astype("float64")
    values -= values[there].mean()
    values /= np.abs(values[there]).max() or 1
    return values * there, there.astype("float64")


def _correlation(a, b, size: int, lags: np.ndarray, step: int) -> tuple[np.ndarray, np.ndarray]:
    """For every lag, how well the part that overlaps fits, and how much of the shorter one it is"""
    (x, in_x), (y, in_y) = a, b
    first = [np.fft.rfft(z, size) for z in (in_x, x, x * x)]
    second = [np.conj(np.fft.rfft(z, size)) for z in (in_y, y, y * y)]

    def total(i: int, j: int) -> np.ndarray:
        return np.fft.irfft(first[i] * second[j], size)[lags]

    n = np.rint(total(0, 0))
    shorter = min(in_x.sum(), in_y.sum())
    least = max(shorter * SHARE, min(LEAST / step, shorter / 2), 3)
    enough = n >= least
    n = np.maximum(n, 1)
    sx, sy = total(1, 0), total(0, 1)
    of_x, of_y = total(2, 0) / n - (sx / n) ** 2, total(0, 2) / n - (sy / n) ** 2
    usual = [(z * z).sum() / max(there.sum(), 1) for z, there in ((x, in_x), (y, in_y))]
    enough &= (of_x > CHANGES * usual[0]) & (of_y > CHANGES * usual[1])
    both = total(1, 1) / n - sx * sy / n**2
    fit = np.zeros(len(lags))
    fit[enough] = both[enough] / np.sqrt(of_x[enough] * of_y[enough])
    return np.clip(fit, 0, 1), np.minimum(n / max(shorter, 1), 1)


def _peak(score: np.ndarray, best: int) -> tuple[int, int]:
    """From where to where the slopes around the best place go"""
    low = np.flatnonzero(score < score[best] / 2)
    at = int(np.searchsorted(low, best))
    left = int(low[at - 1]) + 1 if at else 0
    return left, int(low[at]) if at < len(low) else len(score)


def _fit_at(a: Series, b: Series, lag: float) -> float:
    """From the samples themselves, at most some of them"""
    first, last = np.searchsorted(a.t, [b.t[0] + lag, b.t[-1] + lag])
    some = slice(first, last, max(last - first, 1) // MOST_COMPARED + 1)
    x = a.v[some]
    if len(x) < 3:
        return 0.0
    y = np.interp(a.t[some] - lag, b.t, b.v)
    x, y = x - x.mean(), y - y.mean()
    size = np.sqrt((x * x).sum() * (y * y).sum())
    return max(float((x * y).sum() / size), 0.0) if size > 0 else 0.0


def _exact(pairs: list[tuple[Series, Series]], lag: float, step: float) -> float:
    around = 2 * step
    while around > EXACT / 2:
        tried = lag + np.linspace(-around, around, 21)
        lag = tried[int(np.argmax([sum(_fit_at(a, b, x) for a, b in pairs) for x in tried]))]
        around /= 5
    return float(lag)
