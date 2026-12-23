"""DBC files: storing them, and attaching them to a CAN channel of a recording."""

import hashlib
import logging
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.decoders.dbc import MessageMatcher, is_j1939, load_dbc, parse_dbc
from app.domain.models import (
    BusDatabase,
    ChannelGroup,
    DatabaseAttachment,
    DatabaseChoice,
    FrameIdSummary,
    Measurement,
    Signal,
    utcnow,
)
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

RECORDINGS_KEPT = 30  # whose DBC files are remembered, for each workspace
MOST_TRIED = 5  # different choices for one channel. Reading a large DBC takes seconds


def save_database(
    s: Session, workspace_id: str | None, filename: str, content: bytes, storage: LocalStorage
) -> BusDatabase:
    checksum = hashlib.sha256(content).hexdigest()
    existing = s.scalar(
        select(BusDatabase).where(
            BusDatabase.checksum == checksum, BusDatabase.workspace_id == workspace_id
        )
    )
    if existing:
        return existing
    db = parse_dbc(content)
    row = BusDatabase(
        workspace_id=workspace_id,
        filename=filename,
        checksum=checksum,
        message_count=len(db.messages),
        has_j1939=is_j1939(db),
    )
    s.add(row)
    s.flush()
    storage.database_path(row.id).write_bytes(content)
    return row


def attach(
    s: Session,
    measurement: Measurement,
    database: BusDatabase,
    can_channel: int,
    use_j1939: bool,
    storage: LocalStorage,
    same_as: str | None = None,
) -> DatabaseAttachment:
    """Create one signal group per recorded message. Nothing is decoded yet."""
    earlier = s.scalars(
        select(DatabaseAttachment)
        .where(
            DatabaseAttachment.measurement_id == measurement.id,
            DatabaseAttachment.can_channel == can_channel,
        )
        .order_by(DatabaseAttachment.created_at)
    ).all()
    earlier_matchers = [
        MessageMatcher(a.id, load_dbc(storage.database_path(a.database_id)), a.j1939)
        for a in earlier
    ]
    attachment = DatabaseAttachment(
        measurement_id=measurement.id,
        database=database,
        can_channel=can_channel,
        j1939=use_j1939,
        same_as=same_as,
    )
    s.add(attachment)
    s.flush()
    db = load_dbc(storage.database_path(database.id))
    matcher = MessageMatcher(attachment.id, db, use_j1939)

    counts: dict[tuple[int, int | None], int] = defaultdict(int)
    messages, conflicts = {}, set()
    rows = s.scalars(
        select(FrameIdSummary).where(
            FrameIdSummary.measurement_id == measurement.id,
            FrameIdSummary.can_channel == can_channel,
        )
    )
    for row in rows:
        match = matcher.find(row.can_id, row.extended)
        if not match:
            continue
        if any(m.find(row.can_id, row.extended) for m in earlier_matchers):
            conflicts.add(match.message.name)
            continue
        counts[match.message.frame_id, match.source_address] += row.frame_count
        messages[match.message.frame_id] = match.message

    for (message_id, source_address), n in counts.items():
        message = messages[message_id]
        name = message.name
        if source_address is not None:
            name += f" (SA 0x{source_address:02X})"
        group = ChannelGroup(
            measurement_id=measurement.id,
            kind="decoded",
            name=name,
            source=f"CAN {can_channel}",
            sample_count=n,
            attachment_id=attachment.id,
            message_id=message_id,
            source_address=source_address,
        )
        group.signals = [
            Signal(
                source_index=i,
                name=x.name,
                unit=x.unit or "",
                comment=x.comment or "",
                discrete=bool(x.choices) or x.length == 1,
                value_table={str(k): str(v) for k, v in x.choices.items()} if x.choices else None,
            )
            for i, x in enumerate(message.signals)
        ]
        s.add(group)

    attachment.matched_messages = len(messages)
    if conflicts:
        names = ", ".join(sorted(conflicts)[:5]) + (" …" if len(conflicts) > 5 else "")
        attachment.warnings = [
            f"{len(conflicts)} messages are already defined by a DBC attached earlier, "
            f"which is used instead: {names}"
        ]
    return attachment


