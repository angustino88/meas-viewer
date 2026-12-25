"""Finds the diagnostic messages (UDS) of a recording, on CAN and in Ethernet frames (DoIP), and
which response belongs to which request. No description file is needed: the first bytes of the
frames say it."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import pyarrow as pa

from app.decoders import isotp, uds
from app.decoders.uds_names import (
    ANSWER,
    NEGATIVE,
    OBD,
    PENDING,
    SERVICES,
    SILENT,
    WITH_SUBFUNCTION,
)
from app.domain import buses
from app.processing import doip
from app.processing.scan import Report
from app.query import duck

MOST = 100_000  # messages in one result
WRONG = 0.05  # share of frames of an identifier that may not fit, because of lost frames
RIGHT = 0.95  # share of messages with a known service
TESTER_PRESENT = 0x3E

Key = tuple[int, int, bool]  # channel, identifier, extended


class Link(NamedTuple):
    """The identifiers of one ECU, as the user has given them. One of them can be missing."""

    request: Key | None
    response: Key | None


@dataclass(slots=True)
class Exchange:
    """A request with the response of one ECU. One of them can be missing."""

    request: isotp.Message | None = None
    request_key: Key | None = None
    response: isotp.Message | None = None
    response_key: Key | None = None
    pending: list[isotp.Message] = field(default_factory=list)  # NRC 0x78 before the response

    @property
    def start_ns(self) -> int:
        first = self.request or (self.pending[0] if self.pending else self.response)
        return first.start_ns if first else 0


class Result(NamedTuple):
    links: list[tuple[Key | None, Key | None]]
    exchanges: list[Exchange]
    until_ns: int | None  # where the list ends, if there were too many messages


def analyze(path: Path, report: Report, links: Sequence[Link] | None = None) -> Result:
    """`links`: only for CAN. A message of DoIP says itself from whom to whom it goes."""
    report(None)
    pairs, requests, messages, until = _on_can(path, report, links)
    packed, ends = doip.read(path, MOST, report)
    if packed:
        more, others = doip.partners(packed)
        pairs, requests, messages = pairs + others, requests | more, messages | packed
        starts = sorted(m.start_ns for all_of in messages.values() for m in all_of)
        if len(starts) > MOST:
            ends = min(ends or starts[MOST], starts[MOST])
        if until or ends:
            until = min(x for x in (until, ends) if x)
            messages = {
                k: [m for m in all_of if m.start_ns <= until] for k, all_of in messages.items()
            }
    return Result(pairs, _exchanges(messages, requests), until)


_Pairs = list[tuple[Key | None, Key | None]]
_Found = tuple[_Pairs, dict[Key, set[Key]], dict[Key, list[isotp.Message]], int | None]


def _on_can(path: Path, report: Report, links: Sequence[Link] | None) -> _Found:
    """Pairs, for each identifier with responses those that it answers, messages, and the end."""
    chosen = {k: None for link in links or () for k in link if k}
    keys = list(chosen) if links else _candidates(path)
    if not keys:
        return [], {}, {}, None
    messages, until = _read(path, keys, report)
    if links:
        requests: dict[Key, set[Key]] = defaultdict(set)
        for link in links:
            if link.response:
                requests[link.response] |= {link.request} if link.request else set()
        pairs: _Pairs = list(dict.fromkeys(tuple(x) for x in links))
    else:
        requests, pairs = _partners(messages)
    used = {k for pair in pairs for k in pair if k}
    return pairs, requests, {k: messages[k] for k in used}, until


# Which identifiers are used for diagnostics


PHYSICAL, FUNCTIONAL = 0x18DA, 0x18DB  # upper half of an extended identifier: to one ECU, to all


def _is_usual(key: Key) -> bool:
    """Those of ISO 15765-4, where also a single message without an answer is believed."""
    _, can_id, extended = key
    if extended:
        return can_id >> 16 in (PHYSICAL, FUNCTIONAL)
    return can_id == 0x7DF or 0x7E0 <= can_id <= 0x7EF


_SERVICES = [*SERVICES, *(x + ANSWER for x in SERVICES), NEGATIVE]
_OBD = [*OBD, *(x + ANSWER for x in OBD)]


def _candidates(path: Path) -> list[Key]:
    """Every identifier whose frames can be of the transport protocol and begin with a service of
    UDS. That is quick to say for all frames, and leaves out nearly all other messages."""

    def byte(i: str) -> str:
        return f"TRY_CAST('0x' || substr(h, 2 * ({i}) + 1, 2) AS INTEGER)"

    names = ", ".join(map(str, _SERVICES))
    obd = ", ".join(map(str, _OBD))
    usual = (  # as in _is_usual
        f"(extended AND can_id >> 16 IN ({PHYSICAL}, {FUNCTIONAL})) OR (NOT extended"
        f" AND (can_id = {0x7DF} OR can_id BETWEEN {0x7E0} AND {0x7EF}))"
    )
    # `begin`: where the message begins. NULL: this frame is not the first one of a message.
    sql = f"""
        WITH frames AS (
            SELECT channel, can_id, extended, octet_length(data) AS n, hex(data[1:7]) AS h
            FROM read_parquet(?)
            WHERE channel < {buses.STEP} AND NOT error AND NOT remote
        ), parts AS (
            SELECT *, {byte("0")} >> 4 AS kind, {byte("0")} & 15 AS low, {usual} AS usual
            FROM frames
        ), starts AS (
            SELECT *, CASE
                WHEN kind = 0 AND n <= 8 AND low BETWEEN 1 AND n - 1 THEN 1
                WHEN kind = 0 AND n > 8 AND low = 0 AND {byte("1")} BETWEEN 1 AND n - 2 THEN 2
                WHEN kind = 1 AND n >= 8 THEN if(h LIKE '1000%', 6, 2)
            END AS begin
            FROM parts
        ), known AS (
            SELECT channel, can_id, extended, begin, CASE
                WHEN begin IS NULL THEN kind = 2 OR (kind = 3 AND low <= 2)
                ELSE {byte("begin")} IN ({names}) OR (usual AND {byte("begin")} IN ({obd}))
            END AS fits
            FROM starts
        )
        SELECT channel, can_id, extended FROM known
        GROUP BY ALL
        HAVING count(begin) > 0
            AND count(*) FILTER (WHERE fits IS NOT TRUE) <= {WRONG} * count(*)
        ORDER BY ALL
    """
    with duck.cursor() as c:
        return [(ch, i, x) for ch, i, x in c.execute(sql, [str(path)]).fetchall()]


def _read(
    path: Path, keys: Sequence[Key], report: Report
) -> tuple[dict[Key, list[isotp.Message]], int | None]:
    """The messages of these identifiers, in the order of time."""
    wanted = ", ".join(f"({ch}, {i}, {x})" for ch, i, x in keys)
    sql = f"""
        SELECT t_ns, channel, can_id, extended, data FROM read_parquet(?)
        WHERE (channel, can_id, extended) IN ({wanted}) AND NOT error AND NOT remote
        ORDER BY t_ns, frame
    """
    found = {key: isotp.Assembler() for key in keys}
    messages: dict[Key, list[isotp.Message]] = {key: [] for key in keys}
    count, until = 0, None
    with duck.cursor() as c:
        for batch in c.sql(sql, params=[str(path)]).to_arrow_reader(100_000):
            report(None)
            columns = pa.Table.from_batches([batch]).to_pydict().values()
            for t, ch, can_id, extended, data in zip(*columns, strict=True):
                key = ch, can_id, extended
                if done := found[key].add(t, data):
                    messages[key] += done
                    count += len(done)
                    if count >= MOST:
                        until = t
                        break
            if until is not None:
                break
    if until is None:
        for key, assembler in found.items():
            messages[key] += assembler.finish()
    return messages, until


def _partners(
    messages: dict[Key, list[isotp.Message]],
) -> tuple[dict[Key, set[Key]], list[tuple[Key | None, Key | None]]]:
    """For each identifier with responses, those whose requests it answers."""
    asking, answering = [], []
    for key, all_of in messages.items():
        begun = [m.data for m in all_of if m.data]
        for fits, side in ((uds.is_request, asking), (uds.is_response, answering)):
            if begun and sum(map(fits, begun)) >= RIGHT * len(begun):
                side.append(key)
    chosen: dict[Key, set[Key]] = {}
    for channel in {k[0] for k in answering}:
        questions = [k for k in asking if k[0] == channel]
        # Each answer is a vote for every identifier with such a request before it.
        votes = _votes({k: messages[k] for k in [*questions, *answering] if k[0] == channel})
        for key in (k for k in answering if k[0] == channel):
            best = max(votes[key], key=lambda q: _weight(votes[key][q], q, key), default=None)
            if best is not None:
                # Requests to all ECUs have an identifier of their own.
                shared = {q for q in votes[key] if _is_functional(q)}
                chosen[key] = {best} | shared
            elif _is_usual(key):
                chosen[key] = set()
    # An identifier to which many answer is not the one of a single ECU.
    asked = Counter(q for qs in chosen.values() for q in qs)
    for key, qs in chosen.items():
        for q, n in asked.items():
            if n > 1 and q[0] == key[0]:
                qs.add(q)
    pairs: list[tuple[Key | None, Key | None]] = []
    for key, qs in sorted(chosen.items()):
        pairs += [(q, key) for q in sorted(qs)] or [(None, key)]
    talking = {k[0] for k in chosen if chosen[k]}
    for q in asking:
        # Nobody has answered. That is believed where other diagnostics are on the bus.
        if q not in asked and (_is_usual(q) or q[0] in talking and _is_right(messages[q])):
            pairs.append((q, None))
    return chosen, pairs


def _is_functional(key: Key) -> bool:
    _, can_id, extended = key
    return can_id >> 16 == FUNCTIONAL if extended else can_id == 0x7DF


def _belongs(request: Key, response: Key) -> bool:
    """The usual pairs, for when the votes are equal."""
    (_, a, extended), (_, b, also) = request, response
    if extended and also and a >> 16 == b >> 16 == PHYSICAL:
        return a & 0xFF == b >> 8 & 0xFF and a >> 8 & 0xFF == b & 0xFF
    return not extended and not also and b == a + 8


def _weight(votes: list[bool], request: Key, response: Key) -> tuple:
    """The right one fits to all answers. Others can too, when a tester asks one ECU after the other
    the same. Then it is the one that was asked last."""
    return len(votes), _belongs(request, response), sum(votes)


def _is_right(messages: list[isotp.Message]) -> bool:
    return all(m.data and uds.decode(m.data).problem is None for m in messages)


def _votes(messages: dict[Key, list[isotp.Message]]) -> dict[Key, dict[Key, list[bool]]]:
    """For each identifier with responses, the requests that fit: whether it was the last one."""
    result: dict[Key, dict[Key, list[bool]]] = defaultdict(lambda: defaultdict(list))
    waiting: dict[Key, isotp.Message] = {}
    for key, m in _by_time(messages):
        if not m.data:
            continue
        if uds.is_request(m.data):
            waiting[key] = m
            continue
        fitting = [q for q, request in waiting.items() if _answers(request.data, m.data)]
        last = max(fitting, key=lambda q: waiting[q].start_ns, default=None)
        for q in fitting:
            result[key][q].append(q == last)
    return result


# Which response belongs to which request

# How many bytes after the service a response repeats
_REPEATED = {
    **dict.fromkeys((0x10, 0x11, 0x19, 0x27, 0x28, 0x36, 0x3E, 0x85), 1),
    **dict.fromkeys((0x2E, 0x2F), 2),
    0x31: 3,
}


def _answers(request: bytes, response: bytes) -> bool:
    sid = request[0]
    if response[0] == NEGATIVE:
        return len(response) > 1 and response[1] == sid
    if response[0] != sid + ANSWER:
        return False
    if sid == 0x22:  # not always the first one, because an ECU leaves out what it does not know
        did = response[1:3]
        return any(request[i : i + 2] == did for i in range(1, len(request), 2))
    n = _REPEATED.get(sid, 0)
    first, second = request[1 : 1 + n], response[1 : 1 + n]
    if sid in WITH_SUBFUNCTION and first and second:
        first = bytes([first[0] & ~SILENT]) + first[1:]
        second = bytes([second[0] & ~SILENT]) + second[1:]
    return first == second


def _by_time(messages: dict[Key, list[isotp.Message]]) -> list[tuple[Key, isotp.Message]]:
    return sorted(((k, m) for k, all_of in messages.items() for m in all_of), key=_start)


def _start(x: tuple[Key, isotp.Message]) -> int:
    return x[1].start_ns


def _exchanges(
    messages: dict[Key, list[isotp.Message]], requests: dict[Key, set[Key]]
) -> list[Exchange]:
    """`requests`: for each identifier with responses, those that it answers."""
    result: list[Exchange] = []
    # The last request of each identifier, and what each ECU has answered to it. "Tester present"
    # may be sent while an answer is still awaited, so it does not replace that request.
    waiting: dict[tuple[Key, bool], tuple[isotp.Message, dict[Key, Exchange]]] = {}

    def close(request: isotp.Message, key: Key, answers: dict[Key, Exchange]) -> None:
        result.extend(answers.values() or [Exchange(request, key)])

    for key, m in _by_time(messages):
        if key not in requests or (m.data and uds.is_request(m.data)):
            place = key, m.data[:1] == bytes([TESTER_PRESENT])
            if place in waiting:
                old, answers = waiting[place]
                close(old, key, answers)
            waiting[place] = m, {}
            continue
        found = None
        for (q, _), (request, answers) in waiting.items():
            exchange = answers.get(key)
            open_yet = exchange is None or exchange.response is None
            mine = q in requests[key] and m.tester in (None, q[1] >> 16)
            if mine and open_yet and m.data and _answers(request.data, m.data):
                if found is None or request.start_ns > found[1].start_ns:
                    found = q, request, answers
        if found is None:
            result.append(Exchange(response=m, response_key=key))
            continue
        q, request, answers = found
        exchange = answers.setdefault(key, Exchange(request, q, None, key))
        if len(m.data) > 2 and m.data[0] == NEGATIVE and m.data[2] == PENDING:
            exchange.pending.append(m)
        else:
            exchange.response = m
    for (key, _), (request, answers) in waiting.items():
        close(request, key, answers)
    return sorted(result, key=lambda x: x.start_ns)
