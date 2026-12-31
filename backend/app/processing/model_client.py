"""Asks the program with the search models, see model_service.py. When it is away, the search works
with words only, as without the files of the models."""

import json
import logging
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from app.core.config import get_settings

log = logging.getLogger(__name__)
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
