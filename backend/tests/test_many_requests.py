"""Many requests at once. Each one needs a thread several times, and keeps its database connection
in between. The server stood still when all threads waited for a connection."""

import asyncio
import threading
import time

import httpx
import pytest
from conftest import API

from app.core import db
from app.core.db import MOST, REQUESTS, WAITING, get_engine
from app.domain.models import new_id
from app.main import app
from app.processing import embedding


def browser(client):
    cookies = dict(client.cookies)
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://testserver", cookies=cookies
    )


@pytest.fixture(autouse=True)
def turns():
    """Of this loop only: once somebody has waited, they belong to it."""
    db._turns.cache_clear()
    yield
    db._turns.cache_clear()


def test_the_server_answers_when_very_many_ask(client):
    async def run():
        async with browser(client) as c:
            paths = ["/measurements", "/workspaces", "/auth/me"] * 100
            return await asyncio.gather(*(c.get(API + p, timeout=60) for p in paths))

    begin = time.monotonic()
    assert {r.status_code for r in asyncio.run(run())} == {200}
    assert time.monotonic() - begin < 20  # it was 30 s, the time a thread waits for a connection
    while get_engine().pool.checkedout() and time.monotonic() - begin < 20:  # by a job
        time.sleep(0.02)
    assert get_engine().pool.checkedout() == 0
    assert get_engine().pool.size() + get_engine().pool._max_overflow == MOST


def test_a_request_takes_one_turn(client, blf, monkeypatch):
    """With two, all of them could have the first one and wait for the second."""
    taken = []

    class Turns(asyncio.Semaphore):
        async def acquire(self):
            taken.append(1)
            return await super().acquire()

    turns = Turns(REQUESTS)
    monkeypatch.setattr(db, "_turns", lambda: turns)
    chunk = f"/measurements/uploads/{new_id()}/chunks/0"
    for method, path in [
        ("GET", "/measurements"),
        ("GET", "/admin/report"),
        ("GET", f"/measurements/{blf['id']}/original"),
        ("GET", f"/measurements/{blf['id']}/video"),
        ("GET", "/ai"),
        ("PUT", chunk),
    ]:
        taken.clear()
        client.request(method, API + path)
        assert len(taken) == 1, path
        assert turns._value == REQUESTS, path


@pytest.mark.parametrize("what", ["download", "upload"])
def test_a_slow_line_keeps_nothing(client, blf, what):
    """More of them than there are turns: a video that plays, a large file, a chunk of an upload."""
    if what == "download":
        method, path = "GET", f"{API}/measurements/{blf['id']}/original"
    else:
        body = {"filename": "slow.blf", "size_bytes": 100_000, "fingerprint": "0" * 64}
        started = client.post(f"{API}/measurements/uploads", json=body)
        assert started.status_code == 201, started.text
        method, path = "PUT", f"{API}/measurements/uploads/{started.json()['id']}/chunks/0"
    cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver"), (b"cookie", cookie.encode())],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }

    async def run():
        stuck, never = set(), asyncio.Event()

        async def slow(line):
            async def receive():
                stuck.add(line)
                await never.wait()

            async def send(message):
                if message["type"] == "http.response.start":
                    assert message["status"] == 200
                else:
                    stuck.add(line)
                    await never.wait()

            await app(dict(scope), receive, send)

        lines = [asyncio.create_task(slow(i)) for i in range(REQUESTS + 10)]
        async with browser(client) as c, asyncio.timeout(20):
            while len(stuck) < len(lines):
                done = [t for t in lines if t.done()]
                assert not done, done
                await asyncio.sleep(0.02)
            while get_engine().pool.checkedout():  # by a job of another test
                await asyncio.sleep(0.02)
            assert (await c.get(f"{API}/measurements")).status_code == 200
        for line in lines:
            line.cancel()
        await asyncio.gather(*lines, return_exceptions=True)

    asyncio.run(run())
    if what == "upload":
        client.delete(f"{API}/measurements/{started.json()['id']}")


@pytest.mark.parametrize("path", ["/knowledge/search?text=", "/hub?q="])
@pytest.mark.parametrize("many", [WAITING, WAITING + 3 * REQUESTS])
def test_who_waits_for_the_search_models_keeps_no_turn(client, monkeypatch, path, many):
    """Of very many, the rest keeps its turn. They all come to an end, because there is always a
    thread for those with a turn."""
    rule = {"kind": "rule", "title": "Umbra", "text": "umbra", "sharing": "auto"}
    made = client.post(f"{API}/knowledge", json=rule)
    assert made.status_code == 201, made.text
    asked, go = [], threading.Event()

    def encode(texts, query=False):
        asked.append(1)
        assert go.wait(20)
        return None  # the search goes on with words

    monkeypatch.setattr(embedding, "encode", encode)

    async def until(check):
        async with asyncio.timeout(20):
            while not check():
                await asyncio.sleep(0.01)

    async def run():
        async with browser(client) as c:
            ask = [asyncio.create_task(c.get(f"{API}{path}umbra {i}", timeout=60))
                   for i in range(many)]  # fmt: skip
            turns = db._turns()
            if many == WAITING:
                await until(lambda: len(asked) == many and turns._value == REQUESTS)
                async with asyncio.timeout(10):
                    assert (await c.get(f"{API}/measurements")).status_code == 200
            else:
                await until(lambda: len(asked) == WAITING + REQUESTS)
            go.set()
            async with asyncio.timeout(30):
                found = await asyncio.gather(*ask)
            assert turns._value == REQUESTS
            return found

    try:
        found = asyncio.run(run())
    finally:
        go.set()
        client.delete(f"{API}/knowledge/{made.json()['id']}")
    assert {r.status_code for r in found} == {200}
    assert all("Umbra" in r.text for r in found)
