"""The search models in a program of their own"""

import logging
import socket
import threading
import time

import httpx
import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.processing import embedding, model_client, model_service, reranking

REAL = reranking.there  # before conftest.py replaces it
VECTORS = np.arange(6, dtype=np.float32).reshape(2, 3)


@pytest.fixture
def service(monkeypatch):
    """On a port of its own, without loading the models. The address is not set yet"""
    monkeypatch.setattr(model_client, "_away_until", 0.0)
    monkeypatch.setattr(reranking, "there", lambda: True)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    config = uvicorn.Config(model_service.app, port=port, lifespan="off", log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


def remote(monkeypatch, address, module, name, answer):
    """This process asks the service, and there the model gives this answer"""
    real, seen = getattr(module, name), []

    def do(*args, **more):
        if threading.current_thread() is threading.main_thread():
            return real(*args, **more)
        seen.append((args, more))
        return answer

    monkeypatch.setattr(module, name, do)
    monkeypatch.setattr(get_settings(), "models_url", address + "/")
    return seen


def test_the_same_numbers(monkeypatch, service):
    seen = remote(monkeypatch, service, embedding, "encode", VECTORS)
    assert np.array_equal(embedding.encode(["ä", "b"], query=True), VECTORS)
    assert seen == [((["ä", "b"],), {"query": True})]
    seen = remote(monkeypatch, service, reranking, "scores", [1.5, -2.25])
    assert reranking.scores([("q", "a"), ("q", "b")]) == [1.5, -2.25]
    assert seen == [(([("q", "a"), ("q", "b")],), {})]
    assert reranking.scores([]) is None


def test_busy_is_not_away(monkeypatch, service):
    remote(monkeypatch, service, reranking, "scores", None)
    before = reranking.missed
    assert reranking.scores([("q", "a")]) is None
    assert reranking.missed == before + 1, "so that this order is not kept"
    assert model_client._away_until == 0


def test_away(monkeypatch, caplog):
    """The search goes on with words, and does not try it for each request."""
    monkeypatch.setattr(model_client, "_away_until", 0.0)
    monkeypatch.setattr(reranking, "there", lambda: True)
    with socket.socket() as nobody:  # has a port, and does not listen
        nobody.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{nobody.getsockname()[1]}"
        monkeypatch.setattr(get_settings(), "models_url", address)
        with caplog.at_level(logging.WARNING):
            assert embedding.encode(["a secret text"]) is None
            before = reranking.missed
            assert reranking.scores([("a", "b")]) is None
    assert reranking.missed == before + 1
    assert len(caplog.records) == 1 and "secret" not in caplog.text


def test_slow_is_only_away_when_nobody_gets_an_answer(monkeypatch):
    """Otherwise, one search that waits too long would take the models from all others."""
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()  # takes the request, and never answers
        address = f"http://127.0.0.1:{silent.getsockname()[1]}"
        monkeypatch.setattr(get_settings(), "models_url", address)
        monkeypatch.setattr(model_client, "_away_until", 0.0)
        monkeypatch.setattr(model_client, "_answered", float("inf"))
        assert model_client.ask("/embed", {}, 0.1) is None
        assert model_client._away_until == 0, "others got an answer meanwhile"
        monkeypatch.setattr(model_client, "_answered", 0.0)
        assert model_client.ask("/embed", {}, 0.1) is None
        assert model_client._away_until > time.monotonic()


def test_a_long_queue_is_refused_at_once(monkeypatch, service):
    """Nobody waits for an order that then does not come, and the questions do not wait behind."""
    go, working = threading.Event(), []

    def scores(pairs):
        working.append(1)
        assert go.wait(20)
        return [1.0]

    monkeypatch.setattr(reranking, "took", 0.6)  # so the ninth has its turn after 4.8 s
    monkeypatch.setattr(reranking, "scores", scores)
    monkeypatch.setattr(embedding, "encode", lambda texts, query: VECTORS[:1])
    body, found = {"pairs": [["q", "a"]]}, []

    def search():
        found.append(httpx.post(f"{service}/rank", json=body, timeout=30).status_code)

    people = [threading.Thread(target=search) for _ in range(9)]
    for x in people:
        x.start()
    try:
        while len(working) < len(people):
            time.sleep(0.01)
        assert httpx.post(f"{service}/rank", json=body, timeout=3).status_code == 503
        more = {"texts": ["a"], "query": True}
        assert httpx.post(f"{service}/embed", json=more, timeout=3).status_code == 200
    finally:
        go.set()
        for x in people:
            x.join()
    assert found == [200] * len(people)
    assert httpx.post(f"{service}/rank", json=body, timeout=3).status_code == 200


def test_a_fast_computer_lets_more_wait(monkeypatch):
    for took, room in ((0.2, 26), (0.6, 9), (9, 1), (0, 26)):
        monkeypatch.setattr(reranking, "took", took)
        assert model_service.room() == room
    monkeypatch.setattr(model_service, "_at_once", 4)
    assert model_service.room() == 4 * 26


def test_how_many_at_once(monkeypatch):
    monkeypatch.setattr(model_service.os, "cpu_count", lambda: 10)
    for given, slots in (("", 2), ("0", 2), ("5", 5)):
        monkeypatch.setenv("MODELS_AT_ONCE", given)
        assert model_service.slots() == slots
    for wrong in ("many", "-1"):
        monkeypatch.setenv("MODELS_AT_ONCE", wrong)
        with pytest.raises(RuntimeError, match="MODELS_AT_ONCE"):
            model_service.slots()


def test_what_it_refuses():
    with TestClient(model_service.app) as c:  # with the real ones, if they are installed
        assert c.get("/health").json() == {}
        assert c.post("/embed", json={"texts": []}).status_code == 422
        assert c.post("/rank", json={"pairs": [["a", "b"]] * 300}).status_code == 422
        assert c.get("/docs").status_code == 404


@pytest.fixture(autouse=True)
def _as_before(monkeypatch):
    """Its start replaces the locks"""
    for module in (embedding, reranking):
        monkeypatch.setattr(module, "_lock", module._lock)
    monkeypatch.setattr(model_service, "_at_once", 1)
    monkeypatch.setattr(reranking, "took", reranking.took)


def test_many_searches_at_once_keep_their_order(monkeypatch, service):
    if not REAL():
        pytest.skip("Run python install_models.py for the offline model test")
    monkeypatch.setattr(reranking, "WAIT", 60)  # on a slow computer, the last one waits for long
    pairs = [("Why does the car pull to the left?", f"The brake {i} drags. " * 20)
             for i in range(12)]  # fmt: skip
    right, before, found = reranking.scores(pairs), reranking.missed, []

    def search():
        answer = httpx.post(f"{service}/rank", json={"pairs": pairs}, timeout=60)
        found.append(answer.json() if answer.status_code == 200 else None)

    people = [threading.Thread(target=search) for _ in range(8)]
    for x in people:
        x.start()
    for x in people:
        x.join()
    assert found == [right] * 8 and reranking.missed == before
