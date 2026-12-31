"""The two search models in a program of their own, so that not each process has to load them:

    python -m uvicorn app.processing.model_service:app --port 8080

Texts in, numbers out. It knows no users, rights or database, keeps nothing and writes no text into
its log. It is only reachable from the other containers. `ask` is the other side of it: a process
with `MODELS_URL` uses it instead of its own models. When the service is away, the search works with
words only, as without the files of the models."""

import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from app.core.config import get_settings

log = logging.getLogger(__name__)
MOST = 256  # texts or pairs of one request
LONGEST = 60  # seconds for one answer: a background job can wait behind others
SOON = 10  # seconds for what a person waits for
PAUSE = 5  # seconds without asking again after it was away, so that not each search waits for it
# Not through a proxy, which Docker can set in all containers.
_line = build_opener(ProxyHandler({}))
_away_until = 0.0


def ask(path: str, body: dict, timeout: float = SOON) -> bytes | None:
    """None: it is away or too busy"""
    global _away_until
    if time.monotonic() < _away_until:
        return None
    url = get_settings().models_url.rstrip("/") + path
    data = json.dumps(body).encode()
    request = Request(url, data, {"Content-Type": "application/json"})  # noqa: S310
    try:
        with _line.open(request, timeout=timeout) as answer:
            return answer.read()
    except HTTPError as e:
        if e.code != 503:  # that is only that it is busy
            log.error("The search models answered with %s", e.code)
        return None
    except (URLError, OSError) as e:
        log.warning("The search models are away, so the search uses words only: %s", e)
        _away_until = time.monotonic() + PAUSE
        return None


@asynccontextmanager
async def _start(_: FastAPI):
    from app.processing import embedding, reranking

    # Each uses 2 threads, see `_load`. The files are read now and not at the first search.
    at_once = max(1, (os.cpu_count() or 2) // 4)
    for model in (embedding, reranking):
        model._lock = threading.BoundedSemaphore(at_once)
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
    from app.processing import embedding

    if (found := embedding.encode(body.texts, query=body.query)) is None:
        raise HTTPException(503)
    return Response(found.astype("<f4").tobytes(), media_type="application/octet-stream")


@app.post("/rank")
def rank(body: Pairs) -> list[float]:
    from app.processing import reranking

    if (found := reranking.scores(body.pairs)) is None:
        raise HTTPException(503)
    return found
