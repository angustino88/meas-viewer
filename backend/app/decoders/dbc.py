"""DBC files: loading, and matching their messages to CAN identifiers."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cantools
from cantools.database.can import Database, Message

from app.decoders import j1939


class InvalidDatabase(ValueError):
    pass


def parse_dbc(content: bytes) -> Database:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", "replace")  # what DBC editors usually write
    try:
        # strict=False accepts overlapping signals, which real files do contain.
        db = cantools.database.load_string(text, database_format="dbc", strict=False)
    except Exception as exc:
        raise InvalidDatabase(f"This DBC file could not be read: {exc}") from exc
    if not db.messages:
        raise InvalidDatabase("This DBC file contains no messages.")
    return db


@lru_cache(maxsize=16)
def load_dbc(path: Path) -> Database:
    """Database files are immutable, so the parsed result can be cached."""
    return parse_dbc(path.read_bytes())


def is_j1939(db: Database) -> bool:
    return any(m.protocol == "j1939" for m in db.messages)


@dataclass(frozen=True)
class Match:
    attachment_id: str
    message: Message
    source_address: int | None  # set for J1939 only


class MessageMatcher:
    """Finds the message for a CAN identifier on one channel."""

    def __init__(self, attachment_id: str, db: Database, use_j1939: bool):
        self.attachment_id = attachment_id
        self.messages = db.messages
        self._exact: dict[tuple[int, bool], Message] = {}
        self._pgn: dict[int, Message] = {}
        for message in db.messages:
            as_j1939 = message.protocol == "j1939" or (use_j1939 and message.is_extended_frame)
            if as_j1939:
                self._pgn.setdefault(j1939.pgn(message.frame_id), message)
            else:
                self._exact.setdefault((message.frame_id, message.is_extended_frame), message)

    def find(self, can_id: int, extended: bool) -> Match | None:
        if message := self._exact.get((can_id, extended)):
            return Match(self.attachment_id, message, None)
        if extended and (message := self._pgn.get(j1939.pgn(can_id))):
            return Match(self.attachment_id, message, j1939.source_address(can_id))
        return None
