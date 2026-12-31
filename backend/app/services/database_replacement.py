"""Another version of a DBC or ARXML file instead of the one that is attached.

Detaching and attaching would make new signals, so the graph, the computed signals and the events
would lose theirs. Here, messages and signals with the same names stay what they are, and only their
values are read again.
"""

from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.decoders import containers
from app.domain.models import (
    BusDatabase,
    ChannelGroup,
    DatabaseAttachment,
    GroupState,
    Measurement,
    Signal,
)
from app.services import computed, databases
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

DESCRIBED = ("source_index", "unit", "comment", "discrete", "value_table")


def replace(
    s: Session,
    m: Measurement,
    a: DatabaseAttachment,
    database: BusDatabase,
    cluster: str,
    storage: LocalStorage,
) -> set[Path]:
    """The caller commits it, and then deletes these files."""
    # A request that wants to queue one of these groups waits until this is done.
    of_file = ChannelGroup.attachment_id == a.id
    s.execute(update(ChannelGroup).where(of_file).values(state=ChannelGroup.state))
    busy = select(ChannelGroup.id).where(
        ChannelGroup.measurement_id == m.id, ChannelGroup.state == GroupState.QUEUED
    )
    if s.scalar(busy.limit(1)):  # it would write values of the file from before
        raise ServiceError(409, "Signals are being read at the moment. Try again when it is done.")
    is_taken = _taken_by_others(s, a, storage)
    old = s.scalars(
        select(ChannelGroup)
        .where(of_file)
        .options(selectinload(ChannelGroup.signals))
        .execution_options(populate_existing=True)
    ).all()
    before = {x.id for group in old for x in group.signals}
    folder = storage.processed_dir(m.id)
    files = {folder / x.file for group in old for x in group.signals if x.file}

    # What somebody has chosen by hand for a file that does not say it stays.
    a.j1939 = database.has_j1939 or (a.j1939 and not a.database.has_j1939)
    a.database, a.cluster, a.same_as = database, cluster, None
    s.flush()
    new = databases.groups_for(s, a, is_taken, storage)
    left = list(old)
    # By the identifier, and then by the name, because a message can get another identifier.
    pairs = _pair(left, new, lambda g: g.message_id and (g.message_id, g.source_address))
    pairs += _pair(left, [g for g in new if all(g is not x for _, x in pairs)], lambda g: g.name)
    for group, now in pairs:
        _change(group, now)
    kept = [now for _, now in pairs]
    s.add_all(g for g in new if all(g is not x for x in kept))
    for group in left:
        s.delete(group)
    computed.forget_users(s, m.id, before, storage)
    s.flush()
    return files


def _taken_by_others(
    s: Session, a: DatabaseAttachment, storage: LocalStorage
) -> Callable[[int, bool], bool]:
    """Whether another file has the signals of an identifier. It can know a message without having
    its signals, because the one that is replaced had them."""
    others = s.scalars(
        select(DatabaseAttachment).where(
            DatabaseAttachment.measurement_id == a.measurement_id,
            DatabaseAttachment.can_channel == a.can_channel,
            DatabaseAttachment.id != a.id,
        )
    ).all()
    known = []
    for x in others:
        rows = select(ChannelGroup.message_id).where(ChannelGroup.attachment_id == x.id)
        is_before = (x.created_at, x.id) < (a.created_at, a.id)
        known.append((databases.matcher_of(x, storage), set(s.scalars(rows)), is_before))

    def is_taken(can_id: int, extended: bool) -> bool:
        for matcher, has, is_before in known:
            if match := matcher.find(can_id, extended):
                # The signals of a container are in groups of its PDUs.
                if match.message.frame_id in has or (is_before and containers.of(match.message)):
                    return True
        return False

    return is_taken


def _pair(
    left: list[ChannelGroup], new: list[ChannelGroup], key
) -> list[tuple[ChannelGroup, ChannelGroup]]:
    """Takes those that belong together out of `left`."""
    known = {key(g): g for g in left if key(g)}
    pairs = [(known.pop(key(g)), g) for g in new if key(g) in known]
    left[:] = [g for g in left if all(g is not x for x, _ in pairs)]
    return pairs


def _change(group: ChannelGroup, now: ChannelGroup) -> None:
    before = {x.name: x for x in group.signals}
    signals = []
    for new in now.signals:
        signal = before.get(new.name) or Signal(name=new.name)
        for name in DESCRIBED:
            setattr(signal, name, getattr(new, name))
        signal.kind, signal.file, signal.column = "numeric", None, None
        signals.append(signal)
    group.signals = signals
    for name in ("name", "source", "sample_count", "message_id", "source_address"):
        setattr(group, name, getattr(now, name))
    group.state, group.error = GroupState.PENDING, None
