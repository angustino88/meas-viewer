"""Reads the diagnostic messages of the Ethernet frames of a recording (DoIP).

Every message says from whom to whom it goes, so nothing has to be guessed as on CAN.
"""

from collections import defaultdict
from pathlib import Path

from app.decoders import doip
from app.decoders.isotp import Message
from app.domain import buses
from app.parsers.bus_frames import tcp_segment
from app.processing.scan import Report
from app.query import duck

Key = tuple[int, int, bool]  # as in the frame table, see buses.doip_id

EVERYONE = range(0xE000, 0xF000)  # addresses of several ECUs together

# The identifier of a frame has the lower one of its two ports. When a tester uses a lower one than
# DoIP, only the bytes say it.
_PORT = f"{doip.PORT:04X}"
_FRAMES = f"""
    FROM read_parquet($path)
    WHERE channel BETWEEN {buses.ETHERNET * buses.STEP} AND {buses.PDU * buses.STEP - 1}
        AND NOT error AND can_id >> 16 = {buses.TCP}
        AND (can_id & 65535 = {doip.PORT}
            OR (can_id & 65535 < {doip.PORT} AND contains(hex(data[1:96]), '{_PORT}')))
"""


def read(path: Path, most: int, report: Report) -> tuple[dict[Key, list[Message]], int | None]:
    """The requests and responses in the order of time, and where they end if there are too many."""
    found: dict[Key, list[Message]] = defaultdict(list)
    streams: dict[tuple[int, bytes], tuple[doip.Stream, bool]] = {}
    count = 0

    def keep(channel: int, asks: bool, packet: doip.Packet) -> int:
        number = buses.channel_number(buses.DOIP, channel % buses.STEP)
        m = packet.message
        if packet.kind == doip.DIAGNOSTIC:
            if asks:
                key = number, buses.doip_id(packet.source, packet.target), False
            else:
                key = number, buses.doip_id(packet.source, 0), False
                m.tester = packet.target
            found[key].append(m)
            return 1
        if packet.kind == doip.NEGATIVE and not asks:
            asked = found.get((number, buses.doip_id(packet.target, packet.source), False))
            if asked and not asked[-1].refused:
                code = m.data[0]
                asked[-1].refused = doip.REFUSED.get(code, f"Code 0x{code:02X}")
        return 0

    with duck.cursor() as c:
        sql = f"SELECT t_ns, channel, data {_FRAMES} ORDER BY t_ns, frame"
        for batch in c.sql(sql, params={"path": str(path)}).to_arrow_reader(100_000):
            report(None)
            for t, channel, data in zip(*batch.to_pydict().values(), strict=True):
                segment = tcp_segment(data)
                if segment is None or doip.PORT not in segment.ports:
                    continue
                place = channel, segment.ends
                if place not in streams:
                    streams[place] = doip.Stream(), segment.ports[1] == doip.PORT
                stream, asks = streams[place]
                for packet in stream.add(t, segment):
                    count += keep(channel, asks, packet)
                if count >= most:
                    return dict(found), t
    for (channel, _), (stream, asks) in streams.items():
        for packet in stream.finish():
            keep(channel, asks, packet)
    return dict(found), None


def partners(
    messages: dict[Key, list[Message]],
) -> tuple[dict[Key, set[Key]], list[tuple[Key | None, Key | None]]]:
    """For each ECU with responses, the requests that it can answer, and all pairs of both."""
    asking = [k for k in messages if k[1] & 0xFFFF]
    chosen: dict[Key, set[Key]] = {}
    pairs: list[tuple[Key | None, Key | None]] = []
    for key in sorted(k for k in messages if not k[1] & 0xFFFF):
        testers = {m.tester for m in messages[key]}
        mine = {
            q
            for q in asking
            if q[0] == key[0] and q[1] >> 16 in testers and q[1] & 0xFFFF == key[1] >> 16
        }
        chosen[key] = mine | {
            q
            for q in asking
            if q[0] == key[0] and q[1] >> 16 in testers and q[1] & 0xFFFF in EVERYONE
        }
        pairs += [(q, key) for q in sorted(chosen[key])] or [(None, key)]
    answered = {q for qs in chosen.values() for q in qs}
    return chosen, pairs + [(q, None) for q in sorted(asking) if q not in answered]


def is_encrypted(path: Path) -> bool:
    """There is a connection for encrypted diagnostics, which nobody can read here."""
    sql = f"""
        SELECT 1 FROM read_parquet(?)
        WHERE channel BETWEEN {buses.ETHERNET * buses.STEP} AND {buses.PDU * buses.STEP - 1}
            AND can_id = {buses.ethernet_id(0, buses.TCP, doip.PORT_TLS)} LIMIT 1
    """
    with duck.cursor() as c:
        return c.execute(sql, [str(path)]).fetchone() is not None


def addresses(path: Path) -> set[int]:
    """Quickly, before the diagnostics are read: the logical addresses in the frames, as the numbers
    of ECUs in files with names. Now and then there is one too many."""
    header = "(?:01FE|02FD|03FC|04FB|FF00)8001[0-9A-F]{8}([0-9A-F]{4})([0-9A-F]{4})"
    sql = f"""
        SELECT DISTINCT regexp_extract(hex(data), '{header}', 1) || regexp_extract(
            hex(data), '{header}', 2) {_FRAMES}
    """
    with duck.cursor() as c:
        found = [x for (x,) in c.execute(sql, {"path": str(path)}).fetchall() if x]
    return {buses.LOGICAL | int(x[i : i + 4], 16) for x in found for i in (0, 4)}
