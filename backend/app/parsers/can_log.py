"""BLF and ASC reading. Yields batches of frames with exact int64 nanosecond times.

`meadas_native` reads the files, see native.py. Where it is not installed, `_BlfReader` and
`_AscReader` give the same rows.
"""

import itertools
import logging
import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path

import numpy as np
import pyarrow as pa
from can import Message
from can.io import blf
from can.io.asc import ASC_TRIGGER_REGEX, ASCReader

from app.domain import can_errors
from app.parsers.bus_frames import (
    BLF_OBJECTS,
    BusEvent,
    BusFrame,
    asc_frames,
    blf_frames,
    blf_objects,
)
from app.parsers.native import meadas_native

log = logging.getLogger(__name__)

FRAME_SCHEMA = pa.schema(
    [
        ("frame", pa.int64()),  # position in the file, the stable order of the trace
        ("t_ns", pa.int64()),  # from measurement start
        ("channel", pa.int16()),  # 1-based, and with the bus in it, see domain/buses.py
        ("can_id", pa.int64()),
        ("extended", pa.bool_()),
        ("fd", pa.bool_()),
        ("brs", pa.bool_()),
        ("esi", pa.bool_()),
        ("remote", pa.bool_()),  # or another frame without data
        ("error", pa.bool_()),
        ("rx", pa.bool_()),
        ("dlc", pa.uint16()),
        ("data", pa.binary()),
        ("error_type", pa.uint8()),  # index in can_errors.TYPES
        ("error_place", pa.uint8()),  # key in can_errors.PLACES
        # What the logger measured. 0: it did not write this.
        ("length_ns", pa.uint32()),  # time on the bus, see bit_timing.PAUSE_BITS
        ("length_bits", pa.uint16()),  # only of frames that have no bit timing
        ("timing", pa.uint32()),  # of the bus, packed as in bit_timing.read
        ("data_timing", pa.uint32()),  # of the fast part of CAN FD
    ]
)

# What the CAN controllers of the logger said about themselves
STATE_SCHEMA = pa.schema(
    [
        ("t_ns", pa.int64()),
        ("channel", pa.uint16()),
        ("state", pa.uint8()),  # index in can_errors.STATES
        ("tx_errors", pa.uint16()),
        ("rx_errors", pa.uint16()),
        # As the driver wrote them into a BLF file. We found no public description of them.
        ("code", pa.uint32()),
        ("chip_state", pa.uint8()),
    ]
)

NOT_RECORDED = (0, 0)
NOT_MEASURED = (0, 0, 0, 0)  # length in ns and in bits, timing, data timing


