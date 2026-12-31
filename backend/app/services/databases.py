"""DBC, ARXML, KCD and SYM files: storing them, and attaching them to a channel of a recording."""

import hashlib
import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import timedelta

from cantools.database.can import Message
from cantools.database.can import Signal as CanSignal
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.decoders import containers
from app.decoders.dbc import Cluster, MessageMatcher, is_j1939, load, parse
from app.domain import buses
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
from app.query import pdus
from app.services import database_index
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

EXTENSIONS = (".dbc", ".arxml", ".kcd", ".sym")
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
    clusters = parse(content)
    row = BusDatabase(
        workspace_id=workspace_id,
        filename=filename,
        checksum=checksum,
        message_count=sum(len(c.messages) for c in clusters),
        has_j1939=any(map(is_j1939, clusters)),
        clusters=[
            {"name": c.name[:255], "bus": c.bus, "messages": len(c.messages)}
            for c in clusters
            if c.name
        ],
    )
    s.add(row)
    s.flush()
    storage.database_path(row.id).write_bytes(content)
    database_index.keep(clusters, storage.database_index_path(row.id))
    return row


Identifiers = list[tuple[int, bool]]


def matcher_of(a: DatabaseAttachment | DatabaseChoice, storage: LocalStorage) -> MessageMatcher:
    clusters = load(storage.database_path(a.database_id))
    name = a.cluster
    db = next((c for c in clusters if c.name[:255] == name), None)
    return MessageMatcher(a.id, db or Cluster(name, buses.CAN, []), a.j1939)


def clusters_of(database: BusDatabase, storage: LocalStorage) -> list[Cluster]:
    return load(storage.database_path(database.id))


def cluster_of(database: BusDatabase, name: str, storage: LocalStorage) -> Cluster:
    """One bus of a file. That of a DBC file has no name."""
    for c in clusters_of(database, storage):
        if c.name[:255] == name:
            return c
    raise ServiceError(404, f"{database.filename} has no bus “{name}”.")


def choose_cluster(
    s: Session,
    measurement: Measurement,
    database: BusDatabase,
    channel: int,
    wanted: str | None,
    storage: LocalStorage,
) -> str:
    """The bus of an ARXML file for this channel: the one that knows most of its identifiers."""
    bus = buses.bus_of(channel)
    if bus == buses.ETHERNET:
        pdus = buses.channel_name(buses.channel_number(buses.PDU, channel % buses.STEP))
        raise ServiceError(
            409, f"Signals of Ethernet are in its PDUs. Choose the channel “{pdus}” instead."
        )
    found = [c for c in load(storage.database_path(database.id)) if c.bus == bus]
    if wanted is not None:
        found = [c for c in found if c.name[:255] == wanted]
    if not found:
        name = buses.NAMES[bus]
        raise ServiceError(409, f"{database.filename} describes no {name} bus for this channel.")
    if len(found) == 1:
        return found[0].name[:255]
    rows = s.execute(
        select(FrameIdSummary.can_id, FrameIdSummary.extended).where(
            FrameIdSummary.measurement_id == measurement.id, FrameIdSummary.can_channel == channel
        )
    ).all()

    def known(c: Cluster) -> int:
        matcher = MessageMatcher("", c, False)
        return sum(matcher.find(*row) is not None for row in rows)

    return max(found, key=known).name[:255]


