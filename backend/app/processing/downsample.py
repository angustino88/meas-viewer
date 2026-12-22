"""Display-only point reduction. Probes and statistics never use this."""

import numpy as np
from tsdownsample import MinMaxDownsampler


def display_indices(t_ns: np.ndarray, values: np.ndarray, max_points: int) -> np.ndarray:
    """Indices that keep every visible peak and every gap.

    `values` is float with NaN for invalid samples. MinMax keeps the extremes but
    skips NaN, which would join the line across invalid data, so the first sample
    of each invalid run is added back.
    """
    n = len(values)
    if n <= max_points:
        return np.arange(n)
    invalid = np.isnan(values)
    gaps = np.flatnonzero(invalid & ~np.r_[False, invalid[:-1]])
    if len(gaps) > max_points // 2:
        gaps = gaps[np.linspace(0, len(gaps) - 1, max_points // 2).astype(int)]
    if len(gaps) == 1 and invalid.all():
        return np.array([0, n - 1])
    budget = max((max_points - len(gaps) - 2) // 2 * 2, 2)
    peaks = MinMaxDownsampler().downsample(t_ns, values, n_out=budget)
    return np.unique(np.concatenate([[0], peaks.astype("int64"), gaps, [n - 1]]))
