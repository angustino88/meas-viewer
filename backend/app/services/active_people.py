"""How many people work at the same time, for the report and for planning the servers.

For each day, only the highest number of people who were active in the same ten minutes is kept, and
not who they were.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.days import save, today
from app.core.db import session_scope
from app.domain.models import ActivePerson, PeopleDay, utcnow
from app.services.usage import KEEP_DAYS

log = logging.getLogger(__name__)

TOGETHER = 600  # seconds. Who was active in the same ones has worked at the same time

_lock = threading.Lock()
_noted: tuple[datetime, set[str]] | None = None  # by this process


@lru_cache
def _worker() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(1, thread_name_prefix="people")


def _begin() -> datetime:
    """Of these ten minutes. All processes, on all PCs, have the same ones."""
    return datetime.fromtimestamp(utcnow().timestamp() // TOGETHER * TOGETHER, UTC)


def seen(user_id: str) -> None:
    """With each request. Only the first one of a person in ten minutes is noted, and nobody waits
    for it."""
    global _noted
    at = _begin()
    with _lock:
        if _noted is None or _noted[0] != at:
            _noted = at, set()
        if user_id in _noted[1]:
            return
        _noted[1].add(user_id)
    _worker().submit(_try_note, at, user_id)


def _try_note(at: datetime, user_id: str) -> None:
    try:
        note(at, user_id)
    except Exception:
        log.exception("Could not count the people who are active")
        with _lock:
            if _noted and _noted[0] == at:
                _noted[1].discard(user_id)  # the next request tries it again


def note(at: datetime, user_id: str) -> None:
    with session_scope() as s:
        dialect = postgresql if s.get_bind().dialect.name == "postgresql" else sqlite
        row = dialect.insert(ActivePerson).values(at=at, user_id=user_id)
        if not s.execute(row.on_conflict_do_nothing()).rowcount:
            return  # another process has noted it
    # Counted after the commit. So of several processes that do this at once, the last one sees all.
    with session_scope() as s:
        n = s.scalar(select(func.count()).where(ActivePerson.at == at))
        save(
            s,
            [{"day": at.date(), "people": n, "at": at}],
            lambda new: {
                x: case(
                    (new.excluded.people > PeopleDay.people, new.excluded[x]),
                    else_=getattr(PeopleDay, x),
                )
                for x in ("people", "at")
            },
            PeopleDay,
        )
        s.execute(delete(ActivePerson).where(ActivePerson.at < at))


def report(s: Session, days: int) -> dict:
    """The most people at the same time, on each day that is known"""
    rows = s.scalars(
        select(PeopleDay)
        .where(PeopleDay.day > today() - timedelta(days=days))
        .order_by(PeopleDay.day)
    )
    history = [{"day": x.day, "people": x.people, "at": x.at} for x in rows]
    if not history or history[-1]["day"] != today():
        history.append({"day": today(), "people": 0, "at": None})
    return {"since": s.scalar(select(func.min(PeopleDay.day))), "history": history}


def forget_old() -> None:
    """Once an hour. In the night nobody comes, so the last ones are still there."""
    with session_scope() as s:
        s.execute(delete(ActivePerson).where(ActivePerson.at < _begin()))
        s.execute(delete(PeopleDay).where(PeopleDay.day < today() - timedelta(days=KEEP_DAYS)))
