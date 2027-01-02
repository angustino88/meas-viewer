"""BLF and ASC writing of CAN frames, for services/changes.py. The other way round of can_log.py.

python-can has writers too, but they take times as float seconds, which rounds the nanoseconds, and
drop what a logger has measured: the length of the frames, the bit timing and the kind of errors.

`meadas_native` writes the frames, see native.py. Where it is not installed, `frame` of both
writers gives the same file. Change both together.
"""

import struct
import zlib
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
from can.io import blf
from can.util import len2dlc

from app.domain import can_errors
from app.parsers.can_log import FRAME_SCHEMA
from app.parsers.native import meadas_native

FORMATS = ("blf", "asc")
MOST_CHANNEL = 255  # one byte in the frames of CAN FD

_EXTENDED = 0x80000000
_DRIVER_ERROR, _DRIVER_ERROR_EXT = 31, 74
_SJA_TYPES = 4  # kinds of errors that the older register can tell


def local_start(start_time_ns: int | None, zone_minutes: int) -> int | None:
    """These files hold local time without a zone. That of an MF4 file is UTC."""
    return None if start_time_ns is None else start_time_ns + zone_minutes * 60_000_000_000


def _registers(kind: int, place: int) -> tuple[int, int, int]:
    """Flags, code and extended code, from which `can_errors.from_registers` reads the same."""
    if not kind:
        return 0, 0, 0
    if kind <= _SJA_TYPES:
        return can_errors.SJA1000, (kind - 1) << 6 | place, 0
    return can_errors.CAN_CORE, 0, (kind - 1) << 6


class _BlfFile(blf.BLFWriter):
    def __init__(self, path: Path, start_time_ns: int | None):
        super().__init__(path, compression_level=zlib.Z_DEFAULT_COMPRESSION)
        # In the header. Without it, there are zeros as in the files of some loggers.
        self.start_timestamp = None if start_time_ns is None else start_time_ns / 1e9
        self.last_ns = 0

    def add(self, kind: int, content: bytes, t_ns: int) -> None:
        header = blf.OBJ_HEADER_BASE_STRUCT.size + blf.OBJ_HEADER_V1_STRUCT.size
        size = header + len(content)
        self._buffer += (
            blf.OBJ_HEADER_BASE_STRUCT.pack(b"LOBJ", header, 1, size, kind),
            blf.OBJ_HEADER_V1_STRUCT.pack(blf.TIME_ONE_NANS, 0, 0, t_ns),
            content,
            bytes(size % 4),
        )
        self._buffer_size += size + size % 4
        self.object_count += 1
        self.last_ns = max(self.last_ns, t_ns)
        while self._buffer_size >= self.max_container_size:
            self._flush()

    def added(self, objects: int, size: int, last_ns: int) -> None:
        """`meadas_native` has written these behind the header."""
        self.file.seek(0, 2)
        self.object_count += objects
        self.uncompressed_size += size
        self.last_ns = max(self.last_ns, last_ns)

    def stop(self) -> None:
        if self.start_timestamp is not None:
            self.stop_timestamp = self.start_timestamp + self.last_ns / 1e9
        super().stop()


