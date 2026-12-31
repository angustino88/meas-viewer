"""Trace queries, for the frames of all buses."""

import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pyarrow as pa
from cantools.database.can import Message
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders import containers, j1939
from app.decoders.bulk import segments
from app.decoders.dbc import Match, MessageMatcher
from app.domain import buses, can_errors
from app.domain.models import DatabaseAttachment, FrameIdSummary
from app.processing.checks import name_pattern
from app.query import data_pattern, layout, network, pdus
from app.query.duck import cursor
from app.services.databases import matcher_of
from app.storage.local import LocalStorage


def matcher_for(
    s: Session, attachment_id: str, storage: LocalStorage
) -> tuple[MessageMatcher, int]:
    a = s.get_one(DatabaseAttachment, attachment_id)
    return matcher_of(a, storage), a.can_channel


class TraceDecoder:
    """Resolves identifiers against every DBC attached to a measurement."""

    def __init__(self, s: Session, measurement_id: str, storage: LocalStorage):
        self.attachments = s.scalars(
            select(DatabaseAttachment)
            .where(DatabaseAttachment.measurement_id == measurement_id)
            .order_by(DatabaseAttachment.created_at, DatabaseAttachment.id)
        ).all()
        self._matchers: dict[int, list[MessageMatcher]] = {}
        for a in self.attachments:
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

    def name(self, channel: int, can_id: int, extended: bool) -> str | None:
        """Of its message. A FlexRay slot without a cycle can have several."""
        for matcher in self.matchers(channel):
            if found := matcher.find_all(can_id, extended):
                return ", ".join(dict.fromkeys(m.message.name for m in found))
        return None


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


class Wanted(NamedTuple):
    """The frames of one message."""

    channel: int
    can_ids: tuple[int, ...]  # several for J1939
    extended: bool

    @property
    def keys(self) -> list[int]:
        return [buses.pack(self.channel, i, int(self.extended)) for i in self.can_ids]


Payloads = tuple[np.ndarray, list[bytes]]


class Together:
    """The frames of several messages. The file is only read once, which takes most of the time."""

    def __init__(self, path: Path, wanted: Collection[Wanted]) -> None:
        keys = sorted({key for x in wanted for key in x.keys})
        self._table = (
            cursor()
            .sql(
                f"SELECT frame, t_ns, data, {buses.KEY} AS key FROM read_parquet($p) "
                "WHERE NOT error AND NOT remote AND list_contains($ids, can_id) "
                f"AND list_contains($k, {buses.KEY})",
                params={"p": str(path), "k": keys, "ids": [buses.unpack(k)[1] for k in keys]},
            )
            .to_arrow_table()
        )
        found = self._table["key"].to_numpy()
        # In the order of the recording, which DuckDB does not keep for a longer list.
        self._frame = self._table["frame"].to_numpy()
        order = np.lexsort((self._frame, found))
        ends = np.searchsorted(found[order], keys, side="right")
        starts = np.searchsorted(found[order], keys)
        self._rows = {
            k: order[a:b] for k, a, b in zip(keys, starts.tolist(), ends.tolist(), strict=True)
        }

    def payloads(self, x: Wanted) -> Payloads:
        """The same as the function below."""
        rows = np.concatenate([self._rows[key] for key in x.keys])
        if len(x.keys) > 1:
            rows = rows[np.argsort(self._frame[rows])]
        table = self._table.take(pa.array(rows))
        return table["t_ns"].to_numpy(), table["data"].to_pylist()


