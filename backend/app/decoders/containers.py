"""Container PDUs of AUTOSAR: several small PDUs in one frame.

With a header, each PDU has its ID and its length in front of it, so the next frame can carry others
or the same ones in another order. Without a header, each PDU has its own place, and a bit can say
whether it is there. How a frame is split, and what is ignored, follows the reception of dynamic and
static containers in the AUTOSAR document "Specification of I-PDU Multiplexer".
"""

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from cantools.database.can import Message

SHORT, LONG = 4, 8  # bytes of a header: 24 bits ID and 8 bits length, or 32 bits for each
UNKNOWN = -1  # a PDU with an ID that the container does not have


@dataclass(frozen=True, eq=False)
class Pdu:
    message: Message  # its name is unique on the bus. The same PDU can be in several containers
    header: int | None = None  # its ID
    # Without a header only
    offset: int = 0
    update_bit: int | None = None  # of the container
    any_length: bool = False  # can be shorter than in the file

    @property
    def name(self) -> str:
        return self.message.name


@dataclass(frozen=True, eq=False)
class Container:
    header: int  # SHORT, LONG or 0
    little_endian: bool
    pdus: list[Pdu]
    start: int = 0  # in the frame, which can have other PDUs too
    end: int | None = None


class Parts(NamedTuple):
    """The PDUs in some frames, in the order of the frames, and of the bytes in each of them."""

    row: np.ndarray  # which of the frames
    pdu: np.ndarray  # number in the container, or UNKNOWN
    header: np.ndarray  # ID, 0 without a header
    first: np.ndarray  # byte in the frame
    length: np.ndarray


class Part(NamedTuple):
    pdu: Pdu | None
    header: int
    first: int
    length: int


def of(message: Message) -> list[Container]:
    """The containers in the frame of a message. Only the ARXML loader finds some."""
    return getattr(message, "containers", [])


def pdus_of(message: Message) -> list[Pdu]:
    return [pdu for c in of(message) for pdu in c.pdus]


def _number(content: np.ndarray, at: np.ndarray, size: int, little_endian: bool) -> np.ndarray:
    result = np.zeros(len(at), "int64")
    for i in range(size):
        shift = 8 * (i if little_endian else size - 1 - i)
        result |= content[at + i].astype("int64") << shift
    return result


def split(c: Container, content: np.ndarray, starts: np.ndarray, sizes: np.ndarray) -> Parts:
    """The PDUs in frames whose data is in `content`, see `bulk.binary`."""
    ends = sizes if c.end is None else np.minimum(sizes, c.end)
    if c.header:
        columns = _with_header(c, content, starts, ends)
    else:
        columns = _at_fixed_places(c, content, starts, ends)
    row, pdu, header, first, length = columns
    order = np.lexsort((first, row))
    return Parts(*(x[order] for x in (row, pdu, header, first, length)))


def _joined(found: list[tuple]) -> list[np.ndarray]:
    if not found:
        return [np.zeros(0, "int64")] * 5
    return [np.concatenate(column) for column in zip(*found, strict=True)]


def _with_header(c: Container, content, starts, ends) -> list[np.ndarray]:
    id_size = 3 if c.header == SHORT else 4
    known = {}
    for i, pdu in enumerate(c.pdus):
        known.setdefault(pdu.header, i)
    ids = np.array(sorted(known), "int64")
    numbers = np.array([known[x] for x in ids.tolist()], "int64")

    found = []
    row, at = np.arange(len(starts)), np.full(len(starts), c.start, "int64")
    while True:
        fits = at + c.header <= ends[row]
        row, at = row[fits], at[fits]
        if not len(row):
            return _joined(found)
        place = starts[row] + at
        header = _number(content, place, id_size, c.little_endian)
        length = _number(content, place + id_size, c.header - id_size, c.little_endian)
        first = at + c.header
        # ID 0 is padding. After a length that is not possible, there is no next header either.
        good = (header != 0) & (first + length <= ends[row])
        row, header, first, length = row[good], header[good], first[good], length[good]
        pdu = np.full(len(row), UNKNOWN, "int64")
        if len(ids):
            i = np.minimum(np.searchsorted(ids, header), len(ids) - 1)
            pdu = np.where(ids[i] == header, numbers[i], UNKNOWN)
        found.append((row, pdu, header, first, length))
        at = first + length


def _at_fixed_places(c: Container, content, starts, ends) -> list[np.ndarray]:
    found = []
    for i, pdu in enumerate(c.pdus):
        first = c.start + pdu.offset
        room = ends - first
        there = room >= (1 if pdu.any_length else pdu.message.length)
        if pdu.update_bit is not None:
            byte, bit = divmod(pdu.update_bit, 8)
            there &= c.start + byte < ends
            row = np.flatnonzero(there)
            row = row[content[starts[row] + c.start + byte] >> bit & 1 == 1]
        else:
            row = np.flatnonzero(there)
        n = len(row)
        length = np.minimum(room[row], pdu.message.length)
        found.append((row, np.full(n, i), np.zeros(n, "int64"), np.full(n, first), length))
    return _joined(found)


def parts_of(message: Message, data: bytes) -> list[Part]:
    """The PDUs of one frame."""
    if not of(message):
        return []
    content = np.frombuffer(data, "uint8")
    start, size = np.zeros(1, "int64"), np.array([len(data)])
    result = []
    for c in of(message):
        found = split(c, content, start, size)
        for pdu, header, first, length in zip(*(x.tolist() for x in found[1:]), strict=True):
            result.append(Part(None if pdu == UNKNOWN else c.pdus[pdu], header, first, length))
    return sorted(result, key=lambda p: p.first)
