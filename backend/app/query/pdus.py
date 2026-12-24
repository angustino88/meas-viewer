"""The PDUs in the containers of a recording, see decoders/containers.py.

Nothing is written for them when a recording is read, because only an ARXML file says which frames
are containers. So they are read from the frames whenever they are needed.
"""

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pyarrow as pa
from cantools.database.can import Message

from app.decoders import containers
from app.decoders.bulk import binary, gather
from app.decoders.containers import UNKNOWN, Container, Parts
from app.domain import buses
from app.query.duck import cursor

BATCH = 100_000  # frames

Messages = dict[int, Message]  # with containers, by identifier, packed as in `buses.KEY`


class _Piece(NamedTuple):
    """The PDUs of one container, in some frames with the same identifier."""

    key: int
    table: pa.RecordBatch
    rows: np.ndarray  # of the table, one for each PDU
    container: Container
    parts: Parts
    content: np.ndarray
    starts: np.ndarray  # of each PDU in the content


def _pieces(path: Path, messages: Messages, columns: str) -> Iterator[_Piece]:
    found = cursor().sql(
        f"SELECT {columns}, {buses.KEY} AS key, data FROM read_parquet($p) "
        f"WHERE NOT error AND NOT remote AND list_contains($keys, {buses.KEY})",
        params={"p": str(path), "keys": list(messages)},
    )
    for table in found.to_arrow_reader(BATCH):
        content, starts, sizes = binary(table["data"])
        keys = table["key"].to_numpy()
        for key in np.unique(keys).tolist():
            rows = np.flatnonzero(keys == key)
            for c in containers.of(messages[key]):
                parts = containers.split(c, content, starts[rows], sizes[rows])
                mine = rows[parts.row]
                yield _Piece(key, table, mine, c, parts, content, starts[mine] + parts.first)


@dataclass
class Contents:
    """What is in the containers of a recording."""

    counts: Counter = field(default_factory=Counter)  # by the name of the PDU
    messages: dict[str, Message] = field(default_factory=dict)
    unknown: Counter = field(default_factory=Counter)  # by ID and name of the frame


def contents(path: Path, messages: Messages) -> Contents:
    result = Contents()
    for x in _pieces(path, messages, "frame"):
        found = x.parts.pdu != UNKNOWN
        for i, n in enumerate(np.bincount(x.parts.pdu[found]).tolist()):
            if n:
                message = x.container.pdus[i].message
                result.counts[message.name] += n
                result.messages[message.name] = message
        for header, n in zip(*np.unique(x.parts.header[~found], return_counts=True), strict=True):
            result.unknown[int(header), messages[x.key].name] += int(n)
    return result


def payloads(
    path: Path, messages: Messages, name: str
) -> tuple[Message, np.ndarray, np.ndarray, np.ndarray]:
    """Of one PDU, from all containers in which it is: time, bytes as a matrix, and sizes."""
    found = [p.message for m in messages.values() for p in containers.pdus_of(m) if p.name == name]
    if not found:
        raise ValueError("This PDU is not in the recording.")
    times, data, sizes = [], [], []
    for x in _pieces(path, messages, "t_ns"):
        numbers = [i for i, p in enumerate(x.container.pdus) if p.name == name]
        chosen = np.isin(x.parts.pdu, numbers)
        length = x.parts.length[chosen]
        times.append(x.table["t_ns"].to_numpy()[x.rows[chosen]])
        data.append(gather(x.content, x.starts[chosen], length, found[0].length))
        sizes.append(length)
    if not times:
        raise ValueError("This PDU is not in the recording.")
    return found[0], np.concatenate(times), np.concatenate(data), np.concatenate(sizes)


# Where every PDU is, for fixed position


class Places(NamedTuple):
    """Of one PDU, in the order of the recording."""

    frames: np.ndarray
    first: np.ndarray  # byte in the frame
    length: np.ndarray


# Channel, identifier without a cycle, extended and rx, as a row in fixed position
Row = tuple[int, int, bool, bool]


class Index:
    def __init__(self, path: Path, messages: Messages):
        found: dict[tuple, list[list[np.ndarray]]] = defaultdict(list)
        for x in _pieces(path, messages, "frame, rx"):
            channel, identifier, extended = buses.unpack(x.key)
            identifier = buses.without_cycle(channel, identifier)
            frames = x.table["frame"].to_numpy()[x.rows]
            rx = x.table["rx"].to_numpy(zero_copy_only=False)[x.rows]
            for i in np.unique(x.parts.pdu).tolist():
                if i == UNKNOWN:
                    continue
                for way in (True, False):
                    chosen = (x.parts.pdu == i) & (rx == way)
                    if chosen.any():
                        columns = (frames, x.parts.first, x.parts.length)
                        row = channel, identifier, extended, way
                        key = row, messages[x.key], x.container.pdus[i].message
                        found[key].append([c[chosen].astype("int32") for c in columns])
        self._found: dict[tuple[Row, Message], dict[Message, Places]] = defaultdict(dict)
        self.nbytes = 0
        for (row, frame, pdu), pieces in found.items():
            columns = [np.concatenate(c) for c in zip(*pieces, strict=True)]
            order = np.argsort(columns[0], kind="stable")
            places = Places(*(c[order] for c in columns))
            self._found[row, frame][pdu] = places
            self.nbytes += sum(c.nbytes for c in places)

    def of(self, row: Row, message: Message) -> dict[Message, Places]:
        """By PDU, in the order of the ARXML file."""
        found = self._found.get((row, message), {})
        return {
            p.message: found[p.message] for p in containers.pdus_of(message) if p.message in found
        }

    def frames_with(self, channel: int, identifier: int, extended: bool, name: str) -> np.ndarray:
        """The numbers of all frames that have this PDU."""
        found = [
            places.frames
            for (row, _), pdus in self._found.items()
            if row[:3] == (channel, identifier, extended)
            for pdu, places in pdus.items()
            if pdu.name == name
        ]
        return np.unique(np.concatenate(found)) if found else np.zeros(0, "int32")
