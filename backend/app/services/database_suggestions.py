"""Which files of the library fit which channel of a recording.

Only what was sent counts: a file fits a channel when it knows its identifiers. Between two files
that know the same ones, for example two versions, the lengths and cycle times of the frames can
decide, then what this recording already has on another channel, then what people have used before,
and then the newer file.
"""

import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders.arxml import Cluster
from app.decoders.dbc import Match, MessageMatcher
from app.domain import buses
from app.domain.models import (
    BusDatabase,
    DatabaseAttachment,
    DatabaseChoice,
    FrameIdSummary,
    Measurement,
)
from app.services import database_fit, database_index
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

# A short identifier can be in the file of any car by chance. One with 29 bits hardly ever is.
LEAST = 3
SAME_FILE = 0.8  # share of the identifiers that another version of a file knows too
VERSION_WORDS = {"v", "ver", "version", "r", "rev", "revision", "final", "new", "copy"}
LONGEST = 5.0  # seconds to read files that have no index yet. The caller asks again for the others
MOST_MEASURED = 100  # identifiers of one channel whose frames are looked at

Key = tuple[int, bool]
Which = tuple[str, str]  # the file, and the name of its bus


@dataclass
class Fit:
    """One bus of a file on one channel"""

    database: BusDatabase
    cluster: Cluster
    channel: int
    found: dict[Key, Match]
    wrong: int = 0  # messages with another length or cycle time, where the files differ

    @property
    def which(self) -> Which:
        return self.database.id, self.cluster.name[:255]

    @property
    def known(self) -> int:
        return len(self.found)


@dataclass
class _Recording:
    m: Measurement
    rows: dict[int, list[FrameIdSummary]] = field(default_factory=lambda: defaultdict(list))
    attached: dict[int, list[DatabaseAttachment]] = field(default_factory=lambda: defaultdict(list))


def suggest(s: Session, m: Measurement, storage: LocalStorage, only: list[str]) -> dict:
    """`only`: files that somebody wants to attach now. Each one goes where it fits best, and it
    needs no more than one common identifier. Otherwise the whole library is looked at."""
    recording = _Recording(m)
    for row in s.scalars(select(FrameIdSummary).where(FrameIdSummary.measurement_id == m.id)):
        if buses.bus_of(row.can_channel) != buses.ETHERNET:  # its PDUs have their own channel
            recording.rows[row.can_channel].append(row)
    for a in s.scalars(select(DatabaseAttachment).where(DatabaseAttachment.measurement_id == m.id)):
        recording.attached[a.can_channel].append(a)

    query = select(BusDatabase).where(BusDatabase.workspace_id == m.workspace_id)
    if only:
        query = query.where(BusDatabase.id.in_(only))
    databases = s.scalars(query.order_by(BusDatabase.created_at.desc(), BusDatabase.id)).all()
    known, complete = _read(databases, storage)
    fits = [
        fit
        for database, clusters in known
        for cluster in clusters
        for channel, rows in sorted(recording.rows.items())
        if cluster.bus == buses.bus_of(channel)
        and (fit := _fit(database, cluster, channel, rows)).known
    ]
    before = _used_before(s, m)
    better = []
    if only:
        chosen = _for_files(fits, recording)
    else:
        chosen = _for_channels(fits, recording, before, storage)
        added = [f for f, _ in chosen]
        others = [f for f in fits if all(f is not x for x in added)]
        better = _replacements(others, recording, storage)
    return {
        "complete": complete,
        "fits": [
            {
                "database_id": f.database.id,
                "cluster": f.which[1],
                "channel": f.channel,
                "known": f.known,
                "identifiers": len(recording.rows[f.channel]),
            }
            for f in fits
        ],
        "suggested": [
            {
                "database_id": f.database.id,
                "cluster": f.which[1],
                "filename": f.database.filename,
                "channel": f.channel,
                "channel_name": buses.channel_name(f.channel),
                "known": f.known,
                "identifiers": len(recording.rows[f.channel]),
                "attached": _is_attached(f, recording),
                "used_in": before.get(f.which),
                "same": [
                    {
                        "database_id": x.database.id,
                        "cluster": x.which[1],
                        "filename": x.database.filename,
                    }
                    for x in same
                ],
            }
            for f, same in chosen
        ],
        "replacements": [
            {
                "attachment_id": a.id,
                "database_id": f.database.id,
                "cluster": f.which[1],
                "filename": f.database.filename,
                "created_at": f.database.created_at,
                "channel": f.channel,
                "more": more,
                "corrected": corrected,
            }
            for a, f, more, corrected in better
        ],
    }


