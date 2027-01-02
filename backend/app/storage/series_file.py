"""The Parquet files with the samples of signals. Only this module knows how they are packed.

- Many signals were recorded as whole numbers, such as 2215 for 22.15 °C. Those are far smaller than
  the decimals. So a column can have the whole numbers, and its factor and offset are in the file.
  This is only done where every sample comes back exactly, down to the last bit.
- Who reads such a file in another way gets numbers without their factor. tests/test_borders.py has
  the list of those that read Parquet files themselves.
"""

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROW_GROUP = 100_000
TIME = "t_ns"
STEPS = b"meadas_steps"  # factor and offset, in the notes of a column
_MOST = 2**53  # a larger whole number is not exact as a decimal
_TRIED = 20_000  # samples, to find out which encoding is the smallest
_FEW = 500  # samples. A file with less is small however it is packed
_ZSTD = {"compression": "zstd", "compression_level": 3}


@dataclass(frozen=True)
class Steps:
    """value = whole number * factor + offset"""

    factor: float
    offset: float


def steps_of(factor, offset) -> Steps | None:
    """For numbers from a file, which can be anything"""
    try:
        found = Steps(float(factor), float(offset))
    except TypeError, ValueError, OverflowError:
        return None
    usable = math.isfinite(found.factor) and math.isfinite(found.offset) and found.factor != 0
    return found if usable else None


# ---------------------------------------------------------------- writing


def write(path: Path, t_ns: np.ndarray, columns: dict, steps: dict[str, Steps] | None = None):
    """Samples that are sorted by time. `steps` is how a column may have been recorded. It can be
    wrong: the column then stays as it is."""
    fields, arrays = [pa.field(TIME, pa.int64())], [pa.array(t_ns, pa.int64())]
    for name, values in columns.items():
        values = values if isinstance(values, pa.Array) else pa.array(values)
        about, x = None, (steps or {}).get(name)
        if x and (whole := _in_steps(values, x)) is not None:
            values, about = whole, {STEPS: json.dumps([x.factor, x.offset]).encode()}
        fields.append(pa.field(name, values.type, metadata=about))
        arrays.append(values)
    table = pa.table(arrays, schema=pa.schema(fields))
    pq.write_table(table, path, row_group_size=ROW_GROUP, **_ZSTD, **_encodings(table))


def _in_steps(values: pa.Array, x: Steps) -> pa.Array | None:
    """The whole numbers, or None if one of the values would not come back exactly."""
    if not pa.types.is_float64(values.type):
        return None
    none = values.is_null().to_numpy(zero_copy_only=False) if values.null_count else None
    plain = pc.fill_null(values, x.offset).to_numpy(zero_copy_only=False)
    whole, low, high = np.empty(len(plain), "int64"), 0, 0
    for i in range(0, len(plain), ROW_GROUP):  # a part that does not fit ends it early
        part = plain[i : i + ROW_GROUP]
        with np.errstate(all="ignore"):
            near = np.rint((part - x.offset) / x.factor)
        if not (np.abs(near) < _MOST).all():  # also false for NaN
            return None
        found = near.astype("int64")
        if none is not None:
            found[none[i : i + ROW_GROUP]] = 0
        back = found * x.factor + x.offset
        same = back.view("int64") == part.view("int64")  # the bits, so that -0.0 is not 0.0
        if none is not None:
            same |= none[i : i + ROW_GROUP]
        if not same.all():
            return None
        whole[i : i + ROW_GROUP] = found
        low, high = min(low, int(found.min())), max(high, int(found.max()))
    kind = next(k for k in ("int8", "int16", "int32", "int64") if np.iinfo(k).min <= low
                and high <= np.iinfo(k).max)  # fmt: skip
    return pa.array(whole.astype(kind), mask=none)


