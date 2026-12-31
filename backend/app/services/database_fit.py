"""Which of two database files describes a recording better.

Only where the files differ it says something: which identifiers were sent, how long the frames
are, and how often they come. A new factor or name cannot be seen in the frames.
"""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders.arxml import Cluster
from app.decoders.dbc import MessageMatcher, is_j1939
from app.domain import buses
from app.domain.models import FrameIdSummary, Measurement
from app.processing.findings import FD_LENGTHS, TOLERANCE
from app.query import expected
from app.query.duck import cursor
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

LEAST_FRAMES = 5  # for a cycle time
CLEAR = 2  # one file must have more than so many times the signs of the other one


def _matchers(*clusters: Cluster) -> list[MessageMatcher]:
    return [MessageMatcher("", c, is_j1939(c)) for c in clusters]


def channel_of(
    s: Session, m: Measurement, before: Cluster, after: Cluster, wanted: int | None
) -> tuple[int, dict[int, list[FrameIdSummary]]]:
    """The channel of which the files know most, and what every channel of this bus has."""
    rows: dict[int, list[FrameIdSummary]] = {}
    for x in s.scalars(
        select(FrameIdSummary)
        .where(FrameIdSummary.measurement_id == m.id)
        .order_by(FrameIdSummary.can_channel, FrameIdSummary.can_id)
    ):
        if buses.bus_of(x.can_channel) == before.bus:
            rows.setdefault(x.can_channel, []).append(x)
    if not rows:
        raise ServiceError(409, f"This recording has no {buses.NAMES[before.bus]} frames.")
    if wanted is not None:
        if wanted not in rows:
            raise ServiceError(404, "This recording has no such channel.")
        return wanted, rows
    matchers = _matchers(before, after)

    def known(of: int) -> int:
        return sum(any(f.find(x.can_id, x.extended) for f in matchers) for x in rows[of])

    return max(rows, key=known), rows


def channels(rows: dict[int, list[FrameIdSummary]]) -> list[dict]:
    return [{"channel": c, "name": buses.channel_name(c)} for c in rows]


def check(
    s: Session,
    m: Measurement,
    storage: LocalStorage,
    before: Cluster,
    after: Cluster,
    channel: int | None,
) -> dict:
    channel, rows = channel_of(s, m, before, after, channel)
    matchers = _matchers(before, after)

    signs: dict[tuple, dict] = {}
    totals = [[0, 0], [0, 0]]  # identifiers and frames that each file knows
    doubtful = []  # both files know it, and say something else about it
    for x in rows[channel]:
        found = [f.find(x.can_id, x.extended) for f in matchers]
        for total, match in zip(totals, found, strict=True):
            total[0] += bool(match)
            total[1] += x.frame_count if match else 0
        if not any(found):
            continue
        told = [match and expected.of(match, before.bus) for match in found]
        if all(found):
            wanted = [
                what
                for what in ("length", "cycle_ns")
                if all(told) and told[0][what] and told[1][what] and told[0][what] != told[1][what]
            ]
            if wanted:
                doubtful.append((x, found, told, wanted))
            continue
        name = next(match for match in found if match).message.name
        sign = {**_who(x, name), "what": "id", "recorded": None, "before": None, "after": None}
        signs[name, "id"] = {**sign, "fits": "before" if found[0] else "after"}
    measured = measure(storage.frames_path(m.id), [x for x, *_ in doubtful])
    for x, found, told, wanted in doubtful:
        length, cycle = measured.get((x.can_id, x.extended), (None, None))
        name = found[1].message.name
        for what in wanted:
            now = length if what == "length" else cycle
            if now is None or (what == "cycle_ns" and x.frame_count < LEAST_FRAMES):
                continue
            fits = [is_like(what, now, t) for t in told]
            if fits[0] == fits[1]:
                continue  # it is like both, or like none of them
            scale = 1 if what == "length" else 1e6
            signs[name, what] = {
                **_who(x, name),
                "what": "length" if what == "length" else "cycle_ms",
                "recorded": round(now / scale, 3),
                "before": told[0][what] / scale,
                "after": told[1][what] / scale,
                "fits": "before" if fits[0] else "after",
            }
    counts = [sum(x["fits"] == side for x in signs.values()) for side in ("before", "after")]
    return {
        "channel": channel,
        "channels": channels(rows),
        "identifiers": len(rows[channel]),
        "frames": sum(x.frame_count for x in rows[channel]),
        "before": {"identifiers": totals[0][0], "frames": totals[0][1], "signs": counts[0]},
        "after": {"identifiers": totals[1][0], "frames": totals[1][1], "signs": counts[1]},
        "fits": _verdict(*counts),
        "signs": list(signs.values()),
    }


def _verdict(before: int, after: int) -> str | None:
    if before > CLEAR * after:
        return "before"
    return "after" if after > CLEAR * before else None


def _who(x: FrameIdSummary, name: str) -> dict:
    return {"message": name, "id": x.can_id, "extended": x.extended}


def is_like(what: str, now: float, told: dict) -> bool:
    """The same rules as in the bus health."""
    if what == "length":
        return now == next((n for n in FD_LENGTHS if n >= told["length"]), told["length"])
    wanted = [x for x in (told["cycle_ns"], told["fast_ns"]) if x]
    return any(abs(now - x) <= TOLERANCE * x for x in wanted)


def measure(path: Path, rows: list[FrameIdSummary]) -> dict[tuple[int, bool], tuple[int, float]]:
    """The usual length in bytes and the usual distance in ns, by identifier."""
    if not rows:
        return {}
    keys = [buses.pack(x.can_channel, x.can_id, int(x.extended)) for x in rows]
    found = cursor().sql(
        "SELECT can_id, extended, mode(size), median(distance) FROM ("
        "  SELECT can_id, extended, octet_length(data) AS size,"
        "  t_ns - lag(t_ns) OVER (PARTITION BY can_id, extended ORDER BY t_ns) AS distance"
        f"  FROM read_parquet($p) WHERE NOT error AND NOT remote AND list_contains($k, {buses.KEY})"
        ") GROUP BY can_id, extended",
        params={"p": str(path), "k": keys},
    )
    return {(i, bool(x)): (size, distance) for i, x, size, distance in found.fetchall()}
