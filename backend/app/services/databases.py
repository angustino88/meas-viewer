"""DBC files: storing them, and attaching them to a CAN channel of a recording."""

import hashlib
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decoders.dbc import MessageMatcher, is_j1939, load_dbc, parse_dbc
from app.domain.models import (
    BusDatabase,
    ChannelGroup,
    DatabaseAttachment,
    FrameIdSummary,
    Measurement,
    Signal,
)
from app.storage.local import LocalStorage


def save_database(
    s: Session, owner_id: str | None, filename: str, content: bytes, storage: LocalStorage
) -> BusDatabase:
    checksum = hashlib.sha256(content).hexdigest()
    existing = s.scalar(
        select(BusDatabase).where(
            BusDatabase.checksum == checksum, BusDatabase.owner_id == owner_id
        )
    )
    if existing:
        return existing
    db = parse_dbc(content)
    row = BusDatabase(
        owner_id=owner_id,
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