def _encodings(table: pa.Table) -> dict:
    """A list of the different values is best for states, and the differences are for what changes
    slowly. Nobody knows before, so both are tried with some of the samples."""
    other = {}
    for field in table.schema:
        if pa.types.is_integer(field.type):
            other[field.name] = "DELTA_BINARY_PACKED"
        elif pa.types.is_float32(field.type) or pa.types.is_float64(field.type):
            other[field.name] = "BYTE_STREAM_SPLIT"
    names = table.schema.names
    if table.num_rows >= _FEW:
        some = table.slice(max(table.num_rows - _TRIED, 0) // 2, _TRIED)
        listed = _sizes(some, {"use_dictionary": True})
        plain = [x for x in names if x not in other]
        changed = _sizes(some, {"use_dictionary": plain, "column_encoding": other})
        other = {x: e for x, e in other.items() if x == TIME or changed[x] < listed[x]}
    else:
        other = {TIME: other[TIME]}
    return {"use_dictionary": [x for x in names if x not in other], "column_encoding": other}


def _sizes(table: pa.Table, options: dict) -> dict[str, int]:
    to = pa.BufferOutputStream()
    pq.write_table(table, to, write_statistics=False, **_ZSTD, **options)
    group = pq.read_metadata(pa.BufferReader(to.getvalue())).row_group(0)
    return {
        name: group.column(i).total_compressed_size for i, name in enumerate(table.schema.names)
    }


# ---------------------------------------------------------------- reading


class SeriesFile:
    """Gives the samples as they were recorded, whatever they look like in the file. One instance
    must not be read from several threads."""

    def __init__(self, path: Path):
        self.path = path
        self._file = pq.ParquetFile(path, memory_map=True)
        self.metadata = self._file.metadata

    def read_row_group(self, i: int, columns: list[str], use_threads: bool = True) -> pa.Table:
        found = self._file.read_row_group(i, columns=columns, use_threads=use_threads)
        return _restored(self.path, found)

    def batches(self, rows: int, columns: list[str]):
        """Tables with at most so many rows"""
        for batch in self._file.iter_batches(rows, columns=columns):
            yield _restored(self.path, pa.Table.from_batches([batch]))


def read(path: Path, columns: list[str], filters=None) -> pa.Table:
    """`filters` can only be on the time."""
    return _restored(path, pq.read_table(path, columns=columns, filters=filters))


def _restored(path: Path, found: pa.Table) -> pa.Table:
    steps = _steps(path)
    for i, name in enumerate(found.column_names):
        if x := steps.get(name):
            whole = pc.cast(found[name], pa.float64())
            found = found.set_column(i, name, pc.add(pc.multiply(whole, x.factor), x.offset))
    return found


@lru_cache(maxsize=1024)
def _steps(path: Path) -> dict[str, Steps]:
    """Of the columns that have whole numbers instead of their values. Files are immutable."""
    found = {}
    for field in pq.read_schema(path, memory_map=True):
        if field.metadata and (about := field.metadata.get(STEPS)):
            found[field.name] = Steps(*json.loads(about))
    return found


def type_of(path: Path, schema: pa.Schema, column: str) -> pa.DataType:
    """Of the samples, not of what is in the file"""
    return pa.float64() if column in _steps(path) else schema.field(column).type


def sql(path: Path, column: str) -> str:
    """The samples as DOUBLE, for DuckDB. NULL where there is none."""
    if x := _steps(path).get(column):
        # As texts: DuckDB would take 0.01 for a DECIMAL.
        return f"(\"{column}\"::DOUBLE * '{x.factor!r}'::DOUBLE + '{x.offset!r}'::DOUBLE)"
    return f'"{column}"::DOUBLE'


def limits(path: Path, column: str, low: float, high: float) -> tuple[float, float]:
    """The smallest and the largest sample, from the notes of Parquet about the column."""
    if x := _steps(path).get(column):
        low, high = sorted((low * x.factor + x.offset, high * x.factor + x.offset))
    return low, high