def _read(
    databases: list[BusDatabase], storage: LocalStorage
) -> tuple[list[tuple[BusDatabase, list[Cluster]]], bool]:
    end, result, complete = time.monotonic() + LONGEST, [], True
    for x in databases:
        clusters = database_index.read(x.id, storage)
        if clusters is None:
            if time.monotonic() > end:
                complete = False
                continue
            try:
                database_index.make(x.id, storage)
                clusters = database_index.read(x.id, storage)
            except Exception:
                log.exception("The identifiers of %s could not be read", x.id)
        result.append((x, clusters or []))
    return result, complete


def _fit(database: BusDatabase, cluster: Cluster, channel: int, rows: list[FrameIdSummary]) -> Fit:
    matcher = MessageMatcher("", cluster, database.has_j1939)
    found = {}
    for x in rows:
        if match := matcher.find(x.can_id, x.extended):
            found[x.can_id, x.extended] = match
    return Fit(database, cluster, channel, found)


def _is_attached(fit: Fit, recording: _Recording) -> bool:
    return any(fit.which == (a.database_id, a.cluster) for a in recording.attached[fit.channel])


def _used_before(s: Session, m: Measurement) -> dict[Which, str]:
    """The last recording that had each file."""
    rows = s.scalars(
        select(DatabaseChoice)
        .where(DatabaseChoice.workspace_id == m.workspace_id, DatabaseChoice.recording_id != m.id)
        .order_by(DatabaseChoice.used_at)
    )
    return {(x.database_id, x.cluster): x.recording for x in rows}


def _is_enough(found: set[Key], left: int, messages: int) -> bool:
    """Of the identifiers without a file, `found` are in this one. Another car can use some of the
    same identifiers, so it must be half of them, or half of what the file has."""
    new = len(found)
    if new < LEAST and not any(extended for _, extended in found):
        return new > 0 and new == left and 2 * new >= messages
    return 2 * new >= left or 2 * new >= messages


def _for_files(fits: list[Fit], recording: _Recording) -> list[tuple[Fit, list[Fit]]]:
    """An ARXML file can describe several channels, each with another of its buses."""
    chosen: list[Fit] = []

    def share(f: Fit) -> tuple[int, float]:
        return f.known, f.known / len(recording.rows[f.channel])

    for f in sorted(fits, key=share, reverse=True):
        mine = [x for x in chosen if x.database.id == f.database.id]
        if any(f.channel == x.channel or f.which == x.which for x in mine):
            continue
        rows = recording.rows[f.channel]
        if not mine or _is_enough(set(f.found), len(rows), len(f.cluster.messages)):
            chosen.append(f)
    return [(f, []) for f in sorted(chosen, key=lambda f: (f.channel, f.database.filename))]


def _for_channels(
    fits: list[Fit], recording: _Recording, before: dict[Which, str], storage: LocalStorage
) -> list[tuple[Fit, list[Fit]]]:
    """For each channel the best file, and others for the identifiers that it does not know."""
    result = []
    used_here = {a.database_id for some in recording.attached.values() for a in some}
    for channel, rows in sorted(recording.rows.items()):
        here = [f for f in fits if f.channel == channel]
        open_yet = {(x.can_id, x.extended) for x in rows}
        for f in here:
            if _is_attached(f, recording):
                open_yet -= f.found.keys()
        candidates = [f for f in here if not _is_attached(f, recording)]
        measured = False
        while open_yet:
            likely = [
                f
                for f in candidates
                # Mostly new: another version of a file that is there already is no addition.
                if 2 * len(new := f.found.keys() & open_yet) >= f.known
                and _is_enough(new, len(open_yet), len(f.cluster.messages))
            ]
            if not likely:
                break
            if not measured and len(likely) > 1:
                counted = _count_wrong(likely, rows, recording.m, storage)
                for f, wrong in zip(likely, counted, strict=True):
                    f.wrong = wrong
                measured = True

            def points(f: Fit, left: set[Key] = open_yet) -> int:
                return len(f.found.keys() & left) - f.wrong

            most = max(map(points, likely))
            equal = [f for f in likely if points(f) == most]
            # The files are in the order of their age, and the first one is the newest.
            here_too = next((f for f in equal if f.database.id in used_here), None)
            best = here_too or next((f for f in equal if f.which in before), equal[0])
            # Who has chosen a version for this recording is not asked again for each channel.
            same = [] if here_too else [f for f in equal if f.database is not best.database]
            result.append((best, same))
            candidates.remove(best)
            open_yet -= best.found.keys()
    return result


