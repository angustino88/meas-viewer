"""ByteSoup reading (.bs, .bytesoup) with bytesoup_reader.

That package is internal and not on PyPI. `infra/wheels/README.md` says how it gets into the image.
Without it, everything else works and these files are refused before they are uploaded.

Each recorded interface is a C++ structure. It becomes a group, and each number in it a signal,
with a name such as `position.lat` or `sensors[0]`.
"""

import hashlib
import logging
import re
import time
from array import array
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pyarrow as pa

from app.parsers.mdf import ConvertedChannel, MdfCatalog, MdfChannel, MdfGroup

log = logging.getLogger(__name__)

FORMATS = {"bs", "bytesoup"}
MAX_ARRAY = 64  # longer ones are pictures and other raw data, not signals
YEAR_1980 = 315_532_800 * 10**9  # earlier times are those of a clock that does not know the date
ROWS = 10_000  # samples that are held as Python objects at the same time
CELLS = 4_000_000  # and their values: a structure can have more than 10,000
MAX_NAME, MAX_INTERFACE = 512, 255  # of the columns in the database
FAR = 10  # times the length of the recording: samples after such a gap would hide all others
FAR_NS = 60 * 10**9  # and at least this
FEW = 0.1  # of the samples, before and after the others, can be far away
LAST_NS = 2**63 - 1  # for a clock that is not set, some software writes the largest number
NAMED = 5  # in a warning, the others are only counted

Report = Callable[[float | None], None]


def is_bytesoup(fmt: str) -> bool:
    return fmt in FORMATS


def available() -> bool:
    return find_spec("bytesoup_reader") is not None


def leaves(value, name: str, found: dict[str, int | float | bool], skipped: set[str]) -> None:
    """All numbers of a sample with their names. Pointers are None, and are left out."""
    if isinstance(value, bool | int | float):
        found[name] = value
    elif isinstance(value, dict):
        for key, x in value.items():
            leaves(x, f"{name}.{key}" if name else key, found, skipped)
    elif isinstance(value, list):
        if len(value) > MAX_ARRAY:
            skipped.add(name)
            return
        for i, x in enumerate(value):
            leaves(x, f"{name}[{i}]", found, skipped)


def short(name: str) -> str:
    """Tuples and similar types of C++ hold the rest of themselves. `m_rest.m_rest.m_rest.x` becomes
    `m_rest×3.x`. The same name always gives the same result, so displays fit other recordings."""
    name = re.sub(
        r"(?<![^.])([^.]+)(?:\.\1){2,}(?![^.])",
        lambda m: f"{m[1]}×{m[0].count('.') + 1}",
        name,
    )
    return _fitted(name, MAX_NAME)


def _fitted(name: str, limit: int) -> str:
    """Start and end of a name that is still too long. The digest keeps different ones apart."""
    if len(name) <= limit:
        return name
    middle = f"…{hashlib.sha256(name.encode()).hexdigest()[:8]}…"
    start = (limit - len(middle)) // 2
    return name[:start] + middle + name[start + len(middle) - limit :]


def span(times: np.ndarray) -> tuple[int, int]:
    """Where a recording begins and ends. A few samples can have a time that is far from all others:
    settings that were sent long before, or 0 from a clock that was not set. They would make a
    recording of seconds hours long, and nobody would find the curves in it."""
    times = np.sort(times)
    a, b = int(len(times) * FEW), len(times) - 1 - int(len(times) * FEW)
    far = max(FAR * int(times[b] - times[a]), FAR_NS)
    gaps = np.flatnonzero(np.diff(times) > far)  # after these samples
    before, after = gaps[gaps < a], gaps[gaps >= b]
    first = before[-1] + 1 if len(before) else 0
    last = after[0] if len(after) else len(times) - 1
    return int(times[first]), int(times[last])


def _empty(times: np.ndarray, start: int, end: int) -> tuple[int, int] | None:
    """The part without samples, when it is nearly all of the recording: from and to, after its
    start. Here, too many samples are on both sides to say which of them have the wrong time."""
    times = np.sort(times[(times >= start) & (times <= end)])
    if len(times) < 2:
        return None
    i = int(np.argmax(np.diff(times)))
    a, b = int(times[i]) - start, int(times[i + 1]) - start
    return (a, b) if b - a > max(FAR * (end - start - (b - a)), FAR_NS) else None


@dataclass
class _Interface:
    first: int
    last: int
    samples: int = 0
    names: list[str] = field(default_factory=list)


class _Ticker:
    """Reports at most once per second, because every report is a transaction."""

    def __init__(self, report: Report):
        self._report, self._last = report, time.monotonic()

    def __call__(self, progress: float | None = None) -> None:
        if time.monotonic() - self._last >= 1:
            self._report(progress)
            self._last = time.monotonic()


