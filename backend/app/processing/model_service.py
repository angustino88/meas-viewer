"""The two search models in a program of their own, so that not each process has to load them:

    python -m uvicorn app.processing.model_service:app --port 8080

Texts in, numbers out. It knows no users, rights or database, keeps nothing and writes no text into
its log. It is only reachable from the other containers: a process with `MODELS_URL` asks it with
model_client.py, instead of its own models. Its only setting is `MODELS_AT_ONCE`, see `slots`."""

import logging
import os
import threading
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.processing import embedding, reranking

MOST = 256  # texts or pairs of one request
QUEUE = 25  # that wait for each that is ranked, at most
_at_once = 1  # of each model
_ranking = 0  # that wait or are ranked
log = logging.getLogger("uvicorn.error")


def room() -> int:
    """How many can be ranked or wait for it, so that each has its turn within `reranking.WAIT`.
    More are refused at once: nobody should wait for an order that then does not come."""
    return _at_once * (1 + min(QUEUE, int(reranking.WAIT / max(reranking.took, 0.01))))


def slots() -> int:
    """How many texts each model works on at once. Each needs 2 CPU cores, see `_load`."""
    cores = os.cpu_count() or 2
    try:
        wanted = int(os.environ.get("MODELS_AT_ONCE") or 0)
    except ValueError:
        wanted = -1
    if wanted < 0:
        raise RuntimeError("MODELS_AT_ONCE has to be a number, such as 4, or empty.")
    return wanted or max(1, cores // 4)


@asynccontextmanager
async def _start(_: FastAPI):
    global _at_once
    _at_once = slots()
    log.info("Each model works on %s at once, with %s CPU cores", _at_once, os.cpu_count())
    # Those that wait to be ranked never take the threads of /embed.
    threads = anyio.to_thread.current_default_thread_limiter()
    threads.total_tokens = 40 + _at_once * (1 + QUEUE)
    # The files are read now and not at the first search.
    for model in (embedding, reranking):
        model._lock = threading.BoundedSemaphore(_at_once)
        model._load()
    yield


app = FastAPI(lifespan=_start, docs_url=None, redoc_url=None, openapi_url=None)


class Texts(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=MOST)
    query: bool = False


class Pairs(BaseModel):
    pairs: list[tuple[str, str]] = Field(min_length=1, max_length=MOST)


@app.get("/health")
def health() -> dict:
    return {}


@app.post("/embed")
def embed(body: Texts) -> Response:
    if (found := embedding.encode(body.texts, query=body.query)) is None:
        raise HTTPException(503)
    return Response(found.astype("<f4").tobytes(), media_type="application/octet-stream")


@app.post("/rank")
async def rank(body: Pairs) -> list[float]:
    global _ranking
    if _ranking >= room():
        raise HTTPException(503)
    _ranking += 1
    try:
        found = await run_in_threadpool(reranking.scores, body.pairs)
    finally:
        _ranking -= 1
    if found is None:
        raise HTTPException(503)
    return found
