"""MDF 3/4 reading with asammdf."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
from asammdf import MDF
from asammdf import Signal as MdfSignal

from app.parsers import mdf_formula  # also makes asammdf use it

TIME_SYNC = 1  # MDF4 channel sync type for time


@dataclass
class MdfChannel:
    index: int
    name: str
    unit: str
    comment: str


@dataclass
class MdfGroup:
    index: int
    name: str
    source: str
    samples: int
    channels: list[MdfChannel]


@dataclass
class MdfCatalog:
    groups: list[MdfGroup]
    start_time_ns: int | None
    warnings: list[str] = field(default_factory=list)
    duration_ns: int | None = None  # of an MDF file, only known after its signals are read


@dataclass
class ConvertedChannel:
    index: int
    values: pa.Array
    kind: str
    discrete: bool
    value_table: dict[str, str] | None


class MdfReader:
    def __init__(self, path: Path, temporary_folder: Path):
        try:
            self._mdf = MDF(path, temporary_folder=str(temporary_folder))
        except OSError, MemoryError:
            raise  # a problem of the server, not of the file
        except Exception as exc:  # asammdf fails in many ways, with texts only for programmers
            raise ValueError("This file is damaged or incomplete and cannot be read.") from exc

    def close(self) -> None:
        self._mdf.close()

    def catalog(self) -> MdfCatalog:
        mdf = self._mdf
        groups, warnings = [], []
        for gp, group in enumerate(mdf.groups):
            master = mdf.masters_db.get(gp)
            label = self._group_name(gp, group)
            samples = int(group.channel_group.cycles_nr)
            if master is None:
                warnings.append(f"Group '{label}' has no time channel and is not shown.")
                continue
            # MDF 3 only has time masters; MDF 4 also allows angle, distance and index.
            if getattr(group.channels[master], "sync_type", TIME_SYNC) != TIME_SYNC:
                warnings.append(f"Group '{label}' is not recorded over time and is not shown.")
                continue
            if not mdf_formula.supported(group.channels[master].conversion):
                warnings.append(
                    f"The time of group '{label}' has a formula that is not supported, "
                    "so the group is not shown."
                )
                continue
            names = {c.name for c in group.channels}
            if names & {"CAN_DataFrame", "CAN_RemoteFrame", "CAN_ErrorFrame", "LIN_Frame"}:
                warnings.append(
                    f"Group '{label}' contains raw bus frames. Raw frames inside MF4 files "
                    "are not supported yet."
                )
                continue
            channels = [
                MdfChannel(ch, c.name, _unit(c), _text(getattr(c, "comment", "")))
                for ch, c in enumerate(group.channels)
                if ch != master
            ]
            if channels:
                source = getattr(group.channel_group, "acq_source", None)
                groups.append(
                    MdfGroup(gp, label, getattr(source, "name", "") or "", samples, channels)
                )
        start = mdf.start_time
        # Integer arithmetic: float epoch seconds would lose sub-microsecond digits.
        start_ns = None
        if start and start.year > 1980:
            start_ns = int(start.timestamp()) * 1_000_000_000 + start.microsecond * 1000
        return MdfCatalog(groups, start_ns, warnings)

    @staticmethod
    def _group_name(gp: int, group) -> str:
        cg = group.channel_group
        name = getattr(cg, "acq_name", "") or _text(getattr(cg, "comment", ""))
        return name.splitlines()[0][:200] if name else f"Group {gp + 1}"

    def read(
        self, group: int, channels: Sequence[int], samples: int, batch_bytes: int
    ) -> Iterator[tuple[np.ndarray, list[ConvertedChannel]]]:
        """Yield (t_ns, channels) batches small enough for the memory budget.

        Channels keep the given order, so the caller puts the selected ones first.
        `select` reads the group once per batch; it is used instead of
        `iter_to_dataframe`, whose peak memory is far above the requested limit.
        """
        # 8 bytes for the raw value, 8 for the converted one.
        per_batch = max(1, batch_bytes // max(samples * 16, 1))
        for i in range(0, len(channels), per_batch):
            batch = channels[i : i + per_batch]
            signals = self._mdf.select(
                [(None, group, ch) for ch in batch],
                ignore_value2text_conversions=True,
                copy_master=False,
            )
            t = signals[0].timestamps
            t_ns = np.rint(np.asarray(t, "float64") * 1e9).astype("int64")
            order = None
            if len(t_ns) > 1 and np.any(t_ns[1:] < t_ns[:-1]):
                order = np.argsort(t_ns, kind="stable")
                t_ns = t_ns[order]
            stored = self._mdf.groups[group].channels
            converted = [
                _convert(ch, sig, order, stored[ch].conversion)
                for ch, sig in zip(batch, signals, strict=True)
            ]
            yield t_ns, converted


def _convert(index: int, sig: MdfSignal, order: np.ndarray | None, conversion) -> ConvertedChannel:
    samples = np.asarray(sig.samples)
    mask = None
    if sig.invalidation_bits is not None:
        mask = np.asarray(sig.invalidation_bits, dtype=bool)
    if order is not None:
        samples = samples[order]
        mask = mask[order] if mask is not None else None

    if samples.ndim != 1 or samples.dtype.names or not mdf_formula.supported(conversion):
        empty = pa.nulls(len(samples), pa.float64())
        return ConvertedChannel(index, empty, "unsupported", False, None)
    if samples.dtype.kind in "SUO":
        text = [
            v.decode("utf-8", "replace").rstrip("\0") if isinstance(v, bytes) else str(v)
            for v in samples.tolist()
        ]
        return ConvertedChannel(index, pa.array(text, pa.string(), mask=mask), "text", True, None)

    if samples.dtype.kind == "f" and samples.dtype.itemsize < 4:
        samples = samples.astype("float32")
    if not samples.dtype.isnative:
        samples = samples.astype(samples.dtype.newbyteorder("="))
    table = _value_table(conversion)
    discrete = table is not None or samples.dtype.kind in "iub"
    return ConvertedChannel(index, pa.array(samples, mask=mask), "numeric", discrete, table)


def _value_table(conversion) -> dict[str, str] | None:
    """Value-to-text table (MDF4 conversion type 7, MDF3 type 11)."""
    if conversion is None:
        return None
    table: dict[str, str] = {}
    blocks = getattr(conversion, "referenced_blocks", None) or {}
    for i in range(10_000):
        try:
            value = conversion[f"val_{i}"]
        except KeyError, AttributeError, TypeError:
            try:
                value = conversion[f"param_val_{i}"]
            except KeyError, AttributeError, TypeError:
                break
        text = blocks.get(f"text_{i}")
        if text is None:
            try:
                text = conversion[f"text_{i}"]
            except KeyError, AttributeError, TypeError:
                break
        if isinstance(text, bytes) and float(value).is_integer():
            table[str(int(value))] = text.decode("utf-8", "replace").rstrip("\0 ")
    return table or None


def _text(value) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return (value or "").strip("\0 ")


def _unit(channel) -> str:
    unit = getattr(channel, "unit", "") or ""
    if not unit and getattr(channel, "conversion", None) is not None:
        unit = getattr(channel.conversion, "unit", "") or ""
    return _text(unit)[:64]