class ByteSoupReader:
    def __init__(self, path: Path):
        self._path = path

    @contextmanager
    def _open(self):
        try:
            from bytesoup_reader import BytesoupReader
        except ImportError as exc:
            log.error("bytesoup_reader cannot be loaded: %s", exc)
            raise ValueError("This server cannot read ByteSoup files.") from exc
        try:
            reader = BytesoupReader(str(self._path))
        except OSError, MemoryError:
            raise  # a problem of the server, not of the file
        except Exception as exc:
            raise ValueError("This file is damaged or incomplete and cannot be read.") from exc
        with reader:
            yield reader

    @staticmethod
    def _interfaces(reader) -> dict[str, int]:
        """Name and expected number of samples of everything that can be read."""
        try:
            # Without those of the recorder itself, such as its log
            described = set(reader.get_class_reflections())
        except (RuntimeError, ValueError) as exc:
            raise ValueError(
                "This file does not describe its data (ClassInfo is missing), so it cannot be read."
            ) from exc
        return {
            x.name: x.message_count
            for x in reader.list_interfaces()
            if x.name in described and x.message_count > 0
        }

    def catalog(self, report: Report) -> MdfCatalog:
        """Reads the times of all samples, but the content of only the first one of each interface:
        their layout never changes."""
        found: dict[str, _Interface] = {}
        warnings: list[str] = []
        skipped: set[str] = set()
        unreadable: list[str] = []
        times = array("q")
        with self._open() as reader:
            expected = self._interfaces(reader)
            total, count, tick = max(sum(expected.values()), 1), 0, _Ticker(report)
            for name in expected:
                reader.register_interface(name)
            samples = iter(reader.read_samples(data_mode="lazy"))
            while expected:
                try:
                    sample = next(samples)
                except StopIteration:
                    break
                except Exception as exc:
                    # A truncated recording is common after a power loss. Keep what was read.
                    if not count:
                        raise ValueError(
                            "This file is damaged or incomplete and cannot be read."
                        ) from exc
                    log.warning("ByteSoup file ended early: %s", exc)
                    warnings.append(
                        f"The file is damaged or cut off after sample {count:,}. "
                        "Earlier samples are shown."
                    )
                    break
                name, t = sample.interface_name, min(sample.timestamp, LAST_NS)
                times.append(t)
                count += 1
                if name not in found:
                    found[name] = _Interface(t, t)
                    try:
                        content = sample.convert_to_py_datatypes()
                    except Exception as exc:
                        log.warning("Interface %s cannot be read: %s", name, exc)
                        unreadable.append(name)
                    else:
                        values: dict[str, int | float | bool] = {}
                        large: set[str] = set()
                        leaves(content, "", values, large)
                        skipped |= {f"{name}.{short(x)}" if x else name for x in large}
                        found[name].names = list(values)
                x = found[name]
                x.samples, x.first, x.last = x.samples + 1, min(x.first, t), max(x.last, t)
                tick(min(count / total, 1.0))
        if not times:
            raise ValueError("No samples were found in this file.")
        every = np.frombuffer(times, "int64")
        first, last = span(every)
        if n := int(np.count_nonzero((every < first) | (every > last))):
            of = sorted(name for name, x in found.items() if x.first < first or x.last > last)
            warnings.append(
                f"{n:,} {'sample has a time' if n == 1 else 'samples have times'} far away from "
                "all others, for example of a clock that was not set. Shown at the start or end of "
                f"the recording: {_listed(of)}."
            )
        if empty := _empty(every, first, last):
            a, b = (f"{x / 1e9:,.1f} s" for x in empty)
            warnings.append(
                f"Nothing was recorded between {a} and {b}. Zoom in before or after it to see the "
                "curves. Maybe the interfaces use different clocks."
            )
        if skipped:
            warnings.append(
                f"Arrays with more than {MAX_ARRAY} values, such as pictures, are not shown: "
                f"{_listed(sorted(skipped))}."
            )
        if unreadable:
            warnings.append(f"These interfaces cannot be read: {_listed(unreadable)}.")
        groups = [
            MdfGroup(
                index=i,
                name=_fitted(name, MAX_INTERFACE),
                source="",
                samples=x.samples,
                channels=[
                    # The comment has the whole name
                    MdfChannel(j, text, "", "" if text == leaf else leaf)
                    for j, leaf in enumerate(x.names)
                    for text in [short(leaf)]
                ],
            )
            for i, name in enumerate(expected)
            if (x := found.get(name)) and x.names
        ]
        start = first if first >= YEAR_1980 else None
        return MdfCatalog(groups, start, warnings, duration_ns=last - first)

    def first_ns(self, duration_ns: int, report: Report) -> int:
        """The time where the recording begins. Only needed when the catalog has no start time."""
        times, tick = array("q"), _Ticker(report)
        with self._open() as reader:
            for name in self._interfaces(reader):
                reader.register_interface(name)
            try:
                for sample in reader.read_samples(data_mode="lazy"):
                    times.append(min(sample.timestamp, LAST_NS))
                    tick()
            except RuntimeError, ValueError:
                pass  # cut off, as the catalog has already said
        if not times:
            return 0
        first, last = span(np.frombuffer(times, "int64"))
        # Without `span`, recordings began with the very first sample. Those from then still do.
        return first if last - first == duration_ns else min(times)

    def read(
        self,
        interface: str,
        channels: Sequence[tuple[int, str]],
        samples: int,
        start_ns: int,
        duration_ns: int,
        batch_bytes: int,
        report: Report,
    ) -> Iterator[tuple[np.ndarray, list[ConvertedChannel]]]:
        """Yield (t_ns, channels) batches small enough for the memory budget, as MdfReader does.

        `channels` are pairs of index and name. The file is read once per batch.
        """
        # 8 bytes for the value, 8 for its copy when the parts are put together.
        per_batch = max(1, batch_bytes // max(samples * 16, 1))
        for i in range(0, len(channels), per_batch):
            part = channels[i : i + per_batch]
            yield self._read(interface, part, samples, start_ns, duration_ns, report)

    def _read(
        self,
        interface: str,
        channels: Sequence[tuple[int, str]],
        samples: int,
        start_ns: int,
        duration_ns: int,
        report: Report,
    ) -> tuple[np.ndarray, list[ConvertedChannel]]:
        times: list[np.ndarray] = []
        parts: list[list[pa.Array]] = [[] for _ in channels]
        t: list[int] = []
        rows: list[list] = [[] for _ in channels]
        count, tick = 0, _Ticker(report)
        paths: list[str] = []  # the whole names of the channels
        at_once = min(ROWS, CELLS // len(channels) + 1)

        def flush() -> None:
            times.append(np.array(t, "int64"))
            t.clear()
            for part, row in zip(parts, rows, strict=True):
                part.append(_array(row))
                row.clear()

        with self._open() as reader:
            interface = next(
                (x for x in self._interfaces(reader) if _fitted(x, MAX_INTERFACE) == interface),
                interface,
            )
            reader.register_interface(interface)
            # Not beyond the samples of the catalog: after them, the file can be cut off.
            incoming = iter(reader.read_samples(data_mode="eager"))
            while count < samples:
                try:
                    sample = next(incoming)
                except StopIteration:
                    break
                if sample.interface_name != interface:
                    continue
                values: dict[str, int | float | bool] = {}
                leaves(sample.data, "", values, set())
                if not paths:
                    paths = _paths(values, [name for _, name in channels])
                t.append(min(max(sample.timestamp - start_ns, 0), duration_ns))  # see `span`
                for row, path in zip(rows, paths, strict=True):
                    row.append(values.get(path))
                count += 1
                if len(t) >= at_once:
                    flush()
                tick()
        if count < samples:
            raise ValueError(f"Only {count:,} of {samples:,} samples could be read.")
        flush()
        t_ns = np.concatenate(times)
        order = None
        if np.any(t_ns[1:] < t_ns[:-1]):
            order = np.argsort(t_ns, kind="stable")
            t_ns = t_ns[order]
        converted = []
        for (index, _), part in zip(channels, parts, strict=True):
            values = _joined(part)
            part.clear()
            if order is not None:
                values = values.take(pa.array(order))
            discrete = not pa.types.is_floating(values.type)
            converted.append(ConvertedChannel(index, values, "numeric", discrete, None))
        return t_ns, converted


def _paths(values: dict, names: list[str]) -> list[str]:
    """The whole names of signals. The first version saved these, so they are found too."""
    known = {short(x): x for x in values} | {x: x for x in values}
    if missing := [x for x in names if x not in known]:
        raise ValueError(f"These signals are not in this file: {_listed(missing)}.")
    return [known[x] for x in names]


def _array(values: list) -> pa.Array:
    try:
        return pa.array(values)
    except OverflowError:
        return pa.array(values, pa.uint64())


def _joined(parts: list[pa.Array]) -> pa.Array:
    """One array of the parts. Python has only one type for all integers, so a part with large
    numbers of a uint64 looks different from the others."""
    types = {x.type for x in parts}
    if pa.float64() in types:
        target = pa.float64()
    elif pa.uint64() in types:
        target = pa.uint64()
    elif pa.int64() in types:
        target = pa.int64()
    elif pa.bool_() in types:
        target = pa.uint8()
    else:
        target = pa.float64()
    return pa.concat_arrays([x.cast(target) for x in parts])


def _listed(names: list[str]) -> str:
    text = ", ".join(names[:NAMED])
    return text + (f" and {len(names) - NAMED} more" if len(names) > NAMED else "")