def attach(
    s: Session,
    measurement: Measurement,
    database: BusDatabase,
    can_channel: int,
    use_j1939: bool,
    storage: LocalStorage,
    same_as: str | None = None,
    cluster: str = "",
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
    earlier_matchers = [matcher_of(a, storage) for a in earlier]
    attachment = DatabaseAttachment(
        measurement_id=measurement.id,
        database=database,
        can_channel=can_channel,
        j1939=use_j1939,
        same_as=same_as,
        cluster=cluster,
    )
    s.add(attachment)
    s.flush()

    def is_taken(can_id: int, extended: bool) -> bool:
        return any(m.find(can_id, extended) for m in earlier_matchers)

    s.add_all(groups_for(s, attachment, is_taken, storage))
    return attachment


def groups_for(
    s: Session,
    attachment: DatabaseAttachment,
    is_taken: Callable[[int, bool], bool],
    storage: LocalStorage,
) -> list[ChannelGroup]:
    """One group with its signals per recorded message of this file, except for the identifiers
    that another file has. They are not in the session yet. It also counts them, and writes the
    warnings."""
    measurement_id, can_channel = attachment.measurement_id, attachment.can_channel
    result = []
    matcher = matcher_of(attachment, storage)

    counts: dict[tuple[int, int | None], int] = defaultdict(int)
    messages, conflicts = {}, set()
    with_pdus: dict[int, Message] = {}  # by packed identifier
    rows = s.scalars(
        select(FrameIdSummary).where(
            FrameIdSummary.measurement_id == measurement_id,
            FrameIdSummary.can_channel == can_channel,
        )
    )
    for row in rows:
        match = matcher.find(row.can_id, row.extended)
        if not match:
            continue
        if is_taken(row.can_id, row.extended):
            conflicts.add(match.message.name)
            continue
        counts[match.message.frame_id, match.source_address] += row.frame_count
        messages[match.message.frame_id] = match.message
        if containers.of(match.message):
            with_pdus[buses.pack(can_channel, row.can_id, int(row.extended))] = match.message

    for (message_id, source_address), n in counts.items():
        message = messages[message_id]
        if containers.of(message) and not message.signals:
            continue  # its PDUs have the signals
        name = message.name
        if source_address is not None:
            name += f" (SA 0x{source_address:02X})"
        group = ChannelGroup(
            measurement_id=measurement_id,
            kind="decoded",
            name=name,
            source=buses.channel_name(can_channel),
            sample_count=n,
            attachment_id=attachment.id,
            message_id=message_id,
            source_address=source_address,
        )
        group.signals = _signals(message)
        result.append(group)

    # A PDU can be in several containers, and is one group for all of them. It has no message ID.
    path = storage.frames_path(measurement_id)
    found = pdus.contents(path, with_pdus) if with_pdus else pdus.Contents()
    for name, n in sorted(found.counts.items()):
        group = ChannelGroup(
            measurement_id=measurement_id,
            kind="decoded",
            name=name,
            source=f"{buses.channel_name(can_channel)} container",
            sample_count=n,
            attachment_id=attachment.id,
        )
        group.signals = _signals(found.messages[name])
        result.append(group)

    attachment.matched_messages = len(messages)
    attachment.warnings = []
    if conflicts:
        names = ", ".join(sorted(conflicts)[:5]) + (" …" if len(conflicts) > 5 else "")
        attachment.warnings = [
            f"{len(conflicts)} messages are already defined by a file attached earlier, "
            f"which is used instead: {names}"
        ]
    attachment.warnings = [*attachment.warnings, *_not_decoded(found, matcher)]
    return result


def _signals(message: Message) -> list[Signal]:
    return [
        Signal(
            source_index=i,
            name=x.name,
            unit=x.unit or "",
            comment=x.comment or "",
            discrete=bool(x.choices) or x.length == 1,
            value_table={_drawn(k, x): str(v) for k, v in x.choices.items()} if x.choices else None,
        )
        for i, x in enumerate(message.signals)
    ]


def _drawn(raw: int, x: CanSignal) -> str:
    """The number that is drawn. In the file the texts belong to the number on the bus."""
    value = raw * float(x.scale) + float(x.offset)
    return str(int(value)) if value.is_integer() else repr(value)


def _not_decoded(found: pdus.Contents, matcher: MessageMatcher) -> list[str]:
    """What the user would look for in vain."""
    result = []
    if found.unknown:
        names = [f"0x{x:X} in {frame}" for (x, frame), _ in found.unknown.most_common(5)]
        more = " …" if len(found.unknown) > 5 else ""
        result.append(
            "Some PDUs in containers are not described in this file, or not in a way that can be "
            f"read: {', '.join(names)}{more}"
        )
    if matcher.unread:
        result.append(f"{matcher.unread} frames of this file could not be read.")
    return result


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
            cluster=a.cluster,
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
                    attach(s, m, database, c.can_channel, c.j1939, storage, c.recording, c.cluster)
    except Exception:
        log.exception("No DBC could be attached to %s by itself", m.id)


def _find_known(s: Session, m: Measurement, storage: LocalStorage) -> list[DatabaseChoice]:
    """For each channel, those of the last recording whose DBC files fit."""
    recordings = _choices(s, m.workspace_id).values()
    if not recordings:
        return []
    identifiers: dict[int, Identifiers] = defaultdict(list)
    for row in s.scalars(select(FrameIdSummary).where(FrameIdSummary.measurement_id == m.id)):
        identifiers[row.can_channel].append((row.can_id, row.extended))

    found: list[DatabaseChoice] = []
    for channel, ids in sorted(identifiers.items()):
        tried = set()
        for choices in recordings:
            mine = [c for c in choices if c.can_channel == channel]
            key = tuple((c.database_id, c.j1939, c.cluster) for c in mine)
            if not mine or key in tried:
                continue
            if len(tried) == MOST_TRIED:
                break
            tried.add(key)
            if fitting := [c for c in mine if _fits(c, ids, storage)]:
                found += fitting
                break
    return found


def _fits(c: DatabaseChoice, ids: Identifiers, storage: LocalStorage) -> bool:
    """Another car can use some of the same identifiers, so one common message is not enough.

    The DBC must know half as many messages as in the earlier recording. In a short recording
    with fewer messages, half of all identifiers on the channel are enough too.
    """
    matcher = matcher_of(c, storage)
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
