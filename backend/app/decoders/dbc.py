"""DBC, ARXML, KCD and SYM files: loading, and matching their messages to recorded identifiers."""

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cantools
from cantools.database.can import Database, Message

from app.decoders import arxml, j1939
from app.decoders.arxml import Cluster
from app.domain import buses


class InvalidDatabase(ValueError):
    pass


def _with_cantools(content: bytes, kind: str) -> Database:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", "replace")  # what the editors of these files usually write
    try:
        # strict=False accepts overlapping signals, which real files do contain.
        db = cantools.database.load_string(text, database_format=kind, strict=False)
    except Exception as exc:
        raise InvalidDatabase(f"This {kind.upper()} file could not be read: {exc}") from exc
    if not db.messages:
        raise InvalidDatabase(f"This {kind.upper()} file contains no messages.")
    return db


def parse_dbc(content: bytes) -> Database:
    return _with_cantools(content, "dbc")


def parse_kcd(content: bytes) -> list[Cluster]:
    found: dict[str, list[Message]] = defaultdict(list)
    for message in _with_cantools(content, "kcd").messages:
        found[message.bus_name or ""].append(message)
    return [Cluster(name, buses.CAN, messages) for name, messages in found.items()]


def parse_arxml(content: bytes) -> list[Cluster]:
    try:
        clusters = arxml.load(content.decode("utf-8-sig", "replace"))
    except Exception as exc:
        raise InvalidDatabase(f"This ARXML file could not be read: {exc}") from exc
    if not clusters:
        raise InvalidDatabase("This ARXML file contains no messages of a bus.")
    return clusters


def parse(content: bytes) -> list[Cluster]:
    """A DBC or SYM file describes one bus. An ARXML file can describe all buses of a car, and a KCD
    file several of CAN. The content says what a file is, whatever its name."""
    start = content[:10_000].removeprefix(b"\xef\xbb\xbf").lstrip()
    if start.startswith(b"<"):
        kcd = re.search(rb"<(\w+:)?NetworkDefinition[\s/>]", start)
        return parse_kcd(content) if kcd else parse_arxml(content)
    if re.search(rb"^FormatVersion=", start, re.M):
        return [Cluster("", buses.CAN, _with_cantools(content, "sym").messages)]
    return [Cluster("", buses.CAN, parse_dbc(content).messages)]


@lru_cache(maxsize=16)
def load(path: Path) -> list[Cluster]:
    """Database files are immutable, so the parsed result can be cached."""
    return parse(path.read_bytes())


def is_j1939(db: Database | Cluster) -> bool:
    return any(m.protocol == "j1939" for m in db.messages)


@dataclass(frozen=True)
class Match:
    attachment_id: str
    message: Message
    source_address: int | None  # set for J1939 only


class MessageMatcher:
    """Finds the message for an identifier on one channel."""

    def __init__(self, attachment_id: str, db: Database | Cluster, use_j1939: bool):
        self.attachment_id = attachment_id
        self.messages = db.messages
        self.unread = db.unread if isinstance(db, Cluster) else 0
        # FlexRay: A or B, first cycle, repetition and message by slot
        self._slots: dict[int, list[tuple[int, int, int, Message]]] | None = None
        if isinstance(db, Cluster) and db.bus == buses.FLEXRAY:
            self._slots = defaultdict(list)
            for (slot, *when), message in zip(db.slots, db.messages, strict=True):
                self._slots[slot].append((*when, message))
            return
        self._exact: dict[tuple[int, bool], Message] = {}
        self._pgn: dict[int, Message] = {}
        for message in db.messages:
            as_j1939 = message.protocol == "j1939" or (use_j1939 and message.is_extended_frame)
            if as_j1939:
                self._pgn.setdefault(j1939.pgn(message.frame_id), message)
            else:
                self._exact.setdefault((message.frame_id, message.is_extended_frame), message)

    def find(self, can_id: int, extended: bool) -> Match | None:
        if self._slots is not None:
            found = self.find_all(can_id, extended)
            return found[0] if len(found) == 1 else None
        if message := self._exact.get((can_id, extended)):
            return Match(self.attachment_id, message, None)
        if extended and (message := self._pgn.get(j1939.pgn(can_id))):
            return Match(self.attachment_id, message, j1939.source_address(can_id))
        return None

    def find_all(self, can_id: int, extended: bool) -> list[Match]:
        """More than one only for a FlexRay slot without its cycle, see `buses.without_cycle`."""
        if self._slots is None:
            return [found] if (found := self.find(can_id, extended)) else []
        slot, sides, cycle = buses.flexray_parts(can_id)
        found = [
            message
            for on, first, repetition, message in self._slots.get(slot, ())
            if (not sides or on & sides) and (cycle is None or cycle % repetition == first)
        ]
        # A frame on both channels has only one content, also if the file has two.
        return [Match(self.attachment_id, m, None) for m in (found if cycle is None else found[:1])]
