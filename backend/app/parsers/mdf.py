"""MDF 3/4 reading with asammdf."""

import html
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
from asammdf import MDF
from asammdf import Signal as MdfSignal

from app.parsers.can_log import CanLogInfo
from app.parsers.mdf_frames import FrameGroup, MdfFrames, frame_group, is_part
from app.storage.series_file import Steps, steps_of

TIME_SYNC = 1  # MDF4 channel sync type for time
ONLY_BYTES = 1  # flag of an MDF4 group
# States of a signal that are kept with its name, to find it by them. All signals are sent to the
# browser together. A longer table is only read when somebody opens the signal.
MOST_STATES = 100
MOST_STATES_READ = 10_000
MOST_OF_RANGE = 256  # numbers with the same text
MOST_RANGES_TOLD = 20  # in a description
ORIGIN_PARTS = " · "
NO_SOURCE = "Channel inserted by Python Script"  # what asammdf writes if there is none
_XML_TEXT = re.compile(r"<(?:\w+:)?TX\b[^>]*>(.*?)</(?:\w+:)?TX>", re.DOTALL)


@dataclass
class MdfChannel:
    index: int
    name: str
    unit: str
    comment: str
    value_table: dict[str, str] | None = None
    origin: str = ""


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
    frames: list[FrameGroup] = field(default_factory=list)


@dataclass
class ConvertedChannel:
    index: int
    values: pa.Array
    kind: str
    discrete: bool
    value_table: dict[str, str] | None
    steps: Steps | None = None  # in which it may have been recorded


class MdfReader:
    def __init__(self, path: Path, temporary_folder: Path):
        self._tmp = temporary_folder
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
        groups, warnings, frames = [], [], []
        for gp, group in enumerate(mdf.groups):
            master = mdf.masters_db.get(gp)
            label = self._group_name(gp, group)
            samples = int(group.channel_group.cycles_nr)
            if getattr(group.channel_group, "flags", 0) & ONLY_BYTES:
                continue  # of a signal with values of any length, which is in another group
            if master is None:
                warnings.append(f"Group '{label}' has no time channel and is not shown.")
                continue
            # MDF 3 only has time masters; MDF 4 also allows angle, distance and index.
            if getattr(group.channels[master], "sync_type", TIME_SYNC) != TIME_SYNC:
                warnings.append(f"Group '{label}' is not recorded over time and is not shown.")
                continue
            found = frame_group(gp, label, group)
            if found:
                frames.append(found)
            # Next to its frames, a group can have the signals that the logger has read from them.
            channels = [
                MdfChannel(ch, c.name, _unit(c), _about(c), _few_states(c), _origin(c))
                for ch, c in enumerate(group.channels)
                if ch != master and not (found and is_part(c.name, found.kind))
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
        return MdfCatalog(groups, start_ns, warnings, frames=frames)

    def frames(self, catalog: MdfCatalog) -> MdfFrames:
        info = CanLogInfo(catalog.start_time_ns, [*catalog.warnings])
        return MdfFrames(self._mdf, catalog.frames, info, self._tmp)

    @staticmethod
    def _group_name(gp: int, group) -> str:
        cg = group.channel_group
        name = getattr(cg, "acq_name", "") or _plain(getattr(cg, "comment", ""))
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
                _convert(ch, sig, order, stored[ch]) for ch, sig in zip(batch, signals, strict=True)
            ]
            yield t_ns, converted


def _convert(index: int, sig: MdfSignal, order: np.ndarray | None, channel) -> ConvertedChannel:
    samples = np.asarray(sig.samples)
    mask = None
    if sig.invalidation_bits is not None:
        mask = np.asarray(sig.invalidation_bits, dtype=bool)
    if order is not None:
        samples = samples[order]
        mask = mask[order] if mask is not None else None

    if samples.ndim != 1 or samples.dtype.names:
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
    table = _value_table(channel)
    discrete = table is not None or samples.dtype.kind in "iub"
    values = pa.array(samples, mask=mask)
    return ConvertedChannel(index, values, "numeric", discrete, table, _steps(channel))


def _steps(channel) -> Steps | None:
    """Of a linear conversion. Others can have the same letters, so `write` checks each value."""
    conversion = channel.conversion
    if conversion is None:
        return None
    return steps_of(_item(conversion, "a"), _item(conversion, "b"))


def _item(conversion, name: str):
    try:
        return conversion[name]
    except KeyError, AttributeError, TypeError:
        return None


def _text_of(conversion, i: int):
    text = (getattr(conversion, "referenced_blocks", None) or {}).get(f"text_{i}")
    return _item(conversion, f"text_{i}") if text is None else text


