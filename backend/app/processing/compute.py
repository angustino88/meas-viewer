"""Calculates a computed signal and stores it like any recorded one.

From then on charts, probes, statistics, events and exports treat it like every other
signal, because they only know Parquet files.
"""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from app.core.db import session_scope
from app.domain.models import ChannelGroup, Signal
from app.processing.formula import Formula, Series
from app.processing.series import write_series
from app.query.duck import cursor
from app.storage.local import LocalStorage

MAX_SAMPLES = 50_000_000  # of all inputs together, about 800 MB


def read_columns(path: Path, columns: list[str], start: int, end: int) -> dict[str, Series]:
    """Several signals of one message in [start, end], read at once."""
    filters = [("t_ns", ">=", start), ("t_ns", "<=", end)]
    table = pq.read_table(path, columns=["t_ns", *columns], filters=filters)
    t = table["t_ns"].to_numpy()
    found = {}
    for name in columns:
        v = pc.cast(table[name], pa.float64(), safe=False).to_numpy()  # null becomes NaN
        found[name] = Series(t, np.where(np.isfinite(v), v, np.nan))
    return found


def read_series(
    path: Path,
    column: str,
    start: int | None = None,
    end: int | None = None,
    neighbours: bool = False,
) -> Series:
    """Original samples, all of them or those in [start, end].

    With `neighbours` also one before and one after, without which nobody knows the value
    at the start of the range, or whether the last one still holds at its end.
    """
    filters = None
    if start is not None and end is not None:
        if neighbours:
            before, after = (
                cursor()
                .execute(
                    "SELECT max(t_ns) FILTER (t_ns < $a), min(t_ns) FILTER (t_ns > $b) "
                    "FROM read_parquet($p)",
                    {"p": str(path), "a": start, "b": end},
                )
                .fetchone()
            )
            start = start if before is None else before
            end = end if after is None else after
        filters = [("t_ns", ">=", start), ("t_ns", "<=", end)]
    table = pq.read_table(path, columns=["t_ns", column], filters=filters)
    v = pc.cast(table[column], pa.float64(), safe=False).to_numpy()  # null becomes NaN
    return Series(table["t_ns"].to_numpy(), np.where(np.isfinite(v), v, np.nan))


def compute_group(
    measurement_id: str,
    group_id: str,
    storage: LocalStorage,
    report: Callable[[float | None], None],
) -> None:
    folder = storage.processed_dir(measurement_id)
    with session_scope() as s:
        signal = s.get_one(ChannelGroup, group_id).signals[0]
        signal_id, formula = signal.id, Formula(signal.formula)
        sources, total = {}, 0
        for name, input_id in signal.inputs.items():
            x = s.get(Signal, input_id)
            if x is None:
                raise ValueError(f"{name} is no longer in this recording.")
            if x.kind != "numeric":
                raise ValueError(f"{name} has no numbers.")
            if x.file is None:
                raise ValueError(f"{name} is not loaded. Try again.")
            sources[name] = (folder / x.file, x.column)
            total += pq.read_metadata(folder / x.file).num_rows
    if total > MAX_SAMPLES:
        raise ValueError(f"The signals have more than {MAX_SAMPLES // 1_000_000} million samples.")

    inputs = {}
    for name, (path, column) in sources.items():
        inputs[name] = read_series(path, column)
        report(None)
    # Signals of one group have equal times. Knowing this saves aligning them.
    for name, x in inputs.items():
        for other in inputs.values():
            if other is not x and len(other.t) == len(x.t) and np.array_equal(other.t, x.t):
                inputs[name].t = other.t
                break
    result = formula.evaluate(inputs)
    report(None)
    values = pa.array(result.v, mask=~np.isfinite(result.v))
    file = write_series(
        storage, measurement_id, f"computed/{group_id}", result.t, {"value": values}
    )
    with session_scope() as s:
        signal = s.get_one(Signal, signal_id)
        signal.file, signal.column = file, "value"
        signal.group.sample_count = len(result.t)
