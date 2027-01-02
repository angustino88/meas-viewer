"""Writes small MDF 4 files block by block, as data loggers do. asammdf can read these forms, but
writes others: data of any length, and records of several groups mixed in one block."""

import struct
from dataclasses import dataclass, field

FIXED, VLSD, MASTER, _, _, MLSD = range(6)
UNSIGNED, _, _, _, REAL, _, _, TEXT = range(8)
BYTES = 10
OF_BUS, PLAIN = 2, 4  # flags of a group
BUS, CAN, LIN = 2, 2, 3  # of a source


@dataclass
class Field:
    """A part of the record. `offset` in bytes, the others in bits"""

    name: str
    offset: int
    bits: int
    bit: int = 0
    kind: int = FIXED
    data_type: int = UNSIGNED


@dataclass
class Group:
    name: str
    size: int  # bytes of a record
    fields: list[Field]
    records: list[bytes]
    parts: list[Field] = field(default_factory=list)  # of the first field, which is a structure
    source: tuple[str, int] | None = ("CAN1", CAN)
    flags: int = OF_BUS | PLAIN
    payloads: list[bytes] | None = None  # of the field with the kind VLSD


class _File:
    def __init__(self) -> None:
        self.data = bytearray(
            b"MDF     4.10    tests   ".ljust(28, b"\0") + struct.pack("<H", 410) + bytes(34)
        )

    def block(self, kind: str, links: list[int], content: bytes) -> int:
        self.data += bytes(-len(self.data) % 8)
        at = len(self.data)
        size = 24 + 8 * len(links) + len(content)
        self.data += struct.pack("<4s4xQQ", f"##{kind}".encode(), size, len(links))
        self.data += struct.pack(f"<{len(links)}Q", *links) + content
        return at

    def link(self, block: int, number: int, to: int) -> None:
        struct.pack_into("<Q", self.data, block + 24 + 8 * number, to)

    def text(self, text: str) -> int:
        raw = text.encode() + b"\0"
        return self.block("TX", [], raw + bytes(-len(raw) % 8))

    def channel(self, x: Field, following: int, inside: int, data: int) -> int:
        links = [following, inside, self.text(x.name), 0, 0, data, 0, 0]
        sync = 1 if x.kind == MASTER else 0
        content = struct.pack(
            "<BBBBIIIIBxH6d", x.kind, sync, x.data_type, x.bit, x.offset, x.bits, 0, 0, 0, 0,
            *[0.0] * 6,
        )  # fmt: skip
        return self.block("CN", links, content)

    def channels(self, fields: list[Field], parts: list[Field], data: int) -> int:
        """The first of a chain. `data`: where the content of the field with any length is"""
        following = 0
        for i, x in reversed(list(enumerate(fields))):
            inside = self.channels(parts, [], data) if parts and i == 1 else 0
            following = self.channel(x, following, inside, data if x.kind == VLSD else 0)
        return following


def write(path, start_ns: int, groups: list[Group], mixed: bool = False) -> None:
    """`mixed`: the records of all groups are in one block, each behind the number of its group,
    and so are the payloads"""
    f = _File()
    head = f.block("HD", [0] * 6, struct.pack("<QhhBBBxdd", start_ns, 0, 0, 0, 0, 0, 0, 0))
    f.link(head, 1, f.block("FH", [0, 0], struct.pack("<QhhB3x", start_ns, 0, 0, 0)))

    def group(g: Group, number: int, following: int, data: int) -> int:
        source = 0
        if g.source:
            name = f.text(g.source[0])
            source = f.block("SI", [name, name, 0], struct.pack("<BBB5x", BUS, g.source[1], 0))
        links = [following, f.channels(g.fields, g.parts, data), f.text(g.name), source, 0, 0]
        content = struct.pack("<QQHH4xII", number, len(g.records), g.flags, 0, g.size, 0)
        return f.block("CG", links, content)

    def payloads(g: Group) -> bytes:
        return b"".join(struct.pack("<I", len(x)) + x for x in g.payloads or ())

    if not mixed:
        following = 0
        for g in reversed(groups):
            data = f.block("SD", [], payloads(g)) if g.payloads is not None else 0
            records = f.block("DT", [], b"".join(g.records))
            following = f.block("DG", [following, group(g, 0, 0, data), records, 0], bytes(8))
        f.link(head, 0, following)
    else:
        following, stream = 0, []
        for number, g in reversed(list(enumerate(groups))):
            data = 0
            if g.payloads is not None:
                content = struct.pack("<QQHH4xII", 100 + number, len(g.payloads), 1, 0, 0, 0)
                size = sum(map(len, g.payloads))  # of all payloads, in the place of the others
                content = content[:-8] + struct.pack("<Q", size)
                data = following = f.block("CG", [following, 0, 0, 0, 0, 0], content)
            following = group(g, number, following, data)
            times = [struct.unpack_from("<d", x)[0] for x in g.records]
            for i, (t, record) in enumerate(zip(times, g.records, strict=True)):
                if g.payloads is not None:
                    x = g.payloads[i]
                    stream.append((t, struct.pack("<BI", 100 + number, len(x)) + x))
                stream.append((t, bytes([number]) + record))
        stream.sort(key=lambda x: x[0])
        records = f.block("DT", [], b"".join(x for _, x in stream))
        f.link(head, 0, f.block("DG", [0, following, records, 0], bytes([1]) + bytes(7)))
    path.write_bytes(f.data)
