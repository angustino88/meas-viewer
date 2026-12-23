"""CAN trace queries."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np
from cantools.database.can import Message
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders import j1939
from app.decoders.bulk import segments
from app.decoders.dbc import Match, MessageMatcher, load_dbc
from app.domain import can_errors
from app.domain.models import DatabaseAttachment, FrameIdSummary
from app.processing.checks import name_pattern
from app.query import data_pattern, layout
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

    def matchers(self, channel: int) -> list[MessageMatcher]:
        """One for each DBC on this channel, in the order in which they were attached."""
        return self._matchers.get(channel, [])

    def find(self, channel: int, can_id: int, extended: bool) -> Match | None:
        """The DBC that was attached first wins."""
        key = (channel, can_id, extended)
        if key not in self._cache:
            found = (m.find(can_id, extended) for m in self.matchers(channel))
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
    hidden: list[tuple[int, int, bool]] | None = None
    data: str = ""  # only frames with these bytes, see data_pattern.py
    # The value of the multiplexer, see layout.py. Frames with another one have other signals, so
    # data is only compared between frames with the same.
    pages: str = layout.NO_PAGE
    page: str | None = None  # only frames with this value
    changed: str | None = None  # only frames for which this is not the same as in the one before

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
            params["ids"] = _packed(self.identifiers)
            parts.append(_ONE_OF.format("$ids"))
        if self.hidden:
            params["hidden"] = _packed(self.hidden)
            parts.append(f"NOT ({_ONE_OF.format('$hidden')})")
        if self.data:
            parts.append("regexp_matches(hex(data), $data)")
            params["data"] = data_pattern.regex(self.data)
        if self.page is not None:
            parts.append(f"({self.pages}) = $page")
            params["page"] = self.page
        if self.changed:
            # Errors and remote frames have no data to compare, so all of them stay.
            parts.append(
                "(error OR remote OR frame IN (SELECT frame FROM (SELECT frame, "
                f"hash({self.changed}) IS DISTINCT FROM lag(hash({self.changed})) OVER "
                f"(PARTITION BY {SAME}, {self.pages} ORDER BY frame) AS differs "
                "FROM read_parquet($p) WHERE NOT error AND NOT remote) WHERE differs))"
            )
        return " AND ".join(parts) or "true", params


# Fixed position has one row for each of these, and for each value of the multiplexer. Every filter
# takes or leaves all frames of such a group, apart from those that look at the data.
SAME = "channel, can_id, extended, rx, error"

# Same packing as the frame index: one integer list is much faster than ORs.
# An error frame without an identifier is stored with 0.
_ONE_OF = (
    "(NOT error OR can_id > 0) AND list_contains({}, (channel::BIGINT << 32) "
    "| (extended::BIGINT << 30) | can_id)"
)


def _packed(identifiers: list[tuple[int, int, bool]]) -> list[int]:
    return [(c << 32) | (int(x) << 30) | i for c, i, x in identifiers]


def search_identifiers(
    s: Session, measurement_id: str, text: str, decoder: TraceDecoder
) -> list[tuple[int, int, bool]]:
    """Identifiers whose hex ID or DBC message name matches one of the words, which can have * and ?
    in them."""
    tests = [_identifier_test(word) for word in re.split(r"[\s,;]+", text) if word]
    result = []
    for key in recorded_identifiers(s, measurement_id):
        match = decoder.find(*key)
        name = match.message.name if match else ""
        if any(test(key[1], name) for test in tests):
            result.append(key)
    return result


def _identifier_test(word: str):
    word = word.lower()
    only_id = word.startswith("0x")
    digits = word.removeprefix("0x").removesuffix("x").lstrip("0") or "0"
    if "*" in word or "?" in word:
        name = re.compile(name_pattern(word), re.IGNORECASE)
        # An ID has a clear start and end. Anything else than hex digits fits no ID.
        number = re.compile(
            "".join({"*": ".*", "?": "."}.get(c, re.escape(c)) for c in digits), re.IGNORECASE
        )
        return lambda can_id, text: (
            bool(number.fullmatch(f"{can_id:x}")) or (not only_id and bool(name.search(text)))
        )
    try:
        wanted = int(digits, 16)
    except ValueError:
        wanted = None
    return lambda can_id, text: can_id == wanted or (not only_id and word in text.lower())


def recorded_identifiers(s: Session, measurement_id: str) -> list[tuple[int, int, bool]]:
    rows = s.execute(
        select(FrameIdSummary.can_channel, FrameIdSummary.can_id, FrameIdSummary.extended).where(
            FrameIdSummary.measurement_id == measurement_id
        )
    )
    return [tuple(row) for row in rows]


def identifier_key(channel: int, can_id: int, extended: bool) -> str:
    """As in the filter of the trace: "1-100", or "2-CF00400x" for an extended identifier."""
    return f"{channel}-{can_id:X}{'x' if extended else ''}"


def read_identifiers(keys: str) -> list[tuple[int, int, bool]]:
    """Separated by dots, which stay one character in an address."""
    result = []
    for key in keys.split("."):
        found = re.fullmatch(r"(\d{1,3})-([0-9A-F]{1,8})(x?)", key)
        if not found:
            raise ValueError(f"{key[:20]!r} is not an identifier.")
        result.append((int(found[1]), int(found[2], 16), bool(found[3])))
    return result


def list_identifiers(s: Session, measurement_id: str, decoder: TraceDecoder) -> list[dict]:
    """Every identifier of the recording, to choose from."""
    rows = s.scalars(
        select(FrameIdSummary)
        .where(FrameIdSummary.measurement_id == measurement_id)
        .order_by(FrameIdSummary.can_channel, FrameIdSummary.extended, FrameIdSummary.can_id)
    )
    result = []
    for row in rows:
        key = (row.can_channel, row.can_id, row.extended)
        match = decoder.find(*key)
        result.append(
            {
                "key": identifier_key(*key),
                "channel": row.can_channel,
                "can_id": row.can_id,
                "extended": row.extended,
                "name": match.message.name if match else None,
                "source_address": match.source_address if match else None,
                "frame_count": row.frame_count,
            }
        )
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
        f"SELECT *, {f.pages} AS page FROM read_parquet($p) WHERE {sql}",
        {"p": str(path), "offset": offset, "limit": limit, **params},
    )
    names = [d[0] for d in rel.description]
    return [dict(zip(names, row, strict=True)) for row in rel.fetchall()]


NEAR = 200_000  # frames: nearly every identifier was sent again within that


def page_with_gaps(path: Path, f: TraceFilter, offset: int, limit: int) -> list[dict]:
    """A page in the order of the recording, with two times for every row: `gap_ns` since the row
    above, and `cycle_ns` since the frame before with the same identifier. `previous` is the data of
    that one, or of the one before with the same multiplexer value."""
    before = min(offset, 1)
    rows = page(path, f, offset - before, limit + before)
    if len(rows) <= before:
        return []
    if f.data:
        for row, above in zip(rows[1:], rows, strict=False):
            row["gap_ns"] = row["t_ns"] - above["t_ns"]
        rows[0]["gap_ns"] = None
        earlier = frames_before(path, rows, f.pages)
        for row in rows:
            found = earlier[row["frame"]]
            row["cycle_ns"] = None if found.t_ns is None else row["t_ns"] - found.t_ns
            row["previous"] = found.data
        return rows[before:]
    last: dict[tuple, dict] = {}
    alike: dict[tuple, dict] = {}
    # The rows for which the frame before is not here, by identifier and with the multiplexer value
    first, first_alike = {}, {}
    for i, row in enumerate(rows):
        key = _same(row)
        row["gap_ns"] = row["t_ns"] - rows[i - 1]["t_ns"] if i else None
        same = last.get(key)
        row["cycle_ns"] = row["t_ns"] - same["t_ns"] if same else None
        if not same:
            first[key] = row
        last[key] = row
        key += (row["page"],)
        same = alike.get(key)
        row["previous"] = same["data"] if same else None
        if not same:
            first_alike[key] = row
        alike[key] = row
    end = rows[0]["frame"]
    for low, high in ((max(end - NEAR, 0), end), (0, max(end - NEAR, 0))):
        if not first_alike or low >= high:
            break
        found = cursor().execute(
            f"SELECT {SAME}, {f.pages} AS page, max(frame), arg_max(t_ns, frame), "
            "arg_max(data, frame) FROM read_parquet($p) "
            "WHERE frame >= $low AND frame < $high AND list_contains($ids, can_id) "
            f"GROUP BY {SAME}, page ORDER BY max(frame) DESC",
            {"p": str(path), "low": low, "high": high, "ids": list({k[1] for k in first_alike})},
        )
        for *key, _, t, data in found.fetchall():
            if row := first.pop(tuple(key[:-1]), None):
                row["cycle_ns"] = row["t_ns"] - t
            if row := first_alike.pop(tuple(key), None):
                row["previous"] = data
    return rows[before:]


class Before(NamedTuple):
    t_ns: int | None  # of the frame before with the same identifier, also of a hidden one
    frame: int | None  # the one before that has the same multiplexer value too
    data: bytes | None


def frames_before(path: Path, rows: list[dict], pages: str) -> dict[int, Before]:
    numbers = [int(r["frame"]) for r in rows]
    found = cursor().execute(
        "SELECT * FROM (SELECT frame, lag(t_ns) OVER same, lag(frame) OVER alike, "
        "lag(data) OVER alike FROM read_parquet($p) "
        "WHERE list_contains($ids, can_id) AND frame <= $last "
        f"WINDOW same AS (PARTITION BY {SAME} ORDER BY frame), "
        f"alike AS (PARTITION BY {SAME}, {pages} ORDER BY frame)) "
        "WHERE list_contains($numbers, frame)",
        {
            "p": str(path),
            "ids": list({r["can_id"] for r in rows}),
            "last": max(numbers),
            "numbers": numbers,
        },
    )
    return {frame: Before(*before) for frame, *before in found.fetchall()}


def _same(row: dict) -> tuple:
    return tuple(row[name] for name in SAME.split(", "))


def messages(s: Session, measurement_id: str, decoder: TraceDecoder) -> list[tuple[int, Message]]:
    """Every recorded identifier that a DBC knows, for layout.py."""
    keys = recorded_identifiers(s, measurement_id)
    return [(_packed([key])[0], m.message) for key in keys if (m := decoder.find(*key))]


def message_names(
    s: Session, measurement_id: str, decoder: TraceDecoder
) -> list[tuple[int, int, bool, str]]:
    """The names that the trace shows, as (channel, can_id, extended, name)."""
    keys = recorded_identifiers(s, measurement_id)
    return [(*key, m.message.name) for key in keys if (m := decoder.find(*key))]


def count(path: Path, f: TraceFilter) -> int:
    where, params = f.where()
    return (
        cursor()
        .execute(f"SELECT count(*) FROM read_parquet($p) WHERE {where}", {"p": str(path), **params})
        .fetchone()[0]
    )


def first_at(path: Path, t_ns: int) -> int | None:
    """The first frame at or after this time."""
    return (
        cursor()
        .execute(
            "SELECT min(frame) FROM read_parquet($p) WHERE t_ns >= $t", {"p": str(path), "t": t_ns}
        )
        .fetchone()[0]
    )


def seek(path: Path, f: TraceFilter, t_ns: int) -> int:
    """Row number, inside the filtered trace, of the first frame at or after t_ns."""
    frame = first_at(path, t_ns)
    if frame is None:
        return max(count(path, f) - 1, 0)
    return row_of(path, f, frame)


def row_of(path: Path, f: TraceFilter, frame: int) -> int:
    """How many rows the filtered trace has before this frame."""
    where, params = f.where()
    if where == "true":
        return frame
    return (
        cursor()
        .execute(
            f"SELECT count(*) FROM read_parquet($p) WHERE frame < $f AND {where}",
            {"p": str(path), "f": frame, **params},
        )
        .fetchone()[0]
    )


def latest(path: Path, f: TraceFilter, t_ns: int | None) -> list[tuple[dict, dict | None]]:
    """The last frame of every identifier up to t_ns, and the one before it, by channel and ID.
    A message with a multiplexer has one for each value of it."""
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
            f"GROUP BY {SAME}, {f.pages} "
            f"ORDER BY channel, error, extended, can_id, rx, {f.pages}",
            {"p": str(path), **params},
        )
        .fetchall()
    ]
    if not pairs:
        return []
    if f.data:  # compared with the frame before, not with the one that has the same bytes
        found = _read(path, [numbers[0] for numbers in pairs], f.pages)
        earlier = frames_before(path, list(found.values()), f.pages)
        pairs = [[n[0]] + [b for b in [earlier[n[0]].frame] if b is not None] for n in pairs]
    rows = _read(path, [n for numbers in pairs for n in numbers], f.pages)
    return [(rows[n[0]], rows[n[1]] if len(n) > 1 else None) for n in pairs]


def _read(path: Path, numbers: list[int], pages: str) -> dict[int, dict]:
    # Written into the query, because DuckDB skips parts of the file only for constants.
    wanted = ", ".join(str(int(n)) for n in numbers)
    rel = cursor().execute(
        f"SELECT *, {pages} AS page FROM read_parquet($p) WHERE frame IN ({wanted})",
        {"p": str(path)},
    )
    names = [d[0] for d in rel.description]
    return {r["frame"]: r for r in (dict(zip(names, x, strict=True)) for x in rel.fetchall())}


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
        "previous": None if (p := row.get("previous")) is None else p.hex(" ").upper(),
        "name": None,
        "sender": None,
        "comment": None,
        "multiplexer": None,
        "j1939": None,
        "error_type": can_errors.TYPES[row.get("error_type") or 0],
        "error_place": can_errors.PLACES.get(row.get("error_place")),
    }
    if match:
        result["name"] = match.message.name
        result["sender"] = ", ".join(match.message.senders) or None
        result["comment"] = match.message.comment
        if not row["error"] and not row["remote"]:
            result["multiplexer"] = layout.page_text(match.message, bytes(row["data"]))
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
                "place": segments(signal),
            }
        )
    return result
