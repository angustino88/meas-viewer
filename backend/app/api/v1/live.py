"""HTTP side of the live sessions. The rules are in app/services/live.py.

Everyone who can open a recording can take part, also people who can only view it: nothing in the
workspace is changed by it."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, check_size, find_measurement, ready_measurement
from app.api.schemas import LiveJoin, LiveOut, LivePersonOut, LiveSync
from app.domain.models import LiveSession
from app.services import live

router = APIRouter(prefix="/measurements/{measurement_id}/live", tags=["live"])


def _out(s: Db, x: LiveSession, known: int | None = None) -> LiveOut:
    people = live.people(s, x.measurement_id)
    return LiveOut(
        leader=x.leader if x.leader in {p.client for p in people} else None,
        seq=x.seq,
        state=None if x.seq == known else x.state,
        people=[
            LivePersonOut(
                client=p.client,
                name=p.user.display_name,
                following=p.following,
                pointer=p.pointer,
                mark=p.mark,
            )
            for p in people
        ],
        bookmarks=live.bookmarks_stamp(s, x.measurement_id),
        signals=live.signals_stamp(s, x.measurement_id),
    )


@router.get("")
def who_is_live(measurement_id: str, s: Db, user: CurrentUser) -> list[str]:
    """The names of the people in the live session. Empty when there is none."""
    find_measurement(s, measurement_id, user)
    return list(dict.fromkeys(p.user.display_name for p in live.people(s, measurement_id)))


@router.post("")
def join(measurement_id: str, body: LiveJoin, s: Db, user: CurrentUser) -> LiveOut:
    """Joins the session of this recording, or starts one."""
    m = ready_measurement(s, measurement_id, user)
    check_size(body.state)
    x = live.join(s, m, user, body.client, body.state)
    s.commit()
    return _out(s, x)


@router.post("/sync")
def sync(measurement_id: str, body: LiveSync, s: Db, user: CurrentUser) -> LiveOut:
    """Asked again and again by everyone in the session."""
    ready_measurement(s, measurement_id, user)
    if body.state is not None:
        check_size(body.state)
    x = live.find(s, measurement_id)
    seen = body.model_dump(include={"following", "pointer", "mark"})
    live.note(s, x, user, body.client, body.state, **seen)
    s.commit()
    return _out(s, x, body.known)


@router.post("/lead")
def take_control(measurement_id: str, body: LiveJoin, s: Db, user: CurrentUser) -> LiveOut:
    ready_measurement(s, measurement_id, user)
    check_size(body.state)
    x = live.find(s, measurement_id)
    live.lead(s, x, user, body.client, body.state)
    s.commit()
    return _out(s, x)


@router.delete("/{client}", status_code=204)
def leave(measurement_id: str, client: str, s: Db, user: CurrentUser) -> None:
    """Also for a recording that the person cannot open any more."""
    live.leave(s, measurement_id, user, client)
    s.commit()