class BlfWriter:
    def __init__(self, path: Path, start_time_ns: int | None):
        self._file = _BlfFile(path, start_time_ns)
        self._file.file.flush()
        self.added = self._file.added

    def frame(self, row: dict) -> None:
        data, identifier = row["data"], row["can_id"] | (_EXTENDED if row["extended"] else 0)
        channel, dlc = row["channel"], row["dlc"]
        sent = not row["rx"]
        length, bits = row["length_ns"], row["length_bits"]
        if row["error"]:
            flags, code, extended = _registers(row["error_type"], row["error_place"])
            content = blf.CAN_ERROR_EXT_STRUCT.pack(
                channel, 0, flags, code, 0, min(dlc, 8), 0, identifier, extended, data[:8]
            )
            return self._file.add(blf.CAN_ERROR_EXT, content, row["t_ns"])
        if row["fd"] or row["timing"] or row["data_timing"]:
            flags = (
                0x10 * row["remote"]
                | 0x1000 * row["fd"]
                | 0x2000 * row["brs"]
                | 0x4000 * row["esi"]
            )
            content = blf.CAN_FD_MSG_64_STRUCT.pack(
                channel, len2dlc(dlc), len(data), 0, identifier, length, flags,
                row["timing"], row["data_timing"], 0, 0, bits, sent, 0, 0,
            )  # fmt: skip
            return self._file.add(blf.CAN_FD_MESSAGE_64, content + data, row["t_ns"])
        flags = blf.DIR * sent | blf.REMOTE_FLAG * row["remote"]
        content = blf.CAN_MSG_STRUCT.pack(channel, flags, dlc, identifier, data)
        if not length:
            return self._file.add(blf.CAN_MESSAGE, content, row["t_ns"])
        content += length.to_bytes(4, "little") + bytes([min(bits, 255), 0, 0, 0])
        return self._file.add(blf.CAN_MESSAGE2, content, row["t_ns"])

    def state(self, row: dict) -> tuple[int, int, bytes] | None:
        """Time, type and content of the object"""
        tx, rx = row["tx_errors"] or 0, row["rx_errors"] or 0
        if row["code"] is None and can_errors.state_from_counters(tx, rx) == can_errors.UNKNOWN:
            return None  # from the text of an ASC file. No code is known that says the same
        counters = (min(row[x] or 0, 255) for x in ("tx_errors", "rx_errors"))
        content = struct.pack("<HBBL", row["channel"], *counters, row["code"] or 0)
        if row["chip_state"] is None:
            return row["t_ns"], _DRIVER_ERROR, content
        content += bytes([0, 0, 0, 0, row["chip_state"]]) + bytes(19)
        return row["t_ns"], _DRIVER_ERROR_EXT, content

    def other(self, t_ns: int, kind: int, content: bytes) -> None:
        self._file.add(kind, content, t_ns)

    def close(self) -> None:
        self._file.stop()