class _BlfReader(blf.BLFReader):
    """python-can skips the oldest kind of error record, and drops the type of all others."""

    # Of the message that was returned last
    error = NOT_RECORDED
    measured = NOT_MEASURED

    CAN_ERROR = 2
    DRIVER_ERROR, DRIVER_ERROR_EXT = 31, 74
    _DRIVER_ERROR = struct.Struct("<HBBL")  # channel, counters, code
    TEN_MICROSECONDS = 1  # unit of the time, otherwise nanoseconds
    # Object header: signature, header size, version, object size, type
    _ERRORS = re.compile(rb"LOBJ(..)[\x01\x02]\0(....)([\x02\x1f\x49\x4a\x68])\0\0\0", re.DOTALL)

    _OTHERS = re.compile(
        rb"LOBJ..[\x01\x02]\0....[%s]\0\0\0" % re.escape(bytes(BLF_OBJECTS)), re.DOTALL
    )

    def __init__(self, path: Path):
        super().__init__(path)
        self.states: list[tuple] = []  # rows of STATE_SCHEMA

    def _parse_container(self, data: bytes) -> Iterator[Message]:
        data, errors = self._read_errors(self._tail + data)
        self._tail = b""
        for message in super()._parse_container(data):
            if not isinstance(message, BusEvent):
                self.error = errors.pop(0) if message.is_error_frame and errors else NOT_RECORDED
            yield message

    def _parse_data(self, data: bytes) -> Iterator[Message | BusEvent]:
        # Most files have only CAN, and going through all objects a second time takes a while.
        others = blf_objects(data) if self._OTHERS.search(data) else iter(())
        start, event = next(others, (None, None))
        end = None
        try:
            for message in super()._parse_data(data):
                self.measured = NOT_MEASURED
                here = data.index(b"LOBJ", self._pos)
                while event and start < here:
                    yield event
                    start, event = next(others, (None, None))
                if not message.is_error_frame:
                    self._read_measured(data, here)
                yield message
        except (struct.error, blf.BLFParseError) as exc:
            # The first one is usual: the header of the last object goes on in the next
            # container. What is before that place must not be lost.
            end = exc
        while event and start < self._pos:
            yield event
            start, event = next(others, (None, None))
        if end:
            raise end

    # After the header, size and type of the object. Then behind the start of its content:
    # length in ns and bits, or the lengths and the two bit timings.
    _OBJECT = struct.Struct("<4xH2xLL")
    _MESSAGE2 = struct.Struct("<16xLB")
    _FD_MESSAGE = struct.Struct("<8xL")
    _FD_MESSAGE_64 = struct.Struct("<8xL4xLL")

    def _read_measured(self, data: bytes, start: int) -> None:
        header, size, kind = self._OBJECT.unpack_from(data, start)
        at = start + header
        if kind == blf.CAN_FD_MESSAGE_64:
            length, timing, data_timing = self._FD_MESSAGE_64.unpack_from(data, at)
            self.measured = length, 0, timing, data_timing
        elif kind == blf.CAN_FD_MESSAGE:
            self.measured = *self._FD_MESSAGE.unpack_from(data, at), 0, 0, 0
        elif kind == blf.CAN_MESSAGE2 and size >= header + self._MESSAGE2.size:
            self.measured = *self._MESSAGE2.unpack_from(data, at), 0, 0

    def _read_errors(self, data: bytes) -> tuple[bytes, list[tuple[int, int]]]:
        """Error types in the order of the file, and the data with only newer error records."""
        errors, parts, done = [], [], 0
        for found in self._ERRORS.finditer(data):
            start, header = found.start(), int.from_bytes(found[1], "little")
            size, kind = int.from_bytes(found[2], "little"), found[3][0]
            if start < done:
                continue
            if start + size > len(data):  # goes on in the next container
                break
            try:
                if kind in (self.DRIVER_ERROR, self.DRIVER_ERROR_EXT):
                    self._read_state(data, start, header, kind)
                    continue
                if kind == blf.CAN_FD_ERROR_64:
                    fields = blf.CAN_FD_ERROR_64_STRUCT.unpack_from(data, start + header)
                    _, _, _, ecc, flags, extended, *_ = fields
                elif kind == blf.CAN_ERROR_EXT:
                    fields = blf.CAN_ERROR_EXT_STRUCT.unpack_from(data, start + header)
                    _, _, flags, ecc, _, _, _, _, extended, _ = fields
                else:
                    channel = int.from_bytes(data[start + header :][:2], "little")
                    flags = ecc = extended = 0
                    content = blf.CAN_ERROR_EXT_STRUCT.pack(channel, 0, 0, 0, 0, 0, 0, 0, 0, b"")
                    new_size = header + len(content)
                    parts += [
                        data[done : start + 8],
                        new_size.to_bytes(4, "little"),
                        blf.CAN_ERROR_EXT.to_bytes(4, "little"),
                        data[start + 16 : start + header],
                        content,
                    ]
                    done = start + size
            except struct.error:
                break  # a damaged record, which python-can reports
            errors.append(can_errors.from_registers(flags, ecc, extended))
        return b"".join([*parts, data[done:]]) if parts else data, errors

    def _read_state(self, data: bytes, start: int, header: int, kind: int) -> None:
        unit, t = struct.unpack_from("<L4xQ", data, start + 16)
        channel, tx, rx, code = self._DRIVER_ERROR.unpack_from(data, start + header)
        # After the code: flags (4 bytes), state
        chip = data[start + header + 12] if kind == self.DRIVER_ERROR_EXT else None
        t *= 10_000 if unit == self.TEN_MICROSECONDS else 1
        if t < 1 << 63:
            state = can_errors.state_from_counters(tx, rx)
            self.states.append((t, channel, state, tx, rx, code, chip))


