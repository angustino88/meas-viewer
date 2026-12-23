"""What signals do while conditions are true, for a search over several recordings."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


@dataclass
class Values:
    """Of one signal: over the whole recording, and in each time range. NaN: no valid sample."""

    low: float
    high: float
    mean: float
    at: np.ndarray  # at the start of each range
    lows: np.ndarray
    highs: np.ndarray


def measure(path: Path, column: str, starts: np.ndarray, stops: np.ndarray) -> Values:
    """Reads one row group at a time, because a recording can be larger than the memory.

    The ranges are sorted and do not overlap. A stop is the first time that is no longer in
    the range. A value counts from its sample until the next one, as in the event search, so
    the one before the start is a part of the range too.
    """
    at = np.full(len(starts), np.nan)
    lows, highs = np.full(len(starts), np.inf), np.full(len(starts), -np.inf)
    low, high, total, count = np.inf, -np.inf, 0.0, 0
    file = pq.ParquetFile(path, memory_map=True)
    for i in range(file.metadata.num_row_groups):
        table = file.read_row_group(i, columns=["t_ns", column])
        if not table.num_rows:
            continue
        t, v = table["t_ns"].to_numpy(), _numbers(table[column].combine_chunks())
        valid = v[np.isfinite(v)]
        if len(valid):
            low, high = min(low, valid.min()), max(high, valid.max())
            total, count = total + float(valid.sum()), count + len(valid)
        # The last sample at the start counts. A later row group can have a better one.
        held = np.searchsorted(t, starts, side="right") - 1
        at = np.where(held >= 0, v[np.maximum(held, 0)], at)
        first, end = np.searchsorted(t, starts), np.searchsorted(t, stops)
        for k in np.flatnonzero(end > first):
            part = v[first[k] : end[k]]
            if len(part := part[np.isfinite(part)]):
                lows[k], highs[k] = min(lows[k], part.min()), max(highs[k], part.max())
    lows, highs = np.fmin(lows, at), np.fmax(highs, at)
    return Values(
        low=low if count else np.nan,
        high=high if count else np.nan,
        mean=total / count if count else np.nan,
        at=at,
        lows=np.where(np.isfinite(lows), lows, np.nan),
        highs=np.where(np.isfinite(highs), highs, np.nan),
    )


def _numbers(column: pa.Array) -> np.ndarray:
    if pa.types.is_boolean(column.type):
        column = pc.cast(column, pa.uint8())
    v = pc.fill_null(column, 0).to_numpy(zero_copy_only=False).astype("float64")
    v[~column.is_valid().to_numpy(zero_copy_only=False)] = np.nan
    v[~np.isfinite(v)] = np.nan
    return v
