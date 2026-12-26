"""Many people who look at the same, and many who read a long range. See app/api/reads.py."""

import asyncio
import threading
import time

import httpx
import pytest
from conftest import API, query, signals_by_name
from fastapi import HTTPException, Response
from test_auth import entra  # noqa: F401
from test_workspaces import person

from app.api import reads
from app.api.reads import GONE, SMALL, Desk, Read, Room
from app.api.v1 import signals as api
from app.core import db
from app.main import app


class Asker:
    """A request, as far as it matters here"""

    def __init__(self, gone=False):
        self.gone = gone

    async def is_disconnected(self):
        return self.gone


class Reader:
    """Counts how often it reads, and how many read at the same time."""

    def __init__(self, seconds=0.05):
        self.seconds, self.lock = seconds, threading.Lock()
        self.count = self.now = self.most = 0

    def read(self, fact, memory=0):
        return Read((fact,), memory, lambda: self._answer(fact))

    def _answer(self, fact):
        with self.lock:
            self.count, self.now = self.count + 1, self.now + 1
            self.most = max(self.most, self.now)
        time.sleep(self.seconds)
        with self.lock:
            self.now -= 1
        return Response(f"about {fact}", media_type="text/plain")


def test_the_same_question_is_only_worked_on_once():
    async def run():
        desk, reader = Desk(SMALL, 1000), Reader()
        ask = [desk.answer(reader.read(i % 2), Asker()) for i in range(20)]
        found = await asyncio.gather(*ask)
        assert [x.body for x in found] == [b"about 0", b"about 1"] * 10
        assert found[0] is not found[2]  # FastAPI adds to it
        await desk.answer(reader.read(1), Asker())  # later
        assert reader.count == 2 and not desk.working

    asyncio.run(run())


def test_old_answers_are_forgotten():
    async def run():
        desk, reader = Desk(SMALL, 20), Reader(0)  # an answer has 7 bytes
        for fact in (1, 2, 1, 3, 1):  # 2 was not asked for the longest time
            await desk.answer(reader.read(fact), Asker())
        assert reader.count == 3 and desk.size == 14 and len(desk.kept) == 2
        await desk.answer(reader.read(2), Asker())
        assert reader.count == 4

    asyncio.run(run())


def test_a_problem_reaches_all_and_is_not_kept():
    async def run():
        desk, count = Desk(SMALL, 1000), []

        def fails():
            count.append(1)
            time.sleep(0.05)
            raise HTTPException(409, "No")

        def ask():
            return desk.answer(Read(("x",), 0, fails), Asker())

        found = await asyncio.gather(*(ask() for _ in range(3)), return_exceptions=True)
        assert [x.status_code for x in found] == [409] * 3 and len(count) == 1
        with pytest.raises(HTTPException):
            await ask()
        assert len(count) == 2 and not desk.working

    asyncio.run(run())


def test_only_so_much_is_read_at_the_same_time():
    async def run():
        desk, large, small = Desk(5 * SMALL, 1000), Reader(), Reader(0)
        ask = [desk.answer(large.read(i, 2 * SMALL), Asker()) for i in range(7)]
        ask.append(desk.answer(large.read("more than there is", 99 * SMALL), Asker()))
        everything = asyncio.gather(*ask)
        await asyncio.sleep(0.02)
        await desk.answer(small.read("small", SMALL), Asker())  # waits for nobody
        assert large.count == 2
        await everything
        assert (large.count, large.most) == (8, 2)
        assert desk.room.free == desk.room.size and not desk.room.waiting

    asyncio.run(run())


def test_what_nobody_waits_for_is_not_read():
    async def run():
        desk, reader = Desk(2 * SMALL, 1000), Reader()
        need = 2 * SMALL
        left, stays = Asker(), Asker()
        first = asyncio.create_task(desk.answer(reader.read(1, need), Asker()))
        await asyncio.sleep(0.01)
        alone = asyncio.create_task(desk.answer(reader.read(2, need), left))
        both = [asyncio.create_task(desk.answer(reader.read(3, need), x)) for x in (left, stays)]
        await asyncio.sleep(0.01)
        left.gone = True
        assert (await alone).status_code == GONE
        assert [(await x).status_code for x in (first, *both)] == [200] * 3
        assert reader.count == 2
        # The question itself is still a good one.
        assert (await desk.answer(reader.read(2, need), Asker())).status_code == 200

    asyncio.run(run())