def payloads(path: Path, x: Wanted) -> Payloads:
    table = (
        cursor()
        .sql(
            "SELECT t_ns, data FROM read_parquet($p) WHERE channel = $c "
            "AND list_contains($ids, can_id) AND extended = $x AND NOT error AND NOT remote",
            params={"p": str(path), "c": x.channel, "ids": list(x.can_ids), "x": x.extended},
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
            parts.append(_one_of("$ids", self.identifiers))
        if self.hidden:
            params["hidden"] = _packed(self.hidden)
            parts.append(f"NOT ({_one_of('$hidden', self.hidden)})")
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


# An identifier in the lists of the trace. The cycles of a FlexRay slot are one row, unless the
# database has several messages for them: these are different pages.
ROW_ID = buses.ROW_ID
# Fixed position has one row for each of these, and for each value of the multiplexer. Every filter
# takes or leaves all frames of such a group, apart from those that look at the data.
SAME = f"channel, {ROW_ID}, extended, rx, error"

# Same packing as the frame index: one integer list is much faster than ORs.
# An error frame without an identifier is stored with 0.
_KNOWN_ID = "(NOT error OR can_id > 0)"


def _one_of(name: str, identifiers: list[tuple[int, int, bool]]) -> str:
    test = f"list_contains({name}, {buses.KEY})"
    # A filter for FlexRay can have the whole slot, or only one of its cycles.
    if any(buses.bus_of(c) == buses.FLEXRAY for c, _, _ in identifiers):
        test = f"({test} OR list_contains({name}, {buses.key_sql(ROW_ID)}))"
    return f"{_KNOWN_ID} AND {test}"


def _packed(identifiers: list[tuple[int, int, bool]]) -> list[int]:
    return [buses.pack(c, i, int(x)) for c, i, x in identifiers]


def search_identifiers(
    s: Session, measurement_id: str, text: str, decoder: TraceDecoder
) -> list[tuple[int, int, bool]]:
    """Identifiers whose hex ID or DBC message name matches one of the words, which can have * and ?
    in them. A container is also found by the names of its PDUs."""
    tests = [_identifier_test(word) for word in re.split(r"[\s,;]+", text) if word]
    result = []
    for key in recorded_identifiers(s, measurement_id):
        match = decoder.find(*key)
        names = [""]
        if match:
            names = [match.message.name, *(p.name for p in containers.pdus_of(match.message))]
        if any(test(key, name) for test in tests for name in names):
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
        return lambda key, text: (
            bool(number.fullmatch(_searched(key))) or (not only_id and bool(name.search(text)))
        )
    return lambda key, text: (
        _searched(key) == digits
        or (not only_id and (word in text.lower() or word in _protocol(key)))
    )


def _searched(key: tuple[int, int, bool]) -> str:
    """The number that the trace shows: hexadecimal, but FlexRay slots and ports are decimal."""
    channel, identifier, _ = key
    if buses.bus_of(channel) == buses.FLEXRAY:
        return str(buses.flexray_parts(identifier)[0])
    if buses.bus_of(channel) == buses.ETHERNET and identifier >> 16:
        return str(identifier & 0xFFFF)
    return f"{identifier:x}"


def _protocol(key: tuple[int, int, bool]) -> str:
    return buses.identifier_name(*key).lower() if buses.bus_of(key[0]) == buses.ETHERNET else ""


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
        found = re.fullmatch(r"(\d{1,5})-([0-9A-F]{1,8})(x?)", key)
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
    result = {}
    for row in rows:
        identifier = buses.without_cycle(row.can_channel, row.can_id)
        key = (row.can_channel, identifier, row.extended)
        if key in result:  # another cycle of a FlexRay slot
            result[key]["frame_count"] += row.frame_count
            continue
        match = decoder.find(*key)
        result[key] = {
            "key": identifier_key(*key),
            "channel": row.can_channel,
            "can_id": identifier,
            "extended": row.extended,
            "name": decoder.name(*key),
            "source_address": match.source_address if match else None,
            "pdus": [p.name for p in containers.pdus_of(match.message)] if match else [],
            "frame_count": row.frame_count,
        }
    return list(result.values())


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
            f"WHERE frame >= $low AND frame < $high AND list_contains($ids, {ROW_ID}) "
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
        f"WHERE list_contains($ids, {ROW_ID}) AND frame <= $last "
        f"WINDOW same AS (PARTITION BY {SAME} ORDER BY frame), "
        f"alike AS (PARTITION BY {SAME}, {pages} ORDER BY frame)) "
        "WHERE list_contains($numbers, frame)",
        {
            "p": str(path),
            "ids": list({_same(r)[1] for r in rows}),
            "last": max(numbers),
            "numbers": numbers,
        },
    )
    return {frame: Before(*before) for frame, *before in found.fetchall()}


def _same(row: dict) -> tuple:
    channel, extended = row["channel"], row["extended"]
    identifier = buses.without_cycle(channel, row["can_id"])
    return channel, identifier, extended, row["rx"], row["error"]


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
            f"ORDER BY channel, error, extended, {ROW_ID}, rx, {f.pages}",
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
    bus = buses.bus_of(row["channel"])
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
        "pdus": None,
        "pdu": row.get("pdu"),
        "j1939": None,
        "error_type": can_errors.TYPES[row["error_type"]],
        "error_place": can_errors.PLACES.get(row["error_place"]),
        "route": network.route(bytes(row["data"])) if bus == buses.ETHERNET else None,
    }
    if match:
        result["name"] = match.message.name
        result["sender"] = ", ".join(match.message.senders) or None
        result["comment"] = match.message.comment
        if not row["error"] and not row["remote"]:
            data = bytes(row["data"])
            result["multiplexer"] = layout.page_text(match.message, data)
            if containers.of(match.message):
                parts = containers.parts_of(match.message, data)
                result["pdus"] = [
                    {
                        "name": p.pdu and p.pdu.name,
                        "header": p.header or None,
                        "first": p.first,
                        "length": p.length,
                    }
                    for p in parts
                ]
        if match.source_address is not None:
            result["j1939"] = {
                "pgn": j1939.pgn(row["can_id"]),
                "source": match.source_address,
                "destination": j1939.destination_address(row["can_id"]),
            }
    return result


