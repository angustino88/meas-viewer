import asyncio
from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import contextmanager
from functools import lru_cache

import anyio
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import ARRAY, Engine, String, any_, cast, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

# For each process. PostgreSQL allows 200 connections, see docker-compose.dev.yml: enough for four
# of the API and the workers.
REQUESTS = 30  # that use the database at the same time. The others wait for their turn
# Connections. The ten are for the assistant in the background, and what opens a session of its own
KEPT, MOST = 10, REQUESTS + 10
_POOL = {"pool_size": KEPT, "max_overflow": MOST - KEPT}


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True, **_POOL)

    get_settings().data_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, **_POOL)

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _record):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

    return engine


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit on success, roll back on error."""
    with _factory()() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


@lru_cache
def _turns() -> asyncio.Semaphore:
    return asyncio.Semaphore(REQUESTS)


async def get_session() -> AsyncIterator[Session]:
    """FastAPI dependency. Endpoints commit explicitly.

    A request needs a thread several times, and keeps its connection in between. When all threads
    wait for a connection, no request can go on and give one back. So a request waits here, where
    it has neither, until there is a connection for it.
    """
    turns = _turns()
    await turns.acquire()
    session = _factory()()
    session.info["turns"] = turns
    try:
        yield session
    finally:
        await give_back(session)


async def give_back(session: Session) -> None:
    """The connection and the turn, before the end of a request that goes on for long."""
    turns = session.info.pop("turns", None)
    if turns is None:
        return
    try:
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(session.close)
    finally:
        turns.release()


def among(s: Session, column, ids: Collection[str]):
    """The same as `in_`, for any number of IDs. PostgreSQL takes at most 65,535 parameters, and
    with one for each ID, only sending them takes longer than the search."""
    if s.get_bind().dialect.name == "postgresql":
        return column == any_(cast(list(ids), ARRAY(String)))
    return column.in_(ids)
