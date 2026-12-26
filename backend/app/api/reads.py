"""Answers for which many samples are read.

Many people look at the same thing at the same moment: all who follow in a session ask for the view
of the one with control. So the same question is only worked on once, and its answer is kept for
those who come a little later.

Reading a long range needs much memory. Only so many are read at the same time that it is enough,
and the others wait. They wait without a thread and without a database connection, so everybody else
goes on.
"""

import asyncio
import hashlib
import inspect
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache, wraps

from fastapi import Request, Response
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.db import give_back

SMALL = 32_000_000  # bytes. Nobody waits for less: most views are zoomed in
KEPT = 250_000_000  # bytes of answers in the memory of each process
GONE = 499  # nobody reads this answer any more. The same number as in nginx


@dataclass
class Read:
    """What is left to do when the database is not needed any more."""

    facts: tuple  # everything that the answer depends on. Files with samples never change
    memory: int  # bytes that are needed for a while
    answer: Callable[[], Response]

    @property
    def key(self) -> bytes:
        return hashlib.sha256(repr(self.facts).encode()).digest()


class Room:
    """Memory that is shared by the ones who read. Who came first is first."""

    def __init__(self, size: int):
        self.size = self.free = size
        self.waiting: deque[tuple[int, asyncio.Future]] = deque()

    @asynccontextmanager
    async def take(self, need: int) -> AsyncIterator[None]:
        need = min(need, self.size)  # one that needs more than there is has all of it
        if self.waiting or need > self.free:
            turn = asyncio.get_running_loop().create_future()
            self.waiting.append((need, turn))
            await turn
        else:
            self.free -= need
        try:
            yield
        finally:
            self.free += need
            while self.waiting and self.waiting[0][0] <= self.free:
                next_need, turn = self.waiting.popleft()
                if not turn.cancelled():
                    self.free -= next_need
                    turn.set_result(None)


@dataclass
class _Work:
    task: asyncio.Task[Response]
    asked: list[Request]


class Desk:
    def __init__(self, memory: int, keep: int):
        self.room, self.keep = Room(memory), keep
        self.kept: OrderedDict[bytes, Response] = OrderedDict()
        self.size = 0
        self.working: dict[bytes, _Work] = {}

    async def answer(self, read: Read, request: Request) -> Response:
        key = read.key
        if found := self.kept.get(key):
            self.kept.move_to_end(key)
        else:
            if work := self.working.get(key):
                work.asked.append(request)
            else:
                asked = [request]
                work = _Work(asyncio.create_task(self._work(key, read, asked)), asked)
                self.working[key] = work
            # One who leaves does not take the answer away from the others.
            found = await asyncio.shield(work.task)
        # A new one for each request, because FastAPI adds to it. They share the content.
        return Response(found.body, found.status_code, media_type=found.media_type)

    async def _work(self, key: bytes, read: Read, asked: list[Request]) -> Response:
        try:
            if read.memory <= SMALL:
                found = await run_in_threadpool(read.answer)
            else:
                async with self.room.take(read.memory):
                    if await _all_gone(asked):
                        return Response(status_code=GONE)
                    found = await run_in_threadpool(read.answer)
            self._remember(key, found)
            return found
        finally:
            del self.working[key]

    def _remember(self, key: bytes, found: Response) -> None:
        self.kept[key] = found
        self.size += len(found.body)
        while self.size > self.keep:
            self.size -= len(self.kept.popitem(last=False)[1].body)


async def _all_gone(asked: list[Request]) -> bool:
    """Somebody who zooms on does not wait for the view before. Others can still come to `asked`
    in the meantime, and after the last one nothing is awaited."""
    for request in asked:
        if not await request.is_disconnected():
            return False
    return True


@lru_cache
def desk() -> Desk:
    return Desk(get_settings().read_memory_bytes, KEPT)


def shared(endpoint: Callable[..., Response | Read]):
    """For endpoints that check everything with the database `s`, and return a `Read` for the rest.
    The check is done for every request, also when the answer is known already."""

    @wraps(endpoint)
    async def run(shared_request: Request, **given) -> Response:
        found = await run_in_threadpool(endpoint, **given)
        if not isinstance(found, Read):
            return found
        await give_back(given["s"])
        return await desk().answer(found, shared_request)

    own = inspect.signature(endpoint)
    request = inspect.Parameter(
        "shared_request", inspect.Parameter.KEYWORD_ONLY, annotation=Request
    )
    run.__signature__ = own.replace(
        parameters=[*own.parameters.values(), request], return_annotation=Response
    )
    return run