def remember(s: Session, m: Measurement) -> None:
    """Keep what the user has attached to this recording, for later ones."""
    m.auto_dbc = False
    s.execute(
        delete(DatabaseChoice).where(
            DatabaseChoice.recording_id == m.id,
            # A recording can be moved. The workspace where it was before still remembers it.
            DatabaseChoice.workspace_id == m.workspace_id,
        )
    )
    now = utcnow()
    attachments = s.scalars(
        select(DatabaseAttachment)
        .where(DatabaseAttachment.measurement_id == m.id)
        .order_by(DatabaseAttachment.created_at)
    )
    s.add_all(
        DatabaseChoice(
            workspace_id=m.workspace_id,
            recording_id=m.id,
            recording=m.filename,
            database_id=a.database_id,
            can_channel=a.can_channel,
            j1939=a.j1939,
            matched_messages=a.matched_messages,
            used_at=now + timedelta(microseconds=i),  # keeps the order
        )
        for i, a in enumerate(attachments)
    )
    s.flush()
    old = list(_choices(s, m.workspace_id))[RECORDINGS_KEPT:]
    s.execute(
        delete(DatabaseChoice).where(
            DatabaseChoice.recording_id.in_(old), DatabaseChoice.workspace_id == m.workspace_id
        )
    )


def forget(s: Session, m: Measurement, a: DatabaseAttachment) -> None:
    """The user has removed it, so no other recording gets it by itself either."""
    s.execute(
        delete(DatabaseChoice).where(
            DatabaseChoice.workspace_id == m.workspace_id,
            DatabaseChoice.database_id == a.database_id,
            DatabaseChoice.can_channel == a.can_channel,
        )
    )


def _choices(s: Session, workspace_id: str | None) -> dict[str, list[DatabaseChoice]]:
    """By recording, the one that was changed last comes first."""
    rows = s.scalars(
        select(DatabaseChoice)
        .where(DatabaseChoice.workspace_id == workspace_id)
        .order_by(DatabaseChoice.used_at.desc())
    )
    found: dict[str, list[DatabaseChoice]] = {}
    for row in rows:
        found.setdefault(row.recording_id, []).insert(0, row)
    return found


def attach_known(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """Attach the DBC files that the user had on the same channels in an earlier recording.

    Nothing happens when the user has already chosen, or when nothing fits. Then it is tried
    again at the next opening. A recording can be used without a DBC, so a problem here must
    not stop anything.
    """
    if not m.auto_dbc or not m.frame_count:
        return
    try:
        if not (found := _find_known(s, m, storage)):
            return
        with s.begin_nested():
            # Two requests can come here at the same time. Only one of them may go on.
            claimed = s.execute(
                update(Measurement)
                .where(Measurement.id == m.id, Measurement.auto_dbc)
                .values(auto_dbc=False)
            )
            if claimed.rowcount:
                for c in found:
                    database = s.get_one(BusDatabase, c.database_id)
                    attach(s, m, database, c.can_channel, c.j1939, storage, same_as=c.recording)
    except Exception:
        log.exception("No DBC could be attached to %s by itself", m.id)


def _find_known(s: Session, m: Measurement, storage: LocalStorage) -> list[DatabaseChoice]:
    """For each channel, those of the last recording whose DBC files fit."""
    recordings = _choices(s, m.workspace_id).values()
    if not recordings:
        return []
    identifiers: dict[int, list[tuple[int, bool]]] = defaultdict(list)
    for row in s.scalars(select(FrameIdSummary).where(FrameIdSummary.measurement_id == m.id)):
        identifiers[row.can_channel].append((row.can_id, row.extended))

    found: list[DatabaseChoice] = []
    for channel, ids in sorted(identifiers.items()):
        tried = set()
        for choices in recordings:
            mine = [c for c in choices if c.can_channel == channel]
            key = tuple((c.database_id, c.j1939) for c in mine)
            if not mine or key in tried:
                continue
            if len(tried) == MOST_TRIED:
                break
            tried.add(key)
            if fitting := [c for c in mine if _fits(c, ids, storage)]:
                found += fitting
                break
    return found


def _fits(c: DatabaseChoice, ids: list[tuple[int, bool]], storage: LocalStorage) -> bool:
    """Another car can use some of the same identifiers, so one common message is not enough.

    The DBC must know half as many messages as in the earlier recording. In a short recording
    with fewer messages, half of all identifiers on the channel are enough too.
    """
    db = load_dbc(storage.database_path(c.database_id))
    matcher = MessageMatcher(c.id, db, c.j1939)
    known = [match.message.frame_id for x in ids if (match := matcher.find(*x))]
    return bool(known) and (2 * len(set(known)) >= c.matched_messages or 2 * len(known) >= len(ids))


def take_along(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """The recording was moved to another workspace. Its DBC files are copied there."""
    attachments = s.scalars(
        select(DatabaseAttachment).where(DatabaseAttachment.measurement_id == m.id)
    ).all()
    for a in attachments:
        content = storage.database_path(a.database_id).read_bytes()
        a.database = save_database(s, m.workspace_id, a.database.filename, content, storage)
    s.flush()
    if attachments:
        remember(s, m)