class AscWriter:
    """Times have microseconds in this format."""

    _STATES = {
        can_errors.ACTIVE: "error active",
        can_errors.WARNING: "warning",
        can_errors.PASSIVE: "error passive",
        can_errors.BUS_OFF: "busoff",
    }

    def __init__(self, path: Path, start_time_ns: int | None):
        # The format needs a date, and has no time zone. can_log.py takes it as UTC too.
        start = datetime.fromtimestamp((start_time_ns or 0) // 1_000_000 / 1000, UTC)
        # In English on every computer, as strftime is not
        day = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[start.weekday()]
        month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[start.month - 1]
        time = f"{start:%H:%M:%S}.{start.microsecond // 1000:03d}"
        date = f"{day} {month} {start.day:02d} {time} {start.year}"
        self._file = open(path, "w", encoding="ascii", newline="\r\n")  # noqa: SIM115
        self._file.write(f"date {date}\nbase hex  timestamps absolute\ninternal events logged\n")
        self._file.write(f"Begin Triggerblock {date}\n   0.000000 Start of measurement\n")
        self._file.flush()

    def _line(self, t_ns: int, text: str) -> None:
        # Whole numbers, because a float would round the time of a long recording.
        seconds, rest = divmod((t_ns + 500) // 1000, 1_000_000)
        self._file.write(f"{seconds:4d}.{rest:06d} {text}\n")

    def frame(self, row: dict) -> None:
        extended = "x" * row["extended"]
        name, way = f"{row['can_id']:X}{extended}", "Rx" if row["rx"] else "Tx"
        data, length, bits = row["data"], row["length_ns"], row["length_bits"]
        if row["error"]:
            flags, code, more = _registers(row["error_type"], row["error_place"])
            text = f"Flags = {flags:#x} CodeExt = {more:#x} Code = {code:#x} "
            text += f"ID = {row['can_id']}{extended} DLC = 0 Position = 0 Length = 0"
            return self._line(row["t_ns"], f"{row['channel']}  ErrorFrame {text}")
        if row["fd"]:
            brs, esi = int(row["brs"]), int(row["esi"])
            flags = 1 << 12 | brs << 13 | esi << 14
            text = (
                f"CANFD {row['channel']:>3} {way} {name:>8}  {brs} {esi} {len2dlc(row['dlc']):x} "
            )
            text += f"{len(data)} {data.hex(' ').upper()} {length:>8} {bits:>4} {flags:x} 0 "
            text += f"{row['timing']:x} {row['data_timing']:x} 0 0"
            return self._line(row["t_ns"], text)
        kind = "r" if row["remote"] else "d"
        text = f"{row['channel']}  {name:<15} {way}   {kind} {row['dlc']:x}"
        if data and not row["remote"]:
            text += f" {data.hex(' ').upper()}"
        if length:
            text += f"  Length = {length} BitCount = {bits} ID = {row['can_id']}{extended}"
        return self._line(row["t_ns"], text)

    def state(self, row: dict) -> tuple[int, int, bytes] | None:
        """Time, nothing, and the text of the line"""
        if not (text := self._STATES.get(row["state"])):
            return None  # only a number of a driver, which this format does not have
        if row["tx_errors"] is not None:
            text += f" - TxErr: {row['tx_errors']} RxErr: {row['rx_errors']}"
        return row["t_ns"], 0, f"CAN {row['channel']} Status:chip status {text}".encode()

    def other(self, t_ns: int, kind: int, content: bytes) -> None:
        self._line(t_ns, content.decode())

    def added(self, *_) -> None:
        """`meadas_native` has written lines behind the header."""
        self._file.seek(0, 2)

    def close(self) -> None:
        self._file.write("End TriggerBlock\n")
        self._file.close()


class CanWriter:
    """Writes frames as in FRAME_SCHEMA, sorted by time, with the states of the controllers that
    were recorded in between."""

    def __init__(
        self, path: Path, fmt: str, start_time_ns: int | None, states: pa.Table | None = None
    ) -> None:
        self._writer = {"blf": BlfWriter, "asc": AscWriter}[fmt](path, start_time_ns)
        found = map(self._writer.state, states.to_pylist() if states else [])
        others = [x for x in found if x]
        self._native = None
        if meadas_native:
            self._native = meadas_native.Writer(path, fmt == "blf", others)
        else:
            self._others = others[::-1]  # the next one is the last

    def write(self, frames: pa.Table) -> None:
        if self._native:
            return self._native.write(len(frames), _columns(frames))
        names = frames.column_names
        for values in zip(*(c.to_pylist() for c in frames.columns), strict=True):
            row = dict(zip(names, values, strict=True))
            while self._others and self._others[-1][0] <= row["t_ns"]:
                self._writer.other(*self._others.pop())
            self._writer.frame(row)

    def close(self) -> None:
        if self._native:
            self._writer.added(*self._native.finish())
        else:
            while self._others:
                self._writer.other(*self._others.pop())
        self._writer.close()

    def abort(self) -> None:
        """Without the rest, because the file is thrown away."""
        self._native = None
        self._others = []
        self._writer.close()


def _columns(frames: pa.Table) -> list[bytes]:
    """For `meadas_native`, in the same form as from its readers"""
    result = []
    for column in FRAME_SCHEMA:
        if column.name == "frame":
            continue
        binary = pa.types.is_binary(column.type)
        values = frames[column.name].combine_chunks()
        if values.null_count:
            values = values.fill_null(b"" if binary else pa.scalar(0).cast(column.type))
        if not binary:
            result.append(values.to_numpy(zero_copy_only=False).tobytes())
            continue
        _, offsets, content = values.buffers()
        chosen = np.frombuffer(offsets, "int32")[values.offset :][: len(values) + 1]
        result += [chosen.tobytes(), content.to_pybytes() if content else b""]
    return result
