"""Gives each request a number, which is in each line that the server writes about it, and in the
answer. When something goes wrong, people see the number and can tell it to an administrator, who
finds the reason with it:

    docker compose logs backend | grep <number>

nginx gives the number (`X-Request-ID`, see infra/nginx), so it is in its log too. It also measures
how long the answers take, see metrics.py.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

from app.core import metrics

log = logging.getLogger(__name__)

SLOW = 10  # seconds until an answer begins
SHOWN = 8  # letters of the number that people see. Enough to find it
_GIVEN = re.compile(r"[A-Za-z0-9-]{8,64}")  # anybody can send one, and it goes into the log
_number: ContextVar[str] = ContextVar("request", default="-")
FORMAT = "%(asctime)s %(levelname)s [%(request)s] %(name)s: %(message)s"


class _Numbered(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request = _number.get()
        return True


def set_up_log() -> None:
    logging.basicConfig(level=logging.INFO, format=FORMAT)
    for handler in logging.getLogger().handlers:
        handler.addFilter(_Numbered())


def _number_of(scope) -> str:
    given = next((v for k, v in scope["headers"] if k == b"x-request-id"), b"").decode("latin-1")
    return given if _GIVEN.fullmatch(given) else uuid.uuid4().hex


class Tracing:
    """Not a BaseHTTPMiddleware: that one would stand between an upload or a download and its
    endpoint."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        number, begin, status = _number_of(scope), time.perf_counter(), 0
        before = _number.set(number)

        async def answer(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                self._note(scope, status, time.perf_counter() - begin)
                headers = [*message.get("headers", ()), (b"x-request-id", number.encode())]
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, answer)
        except Exception:
            log.exception("%s %s failed", scope["method"], scope["path"])
            if status:
                raise  # a part of the answer is on its way, so the connection has to break
            said = "Something went wrong on the server. If it happens again, tell an administrator "
            said += f"the number {number[:SHOWN]}."
            kind, body = (b"content-type", b"application/json"), json.dumps({"detail": said})
            await answer({"type": "http.response.start", "status": 500, "headers": [kind]})
            await answer({"type": "http.response.body", "body": body.encode()})
        finally:
            _number.reset(before)

    def _note(self, scope, status: int, seconds: float) -> None:
        # The path as in the code, such as /measurements/{id}: without names and IDs
        route = getattr(scope.get("route"), "path", None) or "other"
        metrics.note_request(scope["method"], route, status, seconds)
        if seconds > SLOW:
            log.warning("%s %s took %.1f s (%s)", scope["method"], route, seconds, status)
