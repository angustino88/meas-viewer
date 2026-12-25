"""The same recorded frames, read with two database files.

It shows what a new factor, type or place really does. The frames alone cannot say that, see
`database_fit.py`, but values that nobody would expect can.
"""

import numpy as np
from sqlalchemy.orm import Session

from app.decoders import bulk
from app.decoders.arxml import Cluster
from app.decoders.comparison import signal_pairs
from app.decoders.contents import Entry, entries
from app.decoders.dbc import MessageMatcher, is_j1939
from app.domain import buses
from app.domain.models import FrameIdSummary, Measurement
from app.processing.units import convert
from app.query.duck import cursor
from app.services import database_fit
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST_FRAMES = 100_000  # of a longer recording, each second, third, … frame
POINTS = 160  # of a curve
MOST_CURVES = 40
SAME = 1e-6  # of the range of the values: far less than one bit


def read(
    s: Session,
    m: Measurement,
    storage: LocalStorage,
    before: Cluster,
    after: Cluster,
    numbers: tuple[int, int],
    channel: int | None,
) -> dict:
    found = [_entry(c, n) for c, n in zip((before, after), numbers, strict=True)]
    if any(e.containers for e in found):
        raise ServiceError(409, "The values of a PDU in a container cannot be compared here.")
    channel, rows = database_fit.channel_of(s, m, before, after, channel)
    sent = []
    for cluster, e in zip((before, after), found, strict=True):
        matcher = MessageMatcher("", cluster, is_j1939(cluster))
        sent.append(
            [
                x
                for x in rows[channel]
                if (y := matcher.find(x.can_id, x.extended)) and y.message is e.message
            ]
        )
    result = {
        "channel": channel,
        "channels": database_fit.channels(rows),
        "known": {"before": bool(sent[0]), "after": bool(sent[1])},
        "frames": 0,
        "used": 0,
        "signals": [],
    }
    # With another ID, only one of the files knows the frames. Both can read their bytes.
    if not (rows_of := sent[0] or sent[1]):
        return result
    frames, times, payloads = _frames(storage, m, rows_of)
    result |= {"frames": frames, "used": len(payloads)}
    if payloads:
        result["signals"] = _compare(found[0], found[1], times, payloads)
    return result


def _entry(cluster: Cluster, number: int) -> Entry:
    rows = entries(cluster)
    if not 0 <= number < len(rows):
        raise ServiceError(404, "This message does not exist.")
    return rows[number]


def _frames(
    storage: LocalStorage, m: Measurement, sent: list[FrameIdSummary]
) -> tuple[int, np.ndarray, list[bytes]]:
    count = sum(x.frame_count for x in sent)
    keys = [buses.pack(x.can_channel, x.can_id, int(x.extended)) for x in sent]
    step = max(-(-count // MOST_FRAMES), 1)
    rows = cursor().sql(
        "SELECT t_ns, data FROM ("
        f"  SELECT t_ns, data, row_number() OVER (ORDER BY t_ns) AS row"
        "  FROM read_parquet($p) WHERE NOT error AND NOT remote"
        f" AND list_contains($k, {buses.KEY})"
        f") WHERE (row - 1) % {step} = 0 ORDER BY t_ns",
        params={"p": str(storage.frames_path(m.id)), "k": keys},
    )
    found = rows.fetchall()
    return count, np.array([t for t, _ in found], "int64"), [bytes(d) for _, d in found]


def _compare(a: Entry, b: Entry, times: np.ndarray, payloads: list[bytes]) -> list[dict]:
    pairs, _, _ = signal_pairs(a.message, b.message)
    old, new = (bulk.decode_message(e.message, payloads) for e in (a, b))
    result = []
    for x, y, _ in pairs:
        p, q = old[x.name], new[y.name]
        into = convert(y.unit or "", x.unit or "")
        now = q.values.astype("float64")
        shown = now if into is None else now * into[0] + into[1]  # in the unit of the old file
        then = p.values.astype("float64")
        same = _same(then, p.valid, shown, q.valid)
        result.append(
            {
                "before_name": x.name,
                "after_name": y.name,
                "same": same,
                "unit": x.unit or None,
                "before": _summary(then, p.valid, x, (1.0, 0.0)),
                "after": _summary(shown, q.valid, y, into or (1.0, 0.0)),
                "after_unit": (x.unit if into else y.unit) or None,
                "curve": None,
            }
        )
        if not same and sum(r["curve"] is not None for r in result) < MOST_CURVES:
            result[-1]["curve"] = _curve(times, (then, p.valid), (shown, q.valid))
    return result


def _same(a: np.ndarray, valid_a: np.ndarray, b: np.ndarray, valid_b: np.ndarray) -> bool:
    if (valid_a != valid_b).any():
        return False
    a, b = a[valid_a], b[valid_b]
    good = np.isfinite(a)
    if (good != np.isfinite(b)).any():
        return False
    if not good.any():
        return True
    a, b = a[good], b[good]
    return bool(np.abs(a - b).max() <= SAME * max(np.abs(a).max(), np.abs(b).max()))


def _summary(values, valid, signal, into: tuple[float, float]) -> dict | None:
    """None: the file finds the signal in no frame, because they are too short or it is not sent."""
    values = values[valid & np.isfinite(values)]
    if not len(values):
        return None
    limits = [signal.minimum, signal.maximum]
    outside = None
    if None not in limits and float(limits[0]) < float(limits[1]):  # 0 to 0 means no limits
        low, high = sorted(float(x) * into[0] + into[1] for x in limits)
        little = 1e-9 * max(abs(low), abs(high))
        outside = float(((values < low - little) | (values > high + little)).mean())
    return {
        "minimum": float(values.min()),
        "maximum": float(values.max()),
        "mean": float(values.mean()),
        "outside": outside,
    }


def _curve(times: np.ndarray, *sides: tuple[np.ndarray, np.ndarray]) -> dict:
    """Both at the same frames, from the start to the end."""
    at = np.unique(np.linspace(0, len(times) - 1, min(POINTS, len(times))).round().astype(int))

    def line(values: np.ndarray, valid: np.ndarray) -> list[float | None]:
        good = valid & np.isfinite(values)
        return [float(values[i]) if good[i] else None for i in at]

    before, after = (line(*x) for x in sides)
    return {"seconds": (times[at] / 1e9).tolist(), "before": before, "after": after}