class _StatusLines:
    """The lines of an ASC file. Collects the states of the controllers on the way.

    python-can skips the lines of other buses. So it gets an error frame in place of each, and
    `_AscReader` puts the frames of the line there.
    """

    _OTHERS = re.compile(r"\s*(\d+\.\d+)\s+((?:L(?:i|\d+)|Fr|ETH)\s.*)", re.DOTALL)

    _STATUS = re.compile(r"\s*(\d+\.\d+)\s+CAN\w*\s+(\d+)\s+Status:(.*)", re.IGNORECASE)
    _COUNTERS = re.compile(r"TxErr:\s*(\d+)\s+RxErr:\s*(\d+)", re.IGNORECASE)

    def __init__(self, file):
        self._file = file
        self.count = 0  # lines that were read
        self.other: str | None = None  # the last line, if it was of another bus
        self.states: list[tuple] = []  # rows of STATE_SCHEMA

    def __getattr__(self, name: str):
        return getattr(self._file, name)

    def __iter__(self) -> Iterator[str]:
        for line in self._file:
            self.count += 1
            if "Status:" in line and (found := self._STATUS.match(line)):
                state = can_errors.state_from_text(found[3])
                if state is not None:  # and not, for example, the start of the measurement
                    counters = self._COUNTERS.search(found[3])
                    tx, rx = map(int, counters.groups()) if counters else (None, None)
                    t = round(float(found[1]) * 1e9)
                    self.states.append((t, int(found[2]), state, tx, rx, None, None))
            if found := self._OTHERS.match(line):
                self.other = found[2]
                line = f"{found[1]} 1 ErrorFrame"
            yield line


class _AscReader(ASCReader):
    """Keeps the details of error frames and the bit timing, which python-can drops."""

    error = NOT_RECORDED
    measured = NOT_MEASURED

    def __init__(self, path: Path):
        # Comments can have the letters of an old Windows. They must not end the reading.
        file = open(path, encoding="utf-8", errors="replace")  # noqa: SIM115
        super().__init__(file, relative_timestamp=True)
        self.file = _StatusLines(self.file)

    @property
    def states(self) -> list[tuple]:
        return self.file.states

    _FIELD = re.compile(r"(\w+)\s*=\s*(\w+)")
    _ECC = re.compile(r"ECC:\s*([01]{8})\b")
    # Code, extended code, phase, position and identifier
    _FD = re.compile(
        r"\s[0-9a-f]+\s+([0-9a-f]+)\s+(?:arb|dat)\w*\.?\s+\d+\s+([0-9a-f]+x?)\s", re.IGNORECASE
    )

    _LENGTH = re.compile(r"\sLength\s*=\s*(\d+)\s+BitCount\s*=\s*(\d+)", re.IGNORECASE)

    def _process_classic_can_frame(self, line: str, msg_kwargs: dict) -> Message | BusEvent | None:
        if self.file.other:
            fields, self.file.other = self.file.other.split(), None
            try:
                frames = asc_frames(fields, self._converted_base)
            except IndexError as exc:
                raise ValueError("It ends too early") from exc
            return BusEvent(msg_kwargs["timestamp"], frames) if frames else None
        self.error, self.measured = NOT_RECORDED, NOT_MEASURED
        if line.lstrip()[:10].lower() == "errorframe":
            fields = {name.lower(): value for name, value in self._FIELD.findall(line)}
            if ecc := self._ECC.search(line):
                self.error = can_errors.from_registers(can_errors.SJA1000, int(ecc[1], 2), 0)
            elif "flags" in fields:
                registers = (int(fields.get(n, "0"), 16) for n in ("flags", "code", "codeext"))
                self.error = can_errors.from_registers(*registers)
            # Always decimal, unlike the identifiers of other frames.
            identifier = fields.get("id", "0")
            msg_kwargs["is_extended_id"] = identifier.endswith("x")
            msg_kwargs["arbitration_id"] = int(identifier.rstrip("x")) & 0x1FFFFFFF
        elif found := self._LENGTH.search(line):
            self.measured = _stored(int(found[1]), int(found[2]), 0, 0)
        return _possible(super()._process_classic_can_frame(line, msg_kwargs))

    def _process_fd_can_frame(self, line: str, msg_kwargs: dict) -> Message:
        self.error, self.measured = NOT_RECORDED, NOT_MEASURED
        if "errorframe" in line[:40].lower() and (found := self._FD.search(line)):
            self.error = can_errors.from_can_core(int(found[1], 16)), 0
            self._extract_can_id(found[2], msg_kwargs)
        message = _possible(super()._process_fd_can_frame(line, msg_kwargs))
        if not message.is_error_frame:
            self.measured = self._fd_measured(line.split())
        return message

    @staticmethod
    def _fd_measured(fields: list[str]) -> tuple[int, int, int, int]:
        """Channel, direction, identifier, maybe a name, BRS, ESI, DLC, number of bytes, the
        bytes, length in ns, length in bits, flags, CRC, bit timing, data bit timing"""
        try:
            data = 7 if fields[3].isdigit() else 8
            rest = fields[data + int(fields[data - 1]) :]
            return _stored(int(rest[0]), 0, int(rest[4], 16), int(rest[5], 16))
        except IndexError, ValueError:
            return NOT_MEASURED  # an older layout