def _value_table(channel, most: int = MOST_STATES_READ) -> dict[str, str] | None:
    """The texts of single values (MDF 4 conversion type 7, MDF 3 type 11) or of ranges (MDF 4
    type 8, MDF 3 type 12). A range has too many numbers when the table gets longer than `most`:
    then it is only there with its first one."""
    conversion = channel.conversion
    if conversion is None:
        return None
    if ranges := _ranges(conversion):
        return _table_of(ranges, most) if _is_state(channel, ranges) else None
    table: dict[str, str] = {}
    for i in range(most):
        value = _item(conversion, f"val_{i}")
        if value is None:
            value = _item(conversion, f"param_val_{i}")
        text = _text_of(conversion, i)
        if value is None or text is None:
            break
        if isinstance(text, bytes) and float(value).is_integer():
            table[str(int(value))] = _text(text)
    return table or None


def _ranges(conversion) -> list[tuple[float, float, str | None]]:
    """From, to, and the text. None: not a text, but another conversion."""
    found = []
    for i in range(MOST_STATES_READ):
        low, high = _item(conversion, f"lower_{i}"), _item(conversion, f"upper_{i}")
        text = _text_of(conversion, i)
        if low is None or high is None or text is None:
            break
        found.append((float(low), float(high), _text(text) if isinstance(text, bytes) else None))
    return found


def _is_whole(channel) -> bool:
    """By the data type, which has other numbers in MDF 3. 2 and 3 are decimals there."""
    newer = hasattr(channel, "sync_type")
    return channel.data_type in ({0, 1, 2, 3} if newer else {0, 1, 9, 10, 13, 14})


def _is_state(channel, ranges: list[tuple[float, float, str | None]]) -> bool:
    """A speed with a text for 254 is still a number, and so is what is measured with decimals"""
    default = (getattr(channel.conversion, "referenced_blocks", None) or {}).get("default_addr")
    return (
        _is_whole(channel)
        and not _unit(channel)
        and isinstance(default, bytes | None)
        and all(text is not None for *_, text in ranges)
    )


def _table_of(ranges: list[tuple[float, float, str | None]], most: int) -> dict[str, str] | None:
    table: dict[str, str] = {}
    for n, (low, high, text) in enumerate(ranges):
        ends = [x for x in (low, high) if math.isfinite(x)]
        if not text or not ends:
            continue
        first, last = math.ceil(ends[0]), math.floor(ends[-1])
        # Each of the ranges that follow needs a place too.
        if last - first >= min(MOST_OF_RANGE, most - len(table) - (len(ranges) - n - 1)):
            last = first
        for value in range(first, last + 1):
            table.setdefault(str(value), text)
    return table or None


def _few_states(channel) -> dict[str, str] | None:
    table = _value_table(channel, MOST_STATES + 1)
    return table if table and len(table) <= MOST_STATES else None


def _range_texts(channel) -> str:
    """What the ranges of a number are called, for its description"""
    ranges = _ranges(channel.conversion) if channel.conversion is not None else []
    if not ranges or _is_state(channel, ranges):
        return ""
    some = [
        f"{low:g}: {text}" if low == high else f"{low:g} to {high:g}: {text}"
        for low, high, text in ranges
        if text
    ]
    return ", ".join(some[:MOST_RANGES_TOLD])


def _origin(channel) -> str:
    """The control unit or device of this signal, and where it is in there"""
    source = getattr(channel, "source", None)
    parts = [_plain(getattr(source, x, "")) for x in ("name", "path")]
    return ORIGIN_PARTS.join(dict.fromkeys(x for x in parts if x and x != NO_SOURCE))[:512]


def _about(channel) -> str:
    """The description, and the other name if it has one. MDF 3 has two places for the text."""
    text = _plain(getattr(channel, "comment", "")) or _plain(getattr(channel, "description", ""))
    others = [
        name
        for name, kind in (getattr(channel, "display_names", None) or {}).items()
        if kind.startswith("display") and name != channel.name and name not in text
    ]
    if ranges := _range_texts(channel):
        others.append(ranges)
    return " ".join([text, *(f"({x})" for x in others)]).strip()


def _plain(value) -> str:
    """The text of a comment. MDF 4 often has it as XML, with other things around it."""
    text = _text(value)
    if not text.startswith("<"):
        return text
    if found := _XML_TEXT.search(text):
        return html.unescape(found[1]).strip()
    return "" if re.match(r"<(\?xml|(\w+:)?[A-Z]{2}comment)\b", text) else text


def _text(value) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return (value or "").strip("\0 ")


def _unit(channel) -> str:
    unit = getattr(channel, "unit", "") or ""
    if not unit and getattr(channel, "conversion", None) is not None:
        unit = getattr(channel.conversion, "unit", "") or ""
    return _text(unit)[:64]
