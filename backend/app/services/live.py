"""Sessions: several people work on one thing together, a recording or a comparison of two
database files. What it is does not matter here, so it is only called the room.

One browser window has control, and the server passes on what it shows. The others ask for it
twice a second. All of that is in the database, because the API runs in several processes, and
because every request then checks again whether the person can still open the room.

Control goes from one to the other in order: who wants it asks, and the one who has it says yes or
no. Only when there is no answer, or nobody has it, somebody can take it.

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
    NamesAttachment,
    Signal,
    User,
    Video,
    utcnow,
)
from app.services.errors import ServiceError

# Browsers let a hidden tab ask only once a minute.
GONE_AFTER = timedelta(seconds=90)
SEEN_EVERY = timedelta(seconds=5)  # otherwise every question would write to the database
ANSWER_WITHIN = timedelta(seconds=15)  # to somebody who asks for control
MOST_PEOPLE = 50


def _present():
    return LivePerson.seen_at > utcnow() - GONE_AFTER


def people(s: Session, room: str) -> list[LivePerson]:
    return list(
        s.scalars(
            select(LivePerson)
            .where(LivePerson.room == room, _present())
            .options(joinedload(LivePerson.user))
            .order_by(LivePerson.joined_at, LivePerson.client)
        )
    )


def names(s: Session) -> dict[str, list[str]]:
    """Who is in a session, by room. The caller only shows them for those that the user can
    open."""
    found: dict[str, list[str]] = {}
    rows = s.execute(
        select(LivePerson.room, User.display_name)
        .join(LivePerson.user)
        .where(_present())
        .group_by(LivePerson.room, User.id, User.display_name)
        .order_by(func.min(LivePerson.joined_at))
    )
    for room, name in rows:
        found.setdefault(room, []).append(name)
    return found


def _next_seq() -> int:
    # Also different from those of an earlier session, which a browser can still remember
    return time.time_ns() // 1000


def join(s: Session, room: str, user: User, client: str, state: dict) -> LiveSession:
    """Takes part, or starts a session with what this window shows."""
    live = s.get(LiveSession, room)
    if live is None:
        live = LiveSession(room=room, leader=client, seq=_next_seq(), state=state)
        s.add(live)
        try:
            s.flush()
        except IntegrityError:
            s.rollback()  # somebody else has started it at the same moment
            live = s.get_one(LiveSession, room)
    present = people(s, room)
    if not present and live.leader != client:  # it has ended, and this is a new one
        live.leader, live.seq, live.state = client, _next_seq(), state
        live.started_at, live.called = utcnow(), 0
    if len(present) >= MOST_PEOPLE and client not in {x.client for x in present}:
        raise ServiceError(409, f"{MOST_PEOPLE} people can take part in a session.")
    s.execute(
        delete(LivePerson).where(LivePerson.room == room, ~_present()),
        execution_options={"synchronize_session": False},
    )
    _person(s, live, user, client)
    return live


def _person(s: Session, live: LiveSession, user: User, client: str) -> LivePerson:
    """The window. It is added again when it was away for a while, as after a PC has slept."""
    person = s.get(LivePerson, (live.room, client), populate_existing=True)
    if person is None:
        person = LivePerson(room=live.room, client=client, user_id=user.id, following=True)
        s.add(person)
        s.flush()
    elif person.user_id != user.id:
        raise ServiceError(403, "This window belongs to another person.")
    return person


def find(s: Session, room: str) -> LiveSession:
    live = s.get(LiveSession, room)
    if live is None:
        raise ServiceError(404, "The session has ended.")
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
        # In one step, because somebody else can get control at the same moment.
        s.execute(
            update(LiveSession)
            .where(LiveSession.room == live.room, LiveSession.leader == client)
            .values(state=state, seq=_next_seq()),
            execution_options={"synchronize_session": False},
        )
        s.refresh(live)


def may_take(person: LivePerson) -> bool:
    """Has asked for control, and got no answer"""
    return person.asked_at is not None and person.asked_at < utcnow() - ANSWER_WITHIN


def lead(s: Session, live: LiveSession, user: User, client: str, state: dict) -> None:
    """Takes control when nobody has it. Otherwise it asks for it, and has to wait."""
    person = _person(s, live, user, client)
    holder = next((x for x in people(s, live.room) if x.client == live.leader), None)
    if holder in (None, person) or may_take(person):
        _hand_over(s, live, person)
        live.state, live.seq = state, _next_seq()
    elif person.asked_at is None:
        person.asked_at = utcnow()


def stop_asking(s: Session, live: LiveSession, user: User, client: str) -> None:
    _person(s, live, user, client).asked_at = None


def answer(s: Session, live: LiveSession, user: User, client: str, to: str, give: bool) -> None:
    """The one with control gives it to somebody, who does not need to have asked, or says no."""
    _leader(s, live, user, client)
    person = next((x for x in people(s, live.room) if x.client == to), None)
    if person is None:
        raise ServiceError(409, "This person has left the session.")
    if give:
        _hand_over(s, live, person)
    else:
        person.asked_at = None


def call(s: Session, live: LiveSession, user: User, client: str) -> None:
    """Asks all who work alone to look at what is shown."""
    _leader(s, live, user, client)
    live.called = _next_seq()


def _leader(s: Session, live: LiveSession, user: User, client: str) -> None:
    _person(s, live, user, client)
    if live.leader != client:
        raise ServiceError(409, "Another participant now has control.")


def _hand_over(s: Session, live: LiveSession, person: LivePerson) -> None:
    """The others who have asked see who has it now, and can ask this one."""
    s.execute(
        update(LivePerson).where(LivePerson.room == live.room).values(asked_at=None),
        execution_options={"synchronize_session": "fetch"},
    )
    person.following, live.leader = True, person.client


def leave(s: Session, room: str, user: User, client: str) -> None:
    s.execute(
        delete(LivePerson).where(
            LivePerson.room == room,
            LivePerson.client == client,
            LivePerson.user_id == user.id,
        )
    )


def forget_ended(s: Session) -> None:
    here = select(LivePerson.room).where(_present())
    s.execute(
        delete(LiveSession).where(LiveSession.room.not_in(here)),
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


def video_stamp(s: Session, measurement_id: str) -> str:
    """Another text when the video has come, was replaced, moved in time or removed."""
    video = s.get(Video, measurement_id)
    return f"{video.id} {video.start_ns}" if video else ""


def signals_stamp(s: Session, measurement_id: str) -> str:
    """Another text when a DBC or ARXML file, one with names for the diagnostics, a signal of
    a DID, or a computed signal, has come, changed or gone."""
    files = s.execute(  # an attachment can get another file
        select(DatabaseAttachment.id, DatabaseAttachment.database_id, DatabaseAttachment.cluster)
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