def _possible(message: Message) -> Message:
    """python-can skips the line after a ValueError. Otherwise, one damaged number would end the
    whole import, because it does not fit into its column."""
    channel, identifier = 1 + (message.channel or 0), message.arbitration_id
    if 0 <= channel < 1 << 15 and 0 <= identifier < 1 << 63 and 0 <= message.dlc < 1 << 16:
        return message
    raise ValueError("a number cannot be right")


class _AscLines(_AscReader):
    """Reads single lines for `meadas_native`, which only knows the usual ones."""

    def __init__(self, path: Path):
        super().__init__(path)
        first = super()._extract_header()
        # The one that ends the header can be a frame already.
        self.header = self.file.count - (first is not None)
        super().stop()
        self.file = _StatusLines([])

    def _extract_header(self) -> None:
        """It was read already."""

    def stop(self) -> None:
        """At the end of each line. The file is closed already."""

    def read(self, line: str) -> Message | BusEvent | None:
        self.file._file = [line]
        return next(iter(self), None)


def _stored(length: int, bits: int, timing: int, data_timing: int) -> tuple[int, int, int, int]:
    """Text can hold any number. Nothing is better than a wrong one or an error."""
    found = length, bits, timing, data_timing
    fits = all(0 <= x < 1 << size for x, size in zip(found, (32, 16, 32, 32), strict=True))
    return found if fits else NOT_MEASURED


@dataclass
class CanLogInfo:
    start_time_ns: int | None = None
    warnings: list[str] = field(default_factory=list)


def _other_row(frame: BusFrame) -> tuple:
    return (
        frame.channel,
        frame.identifier,
        False,
        False,
        False,
        False,
        frame.empty,
        bool(frame.error),
        frame.rx,
        len(frame.data),
        frame.data,
        frame.error,
        0,
        *NOT_MEASURED,
    )


def _rows(msg: Message | BusEvent, reader: _BlfReader | _AscReader) -> list[tuple]:
    """As in FRAME_SCHEMA, from the channel on"""
    if isinstance(msg, BusEvent):
        return [*map(_other_row, msg.frames)]
    channel = msg.channel if isinstance(msg.channel, int) else -1
    return [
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
            *(reader.error if msg.is_error_frame else NOT_RECORDED),
            *reader.measured,
        )
    ]


