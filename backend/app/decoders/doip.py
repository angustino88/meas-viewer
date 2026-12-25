"""Diagnostics over IP (DoIP, ISO 13400-2): its messages in the TCP connections of a recording.

A TCP connection is only a stream of bytes. A message can begin anywhere in a frame and go on in the
next ones, and frames can come twice, in another order, or not be in the recording at all.
"""

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

from app.decoders.isotp import INCOMPLETE, KEEP, KEEP_TRANSFER, SEQUENCE, TRANSFER, Message
from app.parsers.bus_frames import TcpSegment

PORT = 13400
PORT_TLS = 3496  # the same, but encrypted

HEADER = struct.Struct(">BBHI")  # version, its complement, type, length of what follows
VERSIONS = (1, 2, 3, 4, 0xFF)
DIAGNOSTIC, POSITIVE, NEGATIVE = 0x8001, 0x8002, 0x8003
_TYPES = {*range(0x0009), *range(0x4001, 0x4005), DIAGNOSTIC, POSITIVE, NEGATIVE}
_MAKER = range(0xF000, 0x10000)  # types of a maker
_LONGEST = 1 << 26  # of a message that is believed

_WAITING = 100  # frames after a gap, until the missing one is given up
_JUMP = 1 << 24  # bytes. More is another connection with the same ports

FIN, SYN, RST = 1, 2, 4

CLOSED = "The connection was closed before this message was complete."

REFUSED = {
    0x02: "Invalid source address",
    0x03: "Unknown target address",
    0x04: "Diagnostic message too large",
    0x05: "Out of memory",
    0x06: "Target unreachable",
    0x07: "Unknown network",
    0x08: "Transport protocol error",
}


@dataclass(slots=True)
class Packet:
    """A DoIP message with two addresses in front of its content."""

    kind: int
    source: int
    target: int
    message: Message  # without the addresses


@dataclass(slots=True)
class _Open:
    kind: int
    start_ns: int
    length: int
    left: int
    end_ns: int
    first_frame: int
    last_frame: int
    data: bytearray = field(default_factory=bytearray)
    lost: bool = False


class _Parser:
    """The messages in a stream of bytes."""

    def __init__(self) -> None:
        self._open: _Open | None = None
        self._head = bytearray()
        self._head_ns = 0
        self._head_frame = 0  # in which it begins
        self._frame = 0

    def feed(self, t_ns: int, data: bytes) -> Iterator[Packet]:
        self._frame += 1
        while data:
            if x := self._open:
                part, data = data[: x.left], data[x.left :]
                x.left -= len(part)
                x.end_ns = max(x.end_ns, t_ns)
                x.last_frame = self._frame
                self._keep(x, part)
                if not x.left:
                    yield from self._close(SEQUENCE if x.lost else None)
                continue
            if not self._head:
                self._head_ns, self._head_frame = t_ns, self._frame
            size = HEADER.size - len(self._head)
            self._head += data[:size]
            data = data[size:]
            if len(self._head) < HEADER.size:
                return
            data = self._begin(t_ns, data)

    def _begin(self, t_ns: int, data: bytes) -> bytes:
        """There are enough bytes for a header. Returns what follows it."""
        if not _is_header(self._head):
            data = bytes(self._head[1:]) + data
            at = next((i for i in range(len(data)) if _is_header(data[i : i + HEADER.size])), None)
            if at is None:  # it can begin in the last bytes
                self._head = bytearray(data[-HEADER.size + 1 :])
            else:
                self._head = bytearray(data[at : at + HEADER.size])
            self._head_ns, self._head_frame = t_ns, self._frame
            if at is None:
                return b""
            data = data[at + HEADER.size :]
        _, _, kind, length = HEADER.unpack(self._head)
        self._head = bytearray()
        if length:
            first, last = self._head_frame, self._frame
            self._open = _Open(kind, self._head_ns, length, length, t_ns, first, last)
        return data

    def gap(self, size: int) -> Iterator[Packet]:
        """So many bytes are missing here."""
        if self._open and size <= self._open.left:
            self._open.lost = True
            self._open.left -= size
            if not self._open.left:
                yield from self._close(SEQUENCE)
            return
        if self._open:
            yield from self._close(SEQUENCE)
        self._head = bytearray()

    def finish(self, problem: str) -> Iterator[Packet]:
        if self._open:
            yield from self._close(SEQUENCE if self._open.lost else problem)
        self._head = bytearray()

    @staticmethod
    def _keep(x: _Open, part: bytes) -> None:
        if x.lost:
            return  # nothing after a gap is at its place
        x.data += part[: max(4 + KEEP - len(x.data), 0)]
        if x.kind == DIAGNOSTIC and len(x.data) > 4 and x.data[4] in TRANSFER:
            del x.data[4 + KEEP_TRANSFER :]

    def _close(self, problem: str | None) -> Iterator[Packet]:
        x, self._open = self._open, None
        assert x
        if x.kind not in (DIAGNOSTIC, POSITIVE, NEGATIVE) or x.length < 5 or len(x.data) < 5:
            return  # without diagnostics, or nobody knows of whom
        source, target = struct.unpack_from(">HH", x.data)
        content, frames = bytes(x.data[4:]), x.last_frame - x.first_frame + 1
        message = Message(x.start_ns, x.end_ns, content, x.length - 4, frames, problem)
        yield Packet(x.kind, source, target, message)