def test_room_goes_on_after_an_error():
    async def run():
        room = Room(10)

        async def fails():
            async with room.take(8):
                await asyncio.sleep(0)
                raise ValueError

        async def works():
            async with room.take(8):
                return 1

        found = await asyncio.gather(fails(), works(), fails(), works(), return_exceptions=True)
        assert found[1::2] == [1, 1] and room.free == 10

    asyncio.run(run())


@pytest.fixture
def ready(client, mf4):
    """A view that is not known yet, because of its time range"""
    chosen = [x["id"] for x in signals_by_name(client, mf4["id"]).values()][:2]
    query(client, mf4["id"], chosen)
    start = time.monotonic_ns() % 1_000_000_000
    body = {"signal_ids": chosen, "start_ns": start, "end_ns": start + 5_000_000_000}
    return f"{API}/measurements/{mf4['id']}", body


class Held:
    """Samples are only read when `go` is set."""

    def __init__(self):
        self.count, self.go = [], threading.Event()


@pytest.fixture
def held(monkeypatch):
    reads.desk.cache_clear()
    db._turns.cache_clear()
    held, views = Held(), api._views

    def wait(*args):
        held.count.append(1)
        assert held.go.wait(20)
        return views(*args)

    monkeypatch.setattr(api, "_views", wait)
    yield held
    held.go.set()
    reads.desk.cache_clear()
    db._turns.cache_clear()


def browser(client):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app),
        base_url="http://testserver",
        cookies=dict(client.cookies),
        timeout=30,
    )


async def until(check):
    async with asyncio.timeout(20):
        while not check():
            await asyncio.sleep(0.01)


MANY = db.REQUESTS + 10  # more than can use the database at the same time


def test_everybody_who_follows_gets_the_same_view(client, ready, held):
    url, body = ready

    async def run():
        async with browser(client) as c:
            ask = [asyncio.create_task(c.post(f"{url}/signals/query", json=body))
                   for _ in range(MANY)]  # fmt: skip
            await until(lambda: any(len(x.asked) == MANY for x in reads.desk().working.values()))
            held.go.set()
            return await asyncio.gather(*ask)

    found = asyncio.run(run())
    assert {r.status_code for r in found} == {200} and len({r.content for r in found}) == 1
    assert len(found[0].json()["signals"][0]["t_ns"]) > 2
    assert len(held.count) == 1


def test_those_who_wait_keep_nothing(client, ready, held, monkeypatch):
    """No connection and no thread, so the rest of the server goes on."""
    url, body = ready
    monkeypatch.setattr(api.series, "memory_of_view", lambda *_: 2 * SMALL)
    room = reads.desk().room = Room(2 * SMALL)

    async def run():
        async with browser(client) as c:
            ask = [asyncio.create_task(c.post(f"{url}/signals/query",
                                              json=body | {"max_points": 1000 + i}))
                   for i in range(MANY)]  # fmt: skip
            await until(lambda: len(room.waiting) == MANY - 1)
            assert db._turns()._value == db.REQUESTS
            assert (await c.get(f"{API}/measurements")).status_code == 200
            assert len(held.count) == 1 and not any(x.done() for x in ask)
            held.go.set()
            return await asyncio.gather(*ask)

    assert {r.status_code for r in asyncio.run(run())} == {200}
    assert len(held.count) == MANY


def test_a_known_answer_is_only_for_those_with_access(client, ready, entra):  # noqa: F811
    url, body = ready
    stranger, _ = person("Stranger")
    for path, asked in [
        ("signals/query", body),
        ("statistics", body),
        (f"signals/{body['signal_ids'][0]}/histogram", {**body, "bars": 20}),
    ]:
        assert client.post(f"{url}/{path}", json=asked).status_code == 200
        assert stranger.post(f"{url}/{path}", json=asked).status_code == 404
