"""Puts the messages of a transport protocol together from CAN frames: ISO 15765-2, "ISO-TP".

Only normal addressing, where the first byte of a frame is already the type of the frame (N_PCI).
With extended or mixed addressing an address comes first.
"""

from dataclasses import dataclass

SINGLE, FIRST, CONSECUTIVE = range(3)  # upper half of the first byte

KEEP = 65_536  # bytes of a message that are kept
KEEP_TRANSFER = 64  # of TransferData: the content of a flash file, which nobody reads here
TRANSFER = (0x36, 0x76)
# Between two frames of a message. The standard gives up after 1 s (N_Cr), but the other side may
# ask for more time. What comes later belongs to another message, whose beginning is missing.
LONGEST_GAP = 5_000_000_000

INTERRUPTED = "Another message has started before this one was complete."
SEQUENCE = "A frame of this message is missing."
INCOMPLETE = "The recording ends before this message is complete."


@dataclass(slots=True)
class Message:
    start_ns: int  # first frame
    end_ns: int  # last frame
    data: bytes  # without what was not received or not kept
    length: int  # that the message has, or should have
    frames: int
    problem: str | None = None
    refused: str | None = None  # of a request over IP: why no ECU has got it
    tester: int | None = None  # of a response over IP: for whom it is


class Assembler:
    """The frames of one identifier, in the order of time."""

    def __init__(self) -> None:
        self._open: Message | None = None
        self._data = bytearray()
        self._received = 0
        self._next = 0  # sequence number of the next frame

    def add(self, t_ns: int, data: bytes) -> list[Message]:
        """What is complete with this frame, or was given up because of it."""
        kind, low = (data[0] >> 4, data[0] & 0xF) if data else (None, 0)
        if kind == SINGLE:
            # More than 8 bytes, which only CAN FD has: the length is in the second byte.
            length, at = (data[1], 2) if len(data) > 8 and not low else (low, 1)
            if not length or at + length > len(data) or (len(data) > 8 and low):
                return []  # not of this protocol
            done = self._give_up(INTERRUPTED)
            return [*done, Message(t_ns, t_ns, bytes(data[at : at + length]), length, 1)]
        if kind == FIRST:
            if len(data) < 8:
                return []  # not of this protocol
            length, at = low << 8 | data[1], 2
            if not length:  # longer than 4095 bytes
                length, at = int.from_bytes(data[2:6]), 6
            if length < 8 or at + length <= len(data):
                return []  # it would have been a single frame
            done = self._give_up(INTERRUPTED)
            self._open = Message(t_ns, t_ns, b"", length, 0)
            self._data, self._received, self._next = bytearray(), 0, 1
            self._take(t_ns, data[at:])
            return done
        if kind == CONSECUTIVE:
            if self._open is None:
                return []  # its beginning is missing
            if low != self._next or self._is_over(t_ns):
                return self._give_up(SEQUENCE)
            self._next = low + 1 & 0xF
            self._take(t_ns, data[1:])
            if self._received < self._open.length:
                return []
            return self._give_up(None)
        return []  # flow control of the other side, or not of this protocol

    def finish(self, t_ns: int = 0) -> list[Message]:
        """What the end of the recording, at `t_ns`, has cut off."""
        return self._give_up(SEQUENCE if self._is_over(t_ns) else INCOMPLETE)

    def _is_over(self, t_ns: int) -> bool:
        return self._open is not None and t_ns - self._open.end_ns > LONGEST_GAP

    def _take(self, t_ns: int, data: bytes) -> None:
        assert self._open
        self._open.end_ns = t_ns
        self._open.frames += 1
        self._received += len(data)
        first = self._data[0] if self._data else data[0]
        keep = KEEP_TRANSFER if first in TRANSFER else KEEP
        if len(self._data) < keep:
            self._data += data[: keep - len(self._data)]

    def _give_up(self, problem: str | None) -> list[Message]:
        message, self._open = self._open, None
        if message is None:
            return []
        message.data = bytes(self._data[: message.length])
        message.problem = problem
        return [message]