def with_pdus(path: Path, rows: list[dict], decoder: TraceDecoder, index: pdus.Index) -> list[dict]:
    """The rows of `latest`, as `describe` gives them, and below every container one row for each of
    its PDUs. Its last frame with this PDU can be an older one than that of the container."""
    wanted, numbers = [], set()
    for row in rows:
        wanted.append((row, None, []))
        if not (message := _container(row, decoder)):
            continue
        identifier = buses.without_cycle(row["channel"], row["can_id"])
        key = row["channel"], identifier, row["extended"], row["rx"]
        for pdu, places in index.of(key, message).items():
            end = int(np.searchsorted(places.frames, row["frame"], "right"))
            last = [
                (int(places.frames[i]), int(places.first[i]), int(places.length[i]))
                for i in range(max(end - 2, 0), end)
            ]
            if last:
                wanted.append((row, pdu, last[::-1]))
                numbers.update(frame for frame, _, _ in last)
    contents = _read(path, sorted(numbers), layout.NO_PAGE) if numbers else {}
    result = []
    for row, pdu, last in wanted:
        if pdu is None:
            result.append(row)
            continue
        frames = [contents[frame] for frame, _, _ in last]
        data = [
            bytes(x["data"])[first : first + length]
            for x, (_, first, length) in zip(frames, last, strict=True)
        ]
        frame, first, length = last[0]
        result.append(
            {
                **row,
                "frame": frame,
                "t_ns": frames[0]["t_ns"],
                **{x: frames[0][x] for x in ("can_id", "fd", "brs", "esi", "dlc")},
                "data": data[0].hex(" ").upper(),
                "previous": data[1].hex(" ").upper() if len(data) > 1 else None,
                "cycle_ns": frames[0]["t_ns"] - frames[1]["t_ns"] if len(data) > 1 else None,
                "name": pdu.name,
                "sender": ", ".join(pdu.senders) or row["sender"],
                "comment": pdu.comment,
                "multiplexer": layout.page_text(pdu, data[0]),
                "pdus": None,
                "pdu": {"container": row["name"], "first": first, "length": length},
            }
        )
    return result


def _container(row: dict, decoder: TraceDecoder) -> Message | None:
    """The message of a row, if it has PDUs in containers."""
    if row["error"] or row["remote"]:
        return None
    match = decoder.find(row["channel"], row["can_id"], row["extended"])
    return match.message if match and containers.of(match.message) else None


def decode_row(row: dict, decoder: TraceDecoder, first: int | None = None) -> list[dict]:
    """Every signal of one frame, decoded by cantools. `pdu` is the number of its PDU in the
    containers, see `describe`. With `first`, only those of the PDU that begins at this byte, as if
    it was a frame."""
    if row["error"] or row["remote"]:
        return []
    match = decoder.find(row["channel"], row["can_id"], row["extended"])
    if not match:
        return []
    data = bytes(row["data"])
    result = [] if first is not None else _decode(match.message, data)
    for i, part in enumerate(containers.parts_of(match.message, data)):
        if part.pdu and first in (None, part.first):
            content = data[part.first : part.first + part.length]
            result += _decode(part.pdu.message, content, i, part.first if first is None else 0)
    return result


def _decode(message: Message, data: bytes, pdu: int | None = None, first: int = 0) -> list[dict]:
    if not message.signals:
        return []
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
                "place": [(byte + first, low, count) for byte, low, count in segments(signal)],
                "pdu": pdu,
            }
        )
    return result
