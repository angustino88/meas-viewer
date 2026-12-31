"""The two search models in a program of their own, so that not each process has to load them:

    python -m uvicorn app.processing.model_service:app --port 8080

Texts in, numbers out. It knows no users, rights or database, keeps nothing and writes no text into
its log. It is only reachable from the other containers: a process with `MODELS_URL` asks it with
model_client.py, instead of its own models."""

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from app.processing import embedding, reranking

MOST = 256  # texts or pairs of one request


@asynccontextmanager
async def _start(_: FastAPI):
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
    if (found := embedding.encode(body.texts, query=body.query)) is None:
        raise HTTPException(503)
    return Response(found.astype("<f4").tobytes(), media_type="application/octet-stream")


@app.post("/rank")
def rank(body: Pairs) -> list[float]:
    if (found := reranking.scores(body.pairs)) is None:
        raise HTTPException(503)
    return found