def _replacements(
    fits: list[Fit], recording: _Recording, storage: LocalStorage
) -> list[tuple[DatabaseAttachment, Fit, int, int]]:
    """Other versions of the attached files that fit better, or that are newer and fit as well.
    With how many more identifiers they know, and how many more lengths and cycle times are right.
    """
    result = []
    for channel, attachments in recording.attached.items():
        here = [f for f in fits if f.channel == channel]
        attached = [f for f in here if _is_attached(f, recording)]
        for a in attachments:
            now = next((f for f in attached if f.which == (a.database_id, a.cluster)), None)
            if now is None:
                continue
            others = {key for f in attached if f is not now for key in f.found}
            versions = [
                f
                for f in here
                if not _is_attached(f, recording)
                and len(f.found.keys() & now.found.keys()) >= SAME_FILE * now.known
            ]
            if not versions:
                continue
            versions.sort(key=lambda f: f.database.created_at, reverse=True)
            is_wrong, *wrong = _count_wrong(
                [now, *versions], recording.rows[channel], recording.m, storage
            )
            best, most = None, 0
            for f, its_wrong in zip(versions, wrong, strict=True):
                more = len(f.found.keys() - now.found.keys() - others)
                fewer = len(now.found.keys() - f.found.keys() - others)
                right = is_wrong - its_wrong
                good, bad = more + max(right, 0), fewer + max(-right, 0)
                if good > database_fit.CLEAR * bad and good - bad > most:
                    best, most = (a, f, more, max(right, 0)), good - bad
                elif best is None and not good and not bad and _is_newer(f, now):
                    best = (a, f, 0, 0)
            if best:
                result.append(best)
    return result


def _is_newer(f: Fit, now: Fit) -> bool:
    """A file with the same name but for its number or date, that was uploaded later. The frames
    cannot tell that a factor or a name has changed."""
    if f.database.created_at <= now.database.created_at or f.which[1] != now.which[1]:
        return False
    words, numbers = _parts(f.database.filename)
    old_words, old_numbers = _parts(now.database.filename)
    return words == old_words and numbers >= old_numbers


def _parts(filename: str) -> tuple[list[str], list[int]]:
    """The words and the numbers: "Car_v2.1.dbc" has "car", and 2 and 1."""
    found = re.findall(r"[^\W\d_]+|\d+", Path(filename).stem.lower())
    words = [x for x in found if not x.isdecimal() and x not in VERSION_WORDS]
    return words, [int(x) for x in found if x.isdecimal()]


def _count_wrong(
    fits: list[Fit], rows: list[FrameIdSummary], m: Measurement, storage: LocalStorage
) -> list[int]:
    """How many messages of each file are not as in the recording, among those about which the
    files say different things."""
    result = [0] * len(fits)
    doubtful = {}
    for x in rows:
        told = [
            database_index.told(match)
            for f in fits
            if (match := f.found.get((x.can_id, x.extended)))
        ]
        if any(len({t[what] for t in told if t[what]}) > 1 for what in ("length", "cycle_ns")):
            doubtful[x.can_id, x.extended] = x
    some = sorted(doubtful.values(), key=lambda x: x.frame_count, reverse=True)[:MOST_MEASURED]
    measured = database_fit.measure(storage.frames_path(m.id), some)
    for x in some:
        length, cycle = measured.get((x.can_id, x.extended), (None, None))
        if x.frame_count < database_fit.LEAST_FRAMES:
            cycle = None
        for n, f in enumerate(fits):
            if not (match := f.found.get((x.can_id, x.extended))):
                continue
            told = database_index.told(match)
            result[n] += any(
                told[what] and now is not None and not database_fit.is_like(what, now, told)
                for what, now in (("length", length), ("cycle_ns", cycle))
            )
    return result
