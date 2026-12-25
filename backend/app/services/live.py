"""Live sessions: several people look at one recording together.

One browser window has control, and the server passes on what it shows. The others ask for it
twice a second. All of that is in the database, because the API runs in several processes, and
because every request then checks again whether the person can still open the recording.

A session has ended when nobody has asked for a while. Its row is only removed by the cleanup:
somebody could join at the very moment in which the last person leaves.
"""

import hashlib
import time
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.domain.models import (
    Bookmark,
    ChannelGroup,
    DatabaseAttachment,
    LivePerson,
    LiveSession,
    Measurement,
    NamesAttachment,
    Signal,
    User,
    utcnow,
)
from app.services.errors import ServiceError

# Browsers let a hidden tab ask only once a minute.
GONE_AFTER = timedelta(seconds=90)
SEEN_EVERY = timedelta(seconds=5)  # otherwise every question would write to the database
MOST_PEOPLE = 50


def _present():
    return LivePerson.seen_at > utcnow() - GONE_AFTER


def people(s: Session, measurement_id: str) -> list[LivePerson]:
    return list(
        s.scalars(
            select(LivePerson)
            .where(LivePerson.measurement_id == measurement_id, _present())
            .options(joinedload(LivePerson.user))
            .order_by(LivePerson.joined_at, LivePerson.client)
        )
    )


def names(s: Session) -> dict[str, list[str]]:
    """Who is in a live session, by recording. The caller only shows them for recordings that
    the user can open."""
    found: dict[str, list[str]] = {}
    rows = s.execute(
        select(LivePerson.measurement_id, User.display_name)
        .join(LivePerson.user)
        .where(_present())
        .group_by(LivePerson.measurement_id, User.id, User.display_name)
        .order_by(func.min(LivePerson.joined_at))
    )
    for measurement_id, name in rows:
        found.setdefault(measurement_id, []).append(name)
    return found


def _next_seq() -> int:
    # Also different from those of an earlier session, which a browser can still remember
    return time.time_ns() // 1000


def join(s: Session, m: Measurement, user: User, client: str, state: dict) -> LiveSession:
    """Takes part, or starts a session with what this window shows."""
    measurement_id = m.id
    live = s.get(LiveSession, measurement_id)
    if live is None:
        live = LiveSession(
            measurement_id=measurement_id, leader=client, seq=_next_seq(), state=state
        )
        s.add(live)
        try:
            s.flush()
        except IntegrityError:
            s.rollback()  # somebody else has started it at the same moment
            live = s.get_one(LiveSession, measurement_id)
    present = people(s, measurement_id)
    if not present and live.leader != client:  # it has ended, and this is a new one
        live.leader, live.seq, live.state = client, _next_seq(), state
        live.started_at = utcnow()
    if len(present) >= MOST_PEOPLE and client not in {x.client for x in present}:
        raise ServiceError(409, f"{MOST_PEOPLE} people can take part in a live session.")
    s.execute(
        delete(LivePerson).where(LivePerson.measurement_id == measurement_id, ~_present()),
        execution_options={"synchronize_session": False},
    )
    _person(s, live, user, client)
    return live


def _person(s: Session, live: LiveSession, user: User, client: str) -> LivePerson:
    """The window. It is added again when it was away for a while, as after a PC has slept."""
    person = s.get(LivePerson, (live.measurement_id, client), populate_existing=True)
    if person is None:
        person = LivePerson(
            measurement_id=live.measurement_id, client=client, user_id=user.id, following=True
        )
        s.add(person)
        s.flush()
    elif person.user_id != user.id:
        raise ServiceError(403, "This window belongs to another person.")
    return person


def find(s: Session, measurement_id: str) -> LiveSession:
    live = s.get(LiveSession, measurement_id)
    if live is None:
        raise ServiceError(404, "The live session has ended.")
    return live


def note(
    s: Session,
    live: LiveSession,
    user: User,
    client: str,
    state: dict | None,
    following: bool,
    pointer: dict | None,
    mark: dict | None,
) -> None:
    """What a window says about itself. Its state only counts when it has control."""
    person, now = _person(s, live, user, client), utcnow()
    seen = (following, pointer, mark)
    if (person.following, person.pointer, person.mark) != seen or (
        person.seen_at < now - SEEN_EVERY
    ):
        (person.following, person.pointer, person.mark), person.seen_at = seen, now
    if state is not None:
        # In one step, because somebody else can take control at the same moment.
        s.execute(
            update(LiveSession)
            .where(LiveSession.measurement_id == live.measurement_id, LiveSession.leader == client)
            .values(state=state, seq=_next_seq()),
            execution_options={"synchronize_session": False},
        )
        s.refresh(live)


def lead(s: Session, live: LiveSession, user: User, client: str, state: dict) -> None:
    """Everybody in the session can take control. The others see what this window shows."""
    _person(s, live, user, client).following = True
    live.leader, live.state, live.seq = client, state, _next_seq()


def leave(s: Session, measurement_id: str, user: User, client: str) -> None:
    s.execute(
        delete(LivePerson).where(
            LivePerson.measurement_id == measurement_id,
            LivePerson.client == client,
            LivePerson.user_id == user.id,
        )
    )


def forget_ended(s: Session) -> None:
    here = select(LivePerson.measurement_id).where(_present())
    s.execute(
        delete(LiveSession).where(LiveSession.measurement_id.not_in(here)),
        execution_options={"synchronize_session": False},
    )


def bookmarks_stamp(s: Session, measurement_id: str) -> str:
    """Another text when a bookmark was added, changed or deleted."""
    count, last = s.execute(
        select(func.count(), func.max(Bookmark.updated_at)).where(
            Bookmark.measurement_id == measurement_id
        )
    ).one()
    return f"{count} {last}"


def signals_stamp(s: Session, measurement_id: str) -> str:
    """Another text when a DBC or ARXML file, one with names for the diagnostics, a signal of
    a DID, or a computed signal, has come, changed or gone."""
    files = s.scalars(
        select(DatabaseAttachment.id)
        .where(DatabaseAttachment.measurement_id == measurement_id)
        .order_by(DatabaseAttachment.id)
    ).all()
    names = s.execute(
        select(NamesAttachment.file_id, NamesAttachment.choices)
        .where(NamesAttachment.measurement_id == measurement_id)
        .order_by(NamesAttachment.file_id)
    ).all()
    computed = s.execute(
        select(Signal.id, Signal.name, Signal.unit, Signal.formula, Signal.inputs)
        .join(ChannelGroup)
        .where(ChannelGroup.measurement_id == measurement_id, ChannelGroup.kind == "computed")
        .order_by(Signal.id)
    ).all()
    of_dids = s.execute(
        select(ChannelGroup.id, ChannelGroup.fingerprint)
        .where(ChannelGroup.measurement_id == measurement_id, ChannelGroup.kind == "uds")
        .order_by(ChannelGroup.id)
    ).all()
    text = repr((files, *([tuple(x) for x in rows] for rows in (names, computed, of_dids))))
    return hashlib.sha256(text.encode()).hexdigest()[:16]
