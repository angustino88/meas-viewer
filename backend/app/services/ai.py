"""Asks the AI endpoint of the company, if there is one.

It is addressed in the format of the chat completions of OpenAI, which most servers for own models
understand. What it answers is never trusted: it has to fit a schema here, and whoever asks checks
each value again.
"""

import http.client
import json
import logging
import re
import threading
import urllib.error
import urllib.request

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import get_settings
from app.services.auth import tls_context
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

MOST_BYTES = 4_000_000  # of an answer
# Each question keeps a thread of the API waiting, and the other requests need some too.
_free = threading.BoundedSemaphore(8)
_THOUGHTS = re.compile(r"<think>.*?</think>", re.DOTALL)


def _strict(schema: dict) -> None:
    """Servers that enforce a schema want every field in it, and no others."""
    schema["additionalProperties"] = False
    schema["required"] = list(schema["properties"])
    for x in schema["properties"].values():
        x.pop("default", None)


class Answer(BaseModel):
    """Without an enforced schema, a model can forget a field that has a default, or add one."""

    model_config = ConfigDict(json_schema_extra=_strict)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key and the names of the signals only go to the address in the settings."""

    def redirect_request(self, *_args):
        return None


def available() -> bool:
    return bool(get_settings().ai_base_url)


def ask[T: Answer](instructions: str, question: str, answer: type[T]) -> T:
    if not available():
        raise ServiceError(404, "No AI is set up on this server.")
    schema = answer.model_json_schema()
    # The schema is in the text too: some servers do not enforce it, and all models do better.
    rules = f"{instructions}\n\nAnswer only with JSON of this schema:\n{json.dumps(schema)}"
    body = {
        "model": get_settings().ai_model,
        "messages": [
            {"role": "system", "content": rules},
            {"role": "user", "content": question},
        ],
    }
    enforced = {
        "type": "json_schema",
        "json_schema": {"name": "answer", "strict": True, "schema": schema},
    }
    if not _free.acquire(blocking=False):
        raise ServiceError(503, "The AI is busy with other questions. Try again in a moment.")
    try:
        try:
            said = _post({**body, "response_format": enforced})
        except urllib.error.HTTPError as e:
            # Which one means "I do not know response_format" depends on the server.
            if e.code not in (400, 422, 500, 501):
                raise
            log.info("The AI refused the question with a schema, so it is asked without one")
            said = _post(body)
    except urllib.error.HTTPError as e:
        log.warning("The AI endpoint answered %s: %s", e.code, _start_of(e))
        raise ServiceError(
            502, _REASONS.get(e.code, f"The AI reported an error ({e.code}).")
        ) from e
    except TimeoutError as e:
        raise ServiceError(504, "The AI took too long to answer.") from e
    except (OSError, http.client.HTTPException) as e:  # also URLError
        log.warning("The AI endpoint cannot be reached: %s", e)
        if isinstance(getattr(e, "reason", None), TimeoutError):
            raise ServiceError(504, "The AI took too long to answer.") from e
        raise ServiceError(502, "The AI cannot be reached.") from e
    finally:
        _free.release()
    return _read(said, answer)


_REASONS = {
    400: "The AI did not accept the question. Perhaps it is too long for this model. "
    "Tell an administrator.",
    401: "The AI refused the key of this server. Tell an administrator.",
    403: "The AI refused the key of this server. Tell an administrator.",
    404: "The AI does not know this address or model. Tell an administrator.",
    429: "The AI has too many questions at the moment. Try again later.",
}


def _post(body: dict) -> bytes:
    s = get_settings()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key := s.ai_api_key.get_secret_value():
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        f"{s.ai_base_url.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
    )
    # HTTPS_PROXY and NO_PROXY count here, as for the login.
    opener = urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=tls_context())
    )
    with opener.open(request, timeout=s.ai_timeout) as response:
        return response.read(MOST_BYTES)


def _start_of(e: urllib.error.HTTPError) -> str:
    try:
        return repr(e.read(300))
    except OSError:
        return "(no text)"


def _read[T: Answer](said: bytes, answer: type[T]) -> T:
    try:
        choice = json.loads(said)["choices"][0]
        text = _THOUGHTS.sub("", choice["message"]["content"])
        # Without an enforced schema, there can be words or ``` around it.
        return answer.model_validate_json(text[text.index("{") : text.rindex("}") + 1])
    except (ValueError, KeyError, IndexError, TypeError) as e:  # ValidationError is a ValueError
        cut = '"finish_reason":"length"' in said.decode("utf-8", "replace").replace(" ", "")
        kind = "wrong fields" if isinstance(e, ValidationError) else type(e).__name__
        log.warning("The answer of the AI cannot be read (%s, cut off: %s)", kind, cut)
        raise ServiceError(
            502,
            "The answer of the AI was cut off, because it was too long."
            if cut
            else "The AI gave an answer that cannot be read. Try again.",
        ) from e
