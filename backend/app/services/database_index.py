"""The identifiers that a DBC, ARXML, KCD or SYM file knows, kept beside it.

Reading a large file takes seconds. To see which files of a library fit a recording, only the
identifiers are needed, with the length and cycle time that the file promises.
"""

import json
from dataclasses import astuple, dataclass
from pathlib import Path

from app.decoders.arxml import Cluster
from app.decoders.dbc import Match, load
from app.query import expected
from app.storage.local import LocalStorage

VERSION = 1  # count it up when something else is kept


@dataclass(slots=True)
class Known:
    """As much of a message as a MessageMatcher needs, and what can be compared with frames."""

    frame_id: int
    is_extended_frame: bool
    protocol: str | None
    length: int | None
    cycle_ns: int | None
    fast_ns: int | None


def keep(clusters: list[Cluster], path: Path) -> None:
    content = {
        "version": VERSION,
        "clusters": [
            {
                "name": c.name,
                "bus": c.bus,
                "messages": [astuple(_known(m, c.bus)) for m in c.messages],
                "slots": c.slots,
            }
            for c in clusters
        ],
    }
    # Two requests can write it at the same time, and a third one can read it.
    new = path.with_name(f"{path.name}.{id(content):x}.new")
    new.write_text(json.dumps(content, separators=(",", ":")))
    new.replace(path)


def _known(message, bus: int) -> Known:
    told = expected.of(Match("", message, None), bus) or {}
    return Known(
        message.frame_id,
        bool(message.is_extended_frame),
        message.protocol,
        *(told.get(x) for x in ("length", "cycle_ns", "fast_ns")),
    )


def read(database_id: str, storage: LocalStorage) -> list[Cluster] | None:
    """The buses of a file with `Known` as messages. None: they are not kept yet."""
    try:
        content = json.loads(storage.database_index_path(database_id).read_text())
    except FileNotFoundError, ValueError:
        return None
    if content["version"] != VERSION:
        return None
    return [
        Cluster(c["name"], c["bus"], [Known(*m) for m in c["messages"]], c["slots"])
        for c in content["clusters"]
    ]


def make(database_id: str, storage: LocalStorage) -> None:
    """For a file whose index is missing, or that `VERSION` has made invalid."""
    keep(load(storage.database_path(database_id)), storage.database_index_path(database_id))


def told(match: Match) -> dict[str, int | None]:
    message = match.message
    # J1939 sends longer messages in several frames with other identifiers.
    long = match.source_address is not None and (message.length or 0) > expected.MOST_CLASSIC
    return {
        "length": None if long else message.length,
        "cycle_ns": message.cycle_ns,
        "fast_ns": message.fast_ns,
    }