class CanLogReader:
    """Common reader for BLF and ASC, for the frames of all buses.

    Times are read relative to the measurement start. python-can can also return
    absolute epoch seconds, but a float64 holding today's epoch time only resolves
    about 238 ns, which would destroy the precision of the recording.
    """

    def __init__(self, path: Path, fmt: str):
        self.size = max(path.stat().st_size, 1)
        self.info = CanLogInfo()
        self.fmt = fmt
        self._native = None
        if fmt == "blf":
            self._reader = _BlfReader(path)  # also reads the header of the file
            if meadas_native:
                behind_header = self._reader.file.tell()
                self._native = meadas_native.BlfReader(
                    path, behind_header, list(BLF_OBJECTS), blf_frames
                )
            start = self._reader.start_timestamp or 0.0
            if start > 0:
                # The BLF header stores the start time with millisecond resolution.
                self.info.start_time_ns = round(start * 1000) * 1_000_000
            self._reader.start_timestamp = 0.0
            if self._reader.file_size > self.size:
                # python-can stops silently at the end of the data.
                self.info.warnings.append(
                    "The file is incomplete: it is smaller than specified in its header. "
                    "Frames up to that point are shown."
                )
        elif fmt == "asc":
            self._reader = _AscLines(path) if meadas_native else _AscReader(path)
            self.info.start_time_ns = _asc_start(path)
            if meadas_native:
                decimal, relative = self._reader.base.lower() == "dec", self._is_relative()
                self._native = meadas_native.AscReader(
                    path, self._reader.header, decimal, relative, self._read_line
                )
        else:
            raise ValueError(f"Not a bus log format: {fmt}")

    def progress(self) -> float:
        if self._native:
            return min(self._native.position / self.size, 1.0)
        f = self._reader.file
        f = getattr(f, "buffer", f)  # text files wrap a byte buffer
        try:
            return min(f.tell() / self.size, 1.0)
        except ValueError, OSError:
            return 1.0

    def close(self) -> None:
        self._reader.stop()

    def batches(self, size: int) -> Iterator[pa.Table]:
        if self._native:
            yield from self._native_batches(size)
            return
        first = 0
        times: list[float] = []
        rows: list[tuple] = []
        elapsed = 0.0  # for ASC files with "timestamps relative"
        states = 0  # those whose time is known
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
                self._ended_early(first + len(rows), str(exc) or type(exc).__name__)
                break
            t = msg.timestamp
            if self._is_relative():
                elapsed = self._add_up_states(states, elapsed) + t
                states = len(self._reader.states)
                t = elapsed
            found = _rows(msg, self._reader)
            times += [t] * len(found)
            rows += found
            if len(rows) >= size:
                yield self._table(first, times, rows)
                first += len(rows)
                times, rows = [], []
        if rows:
            yield self._table(first, times, rows)
        if self.fmt == "asc":
            if self._is_relative():
                self._add_up_states(states, elapsed)
            self._check_asc_header()

    def _native_batches(self, size: int) -> Iterator[pa.Table]:
        first = 0
        while found := self._native.read(size):
            count, columns = found
            yield _native_table(first, count, columns)
            first += count
        if why := self._native.failure:
            if not first:
                raise ValueError(why)
            self._ended_early(first, why)
        if self.fmt == "asc":
            self._check_asc_header()

    def _read_line(self, line: str, elapsed: float) -> tuple[float, list[tuple]]:
        """For a line that `meadas_native` does not know: the time after it, and its rows"""
        states = len(self._reader.states)
        msg = self._reader.read(line)
        if self._is_relative():
            elapsed = self._add_up_states(states, elapsed)
        if msg is None:
            return elapsed, []
        t = msg.timestamp
        return elapsed + t if self._is_relative() else t, _rows(msg, self._reader)

    def _is_relative(self) -> bool:
        """The times in the file count from the line before."""
        return self.fmt == "asc" and self._reader.timestamps_format == "relative"

    def _ended_early(self, frames: int, why: str) -> None:
        log.warning("CAN log ended early: %s", why)
        self.info.warnings.append(
            f"The file is damaged or cut off after frame {frames:,}: {why}. "
            "Earlier frames are shown."
        )

    def states(self) -> pa.Table:
        """States of the CAN controllers. Complete after all batches were read."""
        rows = self._reader.states
        if self._native and self.fmt == "blf":
            rows = [
                (t, channel, can_errors.state_from_counters(tx, rx), tx, rx, *codes)
                for t, channel, tx, rx, *codes in self._native.states
            ]
        # A damaged line can have any number.
        rows = [x for x in rows if x[0] < 1 << 63 and max(x[1], x[3] or 0, x[4] or 0) < 1 << 16]
        rows = sorted(rows, key=lambda row: row[0])
        columns = list(zip(*rows, strict=True)) or [[]] * len(STATE_SCHEMA)
        return pa.table(
            [pa.array(c, f.type) for c, f in zip(columns, STATE_SCHEMA, strict=True)], STATE_SCHEMA
        )

    def _add_up_states(self, first: int, elapsed: float) -> float:
        """Their times are relative to the event before, like those of the frames."""
        rows = self._reader.states
        for i in range(first, len(rows)):
            elapsed += rows[i][0] / 1e9
            rows[i] = (round(elapsed * 1e9), *rows[i][1:])
        return elapsed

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
        if self._is_relative():
            self.info.warnings.append(
                "This ASC file stores times relative to the previous event. Times can drift "
                "if it also contains events other than frames."
            )


def _native_table(first: int, count: int, columns: list[bytes]) -> pa.Table:
    """The content of the columns, as `meadas_native` returns it. That of `data` is two parts."""
    buffers = iter(columns)
    arrays = [pa.array(np.arange(first, first + count))]
    for column in FRAME_SCHEMA:
        if column.name == "frame":
            continue
        if pa.types.is_boolean(column.type):  # one bit each in Arrow
            arrays.append(pa.array(np.frombuffer(next(buffers), "?")))
            continue
        parts = 2 if pa.types.is_binary(column.type) else 1
        content = [None, *map(pa.py_buffer, itertools.islice(buffers, parts))]
        arrays.append(pa.Array.from_buffers(column.type, count, content))
    return pa.Table.from_arrays(arrays, schema=FRAME_SCHEMA)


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
    except ValueError, TypeError:
        log.info("Unreadable ASC date: %s", found)
        return None
