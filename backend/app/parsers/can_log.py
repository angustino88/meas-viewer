"""BLF and ASC reading. Yields batches of frames with exact int64 nanosecond times."""

import itertools
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path

import numpy as np
import pyarrow as pa
from can.io.asc import ASC_TRIGGER_REGEX, ASCReader
from can.io.blf import BLFReader

log = logging.getLogger(__name__)

FRAME_SCHEMA = pa.schema(
    [
        ("frame", pa.int64()),  # position in the file, the stable order of the trace
        ("t_ns", pa.int64()),  # from measurement start
        ("channel", pa.int16()),  # 1-based, as shown in CAN tools
        ("can_id", pa.int64()),
        ("extended", pa.bool_()),
        ("fd", pa.bool_()),
        ("brs", pa.bool_()),
        ("esi", pa.bool_()),
        ("remote", pa.bool_()),
        ("error", pa.bool_()),
        ("rx", pa.bool_()),
        ("dlc", pa.uint8()),
        ("data", pa.binary()),
    ]
)


@dataclass
class CanLogInfo:
    start_time_ns: int | None = None
    warnings: list[str] = field(default_factory=list)


class CanLogReader:
    """Common reader for BLF and ASC.

    Times are read relative to the measurement start. python-can can also return
    absolute epoch seconds, but a float64 holding today's epoch time only resolves
    about 238 ns, which would destroy the precision of the recording.
    """

    def __init__(self, path: Path, fmt: str):
        self.size = max(path.stat().st_size, 1)
        self.info = CanLogInfo()
        self.fmt = fmt
        if fmt == "blf":
            self._reader = BLFReader(path)
            start = self._reader.start_timestamp or 0.0
            if start > 0:
                # The BLF header stores the start time with millisecond resolution.
                self.info.start_time_ns = round(start * 1000) * 1_000_000
            self._reader.start_timestamp = 0.0
            if self._reader.file_size > self.size:
                # python-can stops silently at the end of the data.
                self.info.warnings.append(
                    "The file is cut off: it is smaller than its header says. "
                    "Frames up to that point are shown."
                )
        elif fmt == "asc":
            self._reader = ASCReader(path, relative_timestamp=True)
            self.info.start_time_ns = _asc_start(path)
        else:
            raise ValueError(f"Not a CAN log format: {fmt}")

    def progress(self) -> float:
        f = self._reader.file
        f = getattr(f, "buffer", f)  # text files wrap a byte buffer
        try:
            return min(f.tell() / self.size, 1.0)
        except (ValueError, OSError):
            return 1.0

    def close(self) -> None:
        self._reader.stop()

    def batches(self, size: int) -> Iterator[pa.Table]:
        first = 0
        times: list[float] = []
        rows: list[tuple] = []
        elapsed = 0.0  # for ASC files with "timestamps relative"
        messages = iter(self._reader)
        while True:
            try:
                msg = next(messages)
            except StopIteration:
                break
            except Exception as exc:
                # A truncated recording is common after a power loss. Keep what was read.
                if not first and not rows:
                    raise
                log.warning("CAN log ended early: %s", exc)
                self.info.warnings.append(
                    f"The file is damaged or cut off after frame {first + len(rows):,}: "
                    f"{exc or type(exc).__name__}. Earlier frames are shown."
                )
                break
            t = msg.timestamp
            if self.fmt == "asc" and self._reader.timestamps_format == "relative":
                elapsed += t
                t = elapsed
            times.append(t)
            channel = msg.channel if isinstance(msg.channel, int) else -1
            rows.append(
                (
                    channel + 1,
                    msg.arbitration_id,
                    msg.is_extended_id,
                    msg.is_fd,
                    msg.bitrate_switch,
                    msg.error_state_indicator,
                    msg.is_remote_frame,
                    msg.is_error_frame,
                    msg.is_rx,
                    msg.dlc,
                    bytes(msg.data),
                )
            )
            if len(rows) >= size:
                yield self._table(first, times, rows)
                first += len(rows)
                times, rows = [], []
        if rows:
            yield self._table(first, times, rows)
        if self.fmt == "asc":
            self._check_asc_header()

    def _table(self, first: int, times: list[float], rows: list[tuple]) -> pa.Table:
        columns = list(zip(*rows, strict=True))
        t_ns = np.rint(np.asarray(times) * 1e9).astype("int64")
        arrays = [
            pa.array(np.arange(first, first + len(rows))),
            pa.array(t_ns),
            *(pa.array(col, FRAME_SCHEMA.field(i + 2).type) for i, col in enumerate(columns)),
        ]
        return pa.Table.from_arrays(arrays, schema=FRAME_SCHEMA)

    def _check_asc_header(self) -> None:
        if self._reader.timestamps_format == "relative":
            self.info.warnings.append(
                "This ASC file stores times relative to the previous event. Times can drift "
                "if it also contains events other than CAN frames."
            )


def _asc_start(path: Path) -> int | None:
    """Start time as written in the file. ASC has no time zone, so it is kept as UTC.

    The trigger block holds the measurement start; the date line can be the time
    the file was saved.
    """
    found = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in itertools.islice(f, 50):
            line = line.strip()
            if match := ASC_TRIGGER_REGEX.match(line):
                found = match.group("datetime_string")
                break
            if match := re.match(r"date\s+\w+\s+(.+)", line, re.IGNORECASE):
                found = match.group(1)
    if not found:
        return None
    try:
        return round(ASCReader._datetime_to_timestamp(found, UTC) * 1000) * 1_000_000
    except (ValueError, TypeError):
        log.info("Unreadable ASC date: %s", found)
        return None
