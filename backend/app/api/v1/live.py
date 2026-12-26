"""HTTP side of the sessions in which people work together. The rules are in app/services/live.py.

Everyone who can open a recording or a comparison can take part, also people who can only view it:
a session itself changes nothing in the workspace."""

from collections.abc import Callable

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, check_size, find_measurement, ready_measurement
from app.api.schemas import (
    LiveAnswer,
    LiveAsk,
    LiveJoin,
    LiveOut,
    LivePersonOut,
    LiveSync,
)
from app.api.v1.kept_comparisons import find_kept
from app.domain.models import LiveSession, User
from app.services import kept_comparisons, live

router = APIRouter(tags=["live"])


def _endpoints(
    prefix: str,
    find: Callable[[Db, str, User], object],
    changes: Callable[[Db, str], dict[str, str]],
    ready: Callable[[Db, str, User], object] | None = None,
) -> APIRouter:
    """The same for everything that people can work on. `find` says 404 when they cannot."""
    these, ready = APIRouter(prefix=prefix + "/{room}/live"), ready or find

    def out(s: Db, x: LiveSession, known: int | None = None) -> LiveOut:
        people = live.people(s, x.room)
        return LiveOut(
            leader=x.leader if x.leader in {p.client for p in people} else None,
            seq=x.seq,
            state=None if x.seq == known else x.state,
            called=x.called,
            people=[
                LivePersonOut(
                    client=p.client,
                    name=p.user.display_name,
                    following=p.following,
                    pointer=p.pointer,
                    mark=p.mark,
                    asks=p.asked_at is not None,
                    may_take=live.may_take(p),
                )
                for p in people
            ],
            changes=changes(s, x.room),
        )

    @these.get("")
    def who_is_here(room: str, s: Db, user: CurrentUser) -> list[str]:
        """The names of the people in the session. Empty when there is none."""
        find(s, room, user)
        return list(dict.fromkeys(p.user.display_name for p in live.people(s, room)))

    @these.post("")
    def join(room: str, body: LiveJoin, s: Db, user: CurrentUser) -> LiveOut:
        """Joins the session, or starts one."""
        ready(s, room, user)
        check_size(body.state)
        x = live.join(s, room, user, body.client, body.state)
        s.commit()
        return out(s, x)

    @these.post("/sync")
    def sync(room: str, body: LiveSync, s: Db, user: CurrentUser) -> LiveOut:
        """Asked again and again by everyone in the session."""
        ready(s, room, user)
        if body.state is not None:
            check_size(body.state)
        x = live.find(s, room)
        seen = body.model_dump(include={"following", "pointer", "mark"})
        live.note(s, x, user, body.client, body.state, **seen)
        s.commit()
        return out(s, x, body.known)

    @these.post("/lead")
    def take_control(room: str, body: LiveJoin, s: Db, user: CurrentUser) -> LiveOut:
        """At once when nobody has it. Otherwise the one who has it is asked."""
        ready(s, room, user)
        check_size(body.state)
        x = live.find(s, room)
        live.lead(s, x, user, body.client, body.state)
        s.commit()
        return out(s, x)

    @these.post("/lead/cancel")
    def stop_asking(room: str, body: LiveAsk, s: Db, user: CurrentUser) -> LiveOut:
        ready(s, room, user)
        x = live.find(s, room)
        live.stop_asking(s, x, user, body.client)
        s.commit()
        return out(s, x)

    @these.post("/answer")
    def answer(room: str, body: LiveAnswer, s: Db, user: CurrentUser) -> LiveOut:
        ready(s, room, user)
        x = live.find(s, room)
        live.answer(s, x, user, body.client, body.to, body.give)
        s.commit()
        return out(s, x)

    @these.post("/call")
    def call(room: str, body: LiveAsk, s: Db, user: CurrentUser) -> LiveOut:
        """Asks the ones who work alone to look at what is shown."""
        ready(s, room, user)
        x = live.find(s, room)
        live.call(s, x, user, body.client)
        s.commit()
        return out(s, x)

    @these.delete("/{client}", status_code=204)
    def leave(room: str, client: str, s: Db, user: CurrentUser) -> None:
        """Also for something that the person cannot open any more."""
        live.leave(s, room, user, client)
        s.commit()

    return these


def _recording(s: Db, room: str) -> dict[str, str]:
    return {
        "bookmarks": live.bookmarks_stamp(s, room),
        "signals": live.signals_stamp(s, room),
        "video": live.video_stamp(s, room),
    }


def _comparison(s: Db, room: str) -> dict[str, str]:
    return {"review": kept_comparisons.stamp(s, room)}


router.include_router(_endpoints("/measurements", find_measurement, _recording, ready_measurement))
router.include_router(_endpoints("/comparisons", find_kept, _comparison))
