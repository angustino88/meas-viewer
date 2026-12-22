"""Writes the original samples of signals into a file for other programs."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pa_csv
import pyarrow.parquet as pq
from asammdf import MDF
from asammdf import Signal as MdfSignal

from app.processing.compute import read_series
from app.processing.formula import Series, held

MAX_VALUES = 10_000_000  # cells of a CSV file, or samples of an MF4 file
ROWS = 100_000


class TooLarge(Exception):
    pass


@dataclass
class Source:
    path: Path
    column: str
    name: str
    unit: str
    group: str
    value_table: dict[str, str] | None


def count_samples(path: Path, start: int, end: int) -> int:
    """At most this many samples are in the range, from the statistics of the file."""
    meta, total = pq.read_metadata(path), 0
    for i in range(meta.num_row_groups):
        stats = meta.row_group(i).column(0).statistics
        if stats is None or (stats.min <= end and stats.max >= start):
            total += meta.row_group(i).num_rows
    return total


def _titles(sources: list[Source]) -> list[str]:
    names = [x.name for x in sources]
    titles = []
    for x in sources:
        title = x.name if names.count(x.name) == 1 else f"{x.group}.{x.name}"
        title += f" [{x.unit}]" if x.unit else ""
        while title in titles:
            title += "'"
        titles.append(title)
    return titles


def _seconds(t_ns: np.ndarray) -> pa.Array:
    """Exact seconds as text. Arrow would write small decimals as 5.00E-7."""
    whole, rest = np.divmod(t_ns, 10**9)
    decimals = pc.utf8_lpad(pa.array(rest).cast(pa.string()), 9, "0")
    return pc.binary_join_element_wise(pa.array(whole).cast(pa.string()), decimals, ".")


def write_csv(
    target: Path, sources: list[Source], start: int, end: int, raster_ns: int | None
) -> None:
    """One column per signal.

    With a raster every cell holds the last sample, as for the probes. Without one, there
    is a row for every recorded time, and cells are empty where a signal has no sample.
    """
    if raster_ns:
        if ((end - start) // raster_ns + 1) * len(sources) > MAX_VALUES:
            raise TooLarge
        t = np.arange(start, end + 1, raster_ns, dtype="int64")
    if sum(count_samples(p, start, end) for p in {x.path for x in sources}) > MAX_VALUES * 5:
        raise TooLarge
    series = [
        read_series(x.path, x.column, start, end, neighbours=bool(raster_ns)) for x in sources
    ]
    if not raster_ns:
        # Signals of one group share their times, so most of these arrays are equal.
        t = np.unique(np.concatenate([np.unique(x.t) for x in series]))
        if len(t) * len(series) > MAX_VALUES:
            raise TooLarge
    schema = pa.schema(
        [("Time [s]", pa.string()), *((name, pa.float64()) for name in _titles(sources))]
    )
    plain = pa_csv.WriteOptions(quoting_style="none")  # or every time would be in quotes
    with pa_csv.CSVWriter(target, schema, write_options=plain) as writer:
        for i in range(0, len(t), ROWS):
            rows = t[i : i + ROWS]
            columns = [_seconds(rows)]
            for x in series:
                v = held(x, rows) if raster_ns else _exactly(x, rows)
                columns.append(pa.array(v, mask=np.isnan(v)))
            writer.write_table(pa.Table.from_arrays(columns, schema=schema))


def _exactly(x: Series, t: np.ndarray) -> np.ndarray:
    """The sample at each time, NaN where there is none. Of several, the last one counts."""
    if not len(x.t):
        return np.full(len(t), np.nan)
    at = np.searchsorted(x.t, t, side="right") - 1
    return np.where((at >= 0) & (x.t[at] == t), x.v[at], np.nan)


def write_mf4(
    target: Path, sources: list[Source], start: int, end: int, start_time_ns: int | None
) -> None:
    """Every signal keeps its samples, unit and state names."""
    if sum(count_samples(x.path, start, end) for x in sources) > MAX_VALUES:
        raise TooLarge
    groups: dict[Path, list[Source]] = {}
    for x in sources:
        groups.setdefault(x.path, []).append(x)
    with MDF(version="4.10") as mdf:
        if start_time_ns is not None:
            mdf.start_time = datetime.fromtimestamp(start_time_ns / 1e9, UTC)
        for members in groups.values():
            signals = []
            for x in members:
                data = read_series(x.path, x.column, start, end)
                signals.append(
                    MdfSignal(
                        samples=data.v,
                        timestamps=data.t / 1e9,
                        name=x.name,
                        unit=x.unit,
                        conversion=_state_names(x.value_table),
                        invalidation_bits=np.isnan(data.v) if np.isnan(data.v).any() else None,
                    )
                )
            mdf.append(signals, acq_name=members[0].group, common_timebase=True)
        mdf.save(target, overwrite=True, compression=2)


def _state_names(table: dict[str, str] | None) -> dict | None:
    if not table:
        return None
    result = {}
    for i, (value, text) in enumerate(table.items()):
        result |= {f"val_{i}": float(value), f"text_{i}": text}
    return result
