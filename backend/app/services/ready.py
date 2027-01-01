"""Whether this PC can answer requests. A load balancer asks every few seconds, and sends people to
another PC when it cannot, see docs/design/load-balancer.md.

Docker asks for /api/health instead, which only says that the process runs: starting it again would
not bring back a database or a storage on another PC.
"""

import asyncio
import logging
import shutil
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from functools import lru_cache

from sqlalchemy import Engine, NullPool, create_engine, text

from app.core.config import get_settings
from app.core.db import get_engine

log = logging.getLogger(__name__)

SECONDS = 1  # for an answer
FRESH = 1  # seconds for which an answer counts, so that nobody can keep the database busy with it


class _Check:
    """Each one runs in a thread of its own, and only once at a time. A storage on another PC that
    is away lets everything wait until it is back, so threads would pile up."""

    def __init__(self, name: str, ask: Callable[[], object]):
        self.name, self.ask = name, ask
        self.answer: Future[bool] | None = None
        self.ended = 0.0
        self.was_good = True

    def start(self) -> Future[bool]:
        a = self.answer
        if a is None or (a.done() and time.monotonic() > self.ended + FRESH):
            a = self.answer = Future()
            threading.Thread(target=self._run, args=(a,), name="ready", daemon=True).start()
        return a

    def _run(self, answer: Future[bool]) -> None:
        good = True
        try:
            self.ask()
        except Exception as e:
            good = False
            if self.was_good:  # and not every few seconds
                log.warning("Not ready, %s: %s", self.name, e)
        self.was_good, self.ended = good, time.monotonic()
        answer.set_result(good)


@lru_cache
def _engine() -> Engine:
    """Without a pool: a new connection shows whether the database answers now. It does not wait
    for a free one, and gives up soon when the other PC is away."""
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        return engine
    limits = {"connect_timeout": 2, "tcp_user_timeout": 2000}
    return create_engine(engine.url, poolclass=NullPool, connect_args=limits)


def _database() -> None:
    with _engine().connect() as c:
        c.execute(text("SELECT 1"))


def _files() -> None:
    folder = get_settings().data_dir / "originals"
    if not folder.is_dir():
        raise OSError(f"{folder} does not exist.")
    # Linux remembers this for a minute, also when the storage is on another PC that is away. For
    # the free space, it always asks there.
    shutil.disk_usage(folder)


_checks = (_Check("database", _database), _Check("files", _files))


async def problems() -> list[str]:
    """What does not work. Without the threads for requests: when all of them are busy, this PC is
    slow but works, and the others could not do its work as well."""
    answers = {c.name: asyncio.wrap_future(c.start()) for c in _checks}
    await asyncio.wait(answers.values(), timeout=SECONDS)
    return [name for name, a in answers.items() if not (a.done() and a.result())]
