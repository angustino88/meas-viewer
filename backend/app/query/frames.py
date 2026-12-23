"""CAN trace queries."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders import j1939
from app.decoders.dbc import Match, MessageMatcher, load_dbc
from app.domain import can_errors
from app.domain.models import DatabaseAttachment, FrameIdSummary
from app.query.duck import cursor
from app.storage.local import LocalStorage


def matcher_for(
    s: Session, attachment_id: str, storage: LocalStorage
) -> tuple[MessageMatcher, int]:
    a = s.get_one(DatabaseAttachment, attachment_id)
    db = load_dbc(storage.database_path(a.database_id))
    return MessageMatcher(a.id, db, a.j1939), a.can_channel


class TraceDecoder:
    """Resolves identifiers against every DBC attached to a measurement."""

    def __init__(self, s: Session, measurement_id: str, storage: LocalStorage):
        attachments = s.scalars(
            select(DatabaseAttachment)
            .where(DatabaseAttachment.measurement_id == measurement_id)
            .order_by(DatabaseAttachment.created_at, DatabaseAttachment.id)
        ).all()
        self._matchers: dict[int, list[MessageMatcher]] = {}
        for a in attachments:
            matcher, channel = matcher_for(s, a.id, storage)
            self._matchers.setdefault(channel, []).append(matcher)
        self._cache: dict[tuple, Match | None] = {}

    def find(self, channel: int, can_id: int, extended: bool) -> Match | None:
        """The DBC that was attached first wins."""
        key = (channel, can_id, extended)
        if key not in self._cache:
            found = (m.find(can_id, extended) for m in self._matchers.get(channel, []))
            self._cache[key] = next((m for m in found if m), None)
        return self._cache[key]


def identifiers_for(
    s: Session,
    measurement_id: str,
    channel: int,
    matcher: MessageMatcher,
    message_id: int,
    source_address: int | None,
) -> list[tuple[int, bool]]:
    """Recorded identifiers that belong to one DBC message (several for J1939)."""
    rows = s.execute(
        select(FrameIdSummary.can_id, FrameIdSummary.extended).where(
            FrameIdSummary.measurement_id == measurement_id,
            FrameIdSummary.can_channel == channel,
        )
    )
    result = []
    for can_id, extended in rows:
        match = matcher.find(can_id, extended)
        if (
            match
            and match.message.frame_id == message_id
            and match.source_address == source_address
        ):
            result.append((can_id, extended))
    return result


def payloads(
    path: Path, channel: int, can_ids: list[int], extended: bool
) -> tuple[np.ndarray, list[bytes]]:
    table = (
        cursor()
        .sql(
            "SELECT t_ns, data FROM read_parquet($p) WHERE channel = $c "
            "AND list_contains($ids, can_id) AND extended = $x AND NOT error AND NOT remote",
            params={"p": str(path), "c": channel, "ids": can_ids, "x": extended},
        )
        .to_arrow_table()
    )
    return table["t_ns"].to_numpy(), table["data"].to_pylist()


@dataclass
class TraceFilter:
    channel: int | None = None
    rx: bool | None = None
    errors_only: bool = False
    # Identifiers as (channel, can_id, extended). None means no identifier filter.
    identifiers: list[tuple[int, int, bool]] | None = None

    def where(self) -> tuple[str, dict]:
        parts, params = [], {}
        if self.channel is not None:
            parts.append("channel = $channel")
            params["channel"] = self.channel
        if self.rx is not None:
            parts.append("rx = $rx")
            params["rx"] = self.rx
        if self.errors_only:
            parts.append("error")
        if self.identifiers is not None:
            if not self.identifiers:
                return "false", {}
            # Same packing as the frame index: one integer list is much faster than ORs.
            params["ids"] = [(c << 32) | (int(x) << 30) | i for c, i, x in self.identifiers]
            parts.append(
                # An error frame without an identifier is stored with 0.
                "(NOT error OR can_id > 0) AND list_contains($ids, (channel::BIGINT << 32) "
                "| (extended::BIGINT << 30) | can_id)"
            )
        return " AND ".join(parts) or "true", params


def search_identifiers(
    s: Session, measurement_id: str, text: str, decoder: TraceDecoder
) -> list[tuple[int, int, bool]]:
    """Identifiers whose hex ID or DBC message name matches the search text."""
    text = text.strip().lower()
    hex_text = text.removeprefix("0x").removesuffix("x").lstrip("0") or "0"
    try:
        wanted_id = int(hex_text, 16)
    except ValueError:
        wanted_id = None
    only_id = text.startswith("0x")
    rows = s.execute(
        select(FrameIdSummary.can_channel, FrameIdSummary.can_id, FrameIdSummary.extended).where(
            FrameIdSummary.measurement_id == measurement_id
        )
    )
    result = []
    for channel, can_id, extended in rows:
        match = decoder.find(channel, can_id, extended)
        by_name = not only_id and match and text in match.message.name.lower()
        if by_name or can_id == wanted_id:
            result.append((channel, can_id, extended))
    return result


def page(path: Path, f: TraceFilter, offset: int, limit: int) -> list[dict]:
    where, params = f.where()
    if where == "true":
        # Without a filter the row number is the frame number: no scan needed.
        sql = "frame BETWEEN $offset AND $offset + $limit - 1 ORDER BY frame"
    else:
        # DuckDB keeps the file order, so this needs no sort.
        sql = f"{where} LIMIT $limit OFFSET $offset"
    rel = cursor().execute(
        f"SELECT * FROM read_parquet($p) WHERE {sql}",
        {"p": str(path), "offset": offset, "limit": limit, **params},
    )
    names = [d[0] for d in rel.description]
    return [dict(zip(names, row, strict=True)) for row in rel.fetchall()]


# Fixed position has one row for each of these. A filter takes or leaves all frames of such a group.
SAME = "channel, can_id, extended, rx, error"
NEAR = 200_000  # frames: nearly every identifier was sent again within that


def page_with_gaps(path: Path, f: TraceFilter, offset: int, limit: int) -> list[dict]:
    """A page in the order of the recording, with two times for every row: `gap_ns` since the row
    above, and `cycle_ns` since the frame before with the same identifier."""
    before = min(offset, 1)
    rows = page(path, f, offset - before, limit + before)
    if len(rows) <= before:
        return []
    last: dict[tuple, int] = {}
    first = {}  # row of every identifier for which the frame before is not on this page
    for i, row in enumerate(rows):
        key = _same(row)
        row["gap_ns"] = row["t_ns"] - rows[i - 1]["t_ns"] if i else None
        row["cycle_ns"] = row["t_ns"] - last[key] if key in last else None
        if key not in last:
            first[key] = row
        last[key] = row["t_ns"]
    end = rows[0]["frame"]
    for low, high in ((max(end - NEAR, 0), end), (0, max(end - NEAR, 0))):
        if not first or low >= high:
            break
        found = cursor().execute(
            f"SELECT {SAME}, arg_max(t_ns, frame) FROM read_parquet($p) "
            "WHERE frame >= $low AND frame < $high AND list_contains($ids, can_id) "
            f"GROUP BY {SAME}",
            {"p": str(path), "low": low, "high": high, "ids": list({k[1] for k in first})},
        )
        for *key, t in found.fetchall():
            if row := first.pop(tuple(key), None):
                row["cycle_ns"] = row["t_ns"] - t
    return rows[before:]


def _same(row: dict) -> tuple:
    return tuple(row[name] for name in SAME.split(", "))


def message_names(
    s: Session, measurement_id: str, decoder: TraceDecoder
) -> list[tuple[int, int, bool, str]]:
    """The names that the trace shows, as (channel, can_id, extended, name)."""
    rows = s.execute(
        select(FrameIdSummary.can_channel, FrameIdSummary.can_id, FrameIdSummary.extended).where(
            FrameIdSummary.measurement_id == measurement_id
        )
    )
    return [(*key, m.message.name) for key in map(tuple, rows) if (m := decoder.find(*key))]


def count(path: Path, f: TraceFilter) -> int:
    where, params = f.where()
    return (
        cursor()
        .execute(f"SELECT count(*) FROM read_parquet($p) WHERE {where}", {"p": str(path), **params})
        .fetchone()[0]
    )


def seek(path: Path, f: TraceFilter, t_ns: int) -> int:
    """Row number, inside the filtered trace, of the first frame at or after t_ns."""
    where, params = f.where()
    con = cursor()
    frame = con.execute(
        "SELECT min(frame) FROM read_parquet($p) WHERE t_ns >= $t", {"p": str(path), "t": t_ns}
    ).fetchone()[0]
    if frame is None:
        return max(count(path, f) - 1, 0)
    if where == "true":
        return frame
    return con.execute(
        f"SELECT count(*) FROM read_parquet($p) WHERE frame < $f AND {where}",
        {"p": str(path), "f": frame, **params},
    ).fetchone()[0]


def latest(path: Path, f: TraceFilter, t_ns: int | None) -> list[tuple[dict, dict | None]]:
    """The last frame of every identifier up to t_ns, and the one before it, by channel and ID."""
    where, params = f.where()
    if t_ns is not None:
        where += " AND t_ns <= $t"
        params["t"] = t_ns
    # First only the numbers of the frames, so that the data of all others is never read.
    pairs = [
        numbers
        for (numbers,) in cursor()
        .execute(
            f"SELECT max(frame, 2) FROM read_parquet($p) WHERE {where} "
            "GROUP BY channel, can_id, extended, rx, error "
            "ORDER BY channel, error, extended, can_id, rx",
            {"p": str(path), **params},
        )
        .fetchall()
    ]
    if not pairs:
        return []
    # Written into the query, because DuckDB skips parts of the file only for constants.
    wanted = ", ".join(str(int(n)) for numbers in pairs for n in numbers)
    rel = cursor().execute(
        f"SELECT * FROM read_parquet($p) WHERE frame IN ({wanted})", {"p": str(path)}
    )
    names = [d[0] for d in rel.description]
    rows = {r["frame"]: r for r in (dict(zip(names, x, strict=True)) for x in rel.fetchall())}
    return [(rows[n[0]], rows[n[1]] if len(n) > 1 else None) for n in pairs]


def one(path: Path, frame: int) -> dict | None:
    rows = page(path, TraceFilter(), frame, 1)
    return rows[0] if rows else None


def describe(row: dict, decoder: TraceDecoder) -> dict:
    """Trace row for the API: raw frame plus message name and J1939 addresses."""
    match = None
    if not row["error"] or row["can_id"]:
        match = decoder.find(row["channel"], row["can_id"], row["extended"])
    result = {
        **row,
        "data": row["data"].hex(" ").upper(),
        "name": None,
        "j1939": None,
        "error_type": can_errors.TYPES[row.get("error_type") or 0],
        "error_place": can_errors.PLACES.get(row.get("error_place")),
    }
    if match:
        result["name"] = match.message.name
        if match.source_address is not None:
            result["j1939"] = {
                "pgn": j1939.pgn(row["can_id"]),
                "source": match.source_address,
                "destination": j1939.destination_address(row["can_id"]),
            }
    return result


def decode_row(row: dict, decoder: TraceDecoder) -> list[dict]:
    """Every signal of one frame, decoded by cantools."""
    if row["error"] or row["remote"]:
        return []
    match = decoder.find(row["channel"], row["can_id"], row["extended"])
    if not match:
        return []
    message, data = match.message, bytes(row["data"])
    # Recorded data can be short or carry a multiplexer value the DBC does not know.
    options = {"decode_choices": False, "allow_truncated": True, "allow_unknown_mux": True}
    physical = message.decode(data, **options)
    raw = message.decode(data, scaling=False, **options)
    result = []
    for signal in message.signals:
        if signal.name not in physical:  # other multiplexer value, or frame too short
            continue
        value = physical[signal.name]
        text = (signal.choices or {}).get(raw[signal.name])
        result.append(
            {
                "name": signal.name,
                "value": value,
                "raw": str(raw[signal.name]),
                "unit": signal.unit or "",
                "text": str(text) if text is not None else None,
            }
        )
    return result