def _is_header(data: bytes | bytearray) -> bool:
    if len(data) < HEADER.size:
        return False
    version, inverse, kind, length = HEADER.unpack(data)
    return (
        version ^ inverse == 0xFF
        and version in VERSIONS
        and (kind in _TYPES or kind in _MAKER)
        and length <= _LONGEST
    )


class Stream:
    """One direction of a TCP connection."""

    def __init__(self) -> None:
        self._parser = _Parser()
        self._next: int | None = None  # number of the next byte
        self._closed = False
        self._held: dict[int, tuple[int, bytes]] = {}  # frames after a gap

    def add(self, t_ns: int, segment: TcpSegment) -> Iterator[Packet]:
        """What is complete with this frame, or was given up because of it."""
        sequence, data = segment.sequence, segment.data
        if segment.flags & SYN:
            if self._next != (sequence + 1) & 0xFFFFFFFF:  # not the same once more
                yield from self.finish(CLOSED)
                self._next = (sequence + 1) & 0xFFFFFFFF
            return
        self._closed |= bool(segment.flags & (FIN | RST))
        if self._next is not None and abs(self._distance(sequence)) > _JUMP:
            yield from self.finish(CLOSED)
        if self._next is None:
            self._next = sequence
        if data and self._distance(sequence) > 0:
            if len(self._held.get(sequence, (0, b""))[1]) < len(data):
                self._held[sequence] = t_ns, data
            if len(self._held) > _WAITING:
                yield from self._jump()
            return
        yield from self._take(t_ns, sequence, data)
        yield from self._go_on()

    def finish(self, problem: str = INCOMPLETE) -> Iterator[Packet]:
        while self._held:
            yield from self._jump()
        yield from self._parser.finish(CLOSED if self._closed else problem)
        self._next, self._closed = None, False

    def _distance(self, sequence: int) -> int:
        """The numbers begin again after 32 bits."""
        assert self._next is not None
        return (sequence - self._next + (1 << 31) & 0xFFFFFFFF) - (1 << 31)

    def _take(self, t_ns: int, sequence: int, data: bytes) -> Iterator[Packet]:
        """What of it was not there before."""
        assert self._next is not None
        if new := data[-self._distance(sequence) :]:
            self._next = (self._next + len(new)) & 0xFFFFFFFF
            yield from self._parser.feed(t_ns, new)

    def _go_on(self) -> Iterator[Packet]:
        while self._held:
            sequence = min(self._held, key=self._distance)
            if self._distance(sequence) > 0:
                return
            t_ns, data = self._held.pop(sequence)
            yield from self._take(t_ns, sequence, data)

    def _jump(self) -> Iterator[Packet]:
        """The frame before those that wait does not come any more."""
        sequence = min(self._held, key=self._distance)
        size = self._distance(sequence)
        if size > 0:
            yield from self._parser.gap(size)
            self._next = sequence
        yield from self._go_on()
