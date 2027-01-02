"""Puts two recordings of one drive on the same time axis. No file is changed: the answer is only by
how much one of them is moved in the window."""

import re
from collections.abc import Callable
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import ChannelGroup, Measurement, Signal
from app.processing import alignment
from app.processing.compute import read_series
from app.query import series
from app.services import conversion
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST_PAIRS = 8
MOST_SAMPLES = 20_000_000  # of all pairs
# What moves the car changes slowly and often, so it has one place where it fits.
_MOTION = re.compile(r"speed|veloc|geschw|accel|yaw|steer|wheel|rpm|torque|pedal|press", re.I)
_USELESS = re.compile(r"count|crc|checksum|alive|cntr|time_?stamp", re.I)  # fit everywhere or never

_ENDINGS = re.compile(r"_(?:[a-z]|en|bool|[uif](?:8|16|32|64)|[us]int(?:8|16|32|64))$")


def plain_name(name: str) -> str:
    """aebdecelrequest for AEB_DecelRequest and Aeb.Aeb_DecelRequest_f32"""
    last = re.split(r"[./\\:]", re.sub(r"(\[\w*\])+$", "", name))[-1] or name
    return re.sub(r"[^a-z0-9]", "", _ENDINGS.sub("", last).casefold()) or name


def in_both(
    s: Session, first: str, second: str, may_see: Callable[[str, str, str], bool] | None = None
) -> list[tuple[str, str, str, int]]:
    """The signals with the same name in both recordings, however it is written: both IDs, the names
    with their groups, and the samples of the one that has fewer. Of several with one name in a
    recording, the one with the most samples."""
    rows = s.execute(
        select(
            Signal.id, Signal.name, Signal.origin, ChannelGroup.name, ChannelGroup.source,
            ChannelGroup.measurement_id, ChannelGroup.sample_count,
        )
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id.in_([first, second]), ChannelGroup.sample_count > 0,
            ChannelGroup.kind != "computed", Signal.kind == "numeric",
        )
        .order_by(ChannelGroup.sample_count, Signal.id)
    ).all()  # fmt: skip
    files: tuple[dict, dict] = ({}, {})
    for i, name, origin, group, source, file, samples in rows:
        if may_see is None or may_see(group, source, origin):
            files[file == second][plain_name(name)] = i, f"{name} {group}", samples
    here, there = files
    return [
        (here[k][0], there[k][0], f"{here[k][1]} {there[k][1]}", min(here[k][2], there[k][2]))
        for k in sorted(here.keys() & there.keys())
    ]


def pairs_of(
    s: Session, m: Measurement, other: Measurement, drawn: list[tuple[Signal, Signal]]
) -> list[tuple[Signal, Signal]]:
    """Those that the user has drawn together come first, because they can have different names."""
    known = {x.id for pair in drawn for x in pair}
    rest = [
        x for x in in_both(s, m.id, other.id)
        if x[0] not in known and x[1] not in known and not _USELESS.search(x[2])
    ]  # fmt: skip
    rest.sort(key=lambda x: (not _MOTION.search(x[2]), -x[3]))
    rest = rest[: max(MOST_PAIRS - len(drawn), 0)]
    ids = [i for x in rest for i in x[:2]]
    rows = select(Signal).where(Signal.id.in_(ids)).options(joinedload(Signal.group))
    found = {x.id: x for x in s.scalars(rows)}
    return drawn[:MOST_PAIRS] + [(found[a], found[b]) for a, b, *_ in rest]


def find(storage: LocalStorage, pairs: list[tuple[Signal, Signal]]) -> dict:
    """`pairs` are ready to be read."""
    plain = [x for x in pairs if not (x[0].value_table or x[1].value_table)]
    left, used = MOST_SAMPLES, []
    for pair in plain or pairs:  # states can be counted differently in both files
        paths = [storage.processed_dir(x.group.measurement_id) / x.file for x in pair]
        left -= sum(pq.read_metadata(p).num_rows for p in paths)
        if left < 0:
            break
        used.append((pair, paths))
    if not used:
        raise ServiceError(409, "The signals have too many samples to compare them.")
    read = [
        tuple(read_series(p, x.column) for x, p in zip(pair, paths, strict=True))
        for pair, paths in used
    ]
    try:
        found = alignment.align(read)
    except alignment.NothingFits as e:
        raise ServiceError(
            409,
            f"{e} Draw a signal of each file that show the same in one lane and try again, or move "
            "the recording by hand.",
        ) from e
    fits = sorted(
        ((fit, *(x.name for x in pair)) for (pair, _), fit in zip(used, found.fits, strict=True)
         if fit >= alignment.FITS),
        reverse=True,
    )  # fmt: skip
    return {
        "status": "ready",
        "offset_ns": found.offset_ns,
        "signals": [{"a": a, "b": b, "fit": round(fit, 4)} for fit, a, b in fits],
    }


def begin(s: Session, storage: LocalStorage, m: Measurement) -> int | None:
    """When the first sample of a recording is, in its own time, which does not have to start at 0.
    None while a file has to be read for it."""
    frames = storage.frames_path(m.id)
    there = [series.extent(frames)] if m.frame_count and frames.exists() else []
    rows = (
        select(Signal)
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id == m.id, ChannelGroup.sample_count > 0,
            ChannelGroup.kind == "native", Signal.kind != "unsupported",
        )
        .options(joinedload(Signal.group))
        .order_by(ChannelGroup.sample_count.desc(), Signal.id)
    )  # fmt: skip
    # The largest group is written all the time, others perhaps only when something happens.
    first = s.scalars(rows.limit(1)).first()
    if first is None:  # a bus log
        return next((x[0] for x in there if x), 0)
    if first.file is None:
        conversion.request(s, [first])
        if conversion.state_of(first) == "pending":
            return None
    files = s.scalars(
        select(Signal.file)
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id == m.id, ChannelGroup.kind == "native",
            Signal.file.is_not(None),
        )
        .distinct()
    )  # fmt: skip
    found = [*there, *(series.extent(Path(storage.processed_dir(m.id)) / x) for x in files)]
    return min((x[0] for x in found if x), default=0)
