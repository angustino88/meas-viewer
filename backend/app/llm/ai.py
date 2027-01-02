"""Asks the AI endpoint, if there is one.

It is addressed in the format of the chat completions of OpenAI, which most servers for own models
understand. What it answers is never trusted: it has to fit a schema here, and whoever asks checks
each value again.
"""

import http.client
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.tls import tls_context
from app.domain.models import AiWay, Team, User
from app.llm import ai_tokens, ai_usage
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

MOST_BYTES = 4_000_000  # of an answer
TRIES, PAUSE = 5, 15  # in the background, when the AI is busy with other questions, in seconds
# Each question keeps a thread of the API waiting, and the other requests need some too.
_free = threading.BoundedSemaphore(8)
_THOUGHTS = re.compile(r"<think>.*?</think>", re.DOTALL)
_OBJECT = re.compile(r'\{\s*["}]')  # where one begins in JSON, and not something like {S1}
_JSON = json.JSONDecoder(strict=False)  # small models write real line breaks into their texts


def _strict(schema: dict) -> None:
    """Servers that enforce a schema want every field in it, and no others."""
    schema["additionalProperties"] = False
    schema["required"] = list(schema["properties"])
    for x in schema["properties"].values():
        x.pop("default", None)


class Unreadable(ServiceError):
    """The AI has answered, but not what it was asked for. Another try can help, best when it is
    told `why`, which has nothing of what it wrote."""

    def __init__(self, why: str):
        super().__init__(502, "The AI returned an invalid response. Try again.")
        self.why = why


class Slow(ServiceError):
    """There was no answer in time. Mostly the next one comes as fast as always."""


class Answer(BaseModel):
    """Without an enforced schema, a model can forget a field that has a default, or add one."""

    model_config = ConfigDict(json_schema_extra=_strict)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key and the names of the signals only go to the addresses in the settings."""

    def redirect_request(self, *_args):
        return None


@dataclass(frozen=True)
class Asker:
    """For the report of the administrators, the limits, and the token"""

    user_id: str
    kind: Literal["search", "vehicle", "find", "assistant"]
    cookie: str = field(default="", repr=False)  # opens the personal token
    token: AiWay = AiWay.OWN  # whose is used. Nothing falls back to another one
    team_id: str = ""  # of the person. It pays for the token of Meadas


class Payer:
    """What `llm` has to ask others about the teams, see services/ai_payer.py"""

    def prices(self, db: Session, asker: Asker, model: str) -> tuple[int, int]:
        """For 1 million tokens, sent and received. Refuses when a limit is reached."""
        raise NotImplementedError

    def paid(self, team_id: str) -> None:
        raise NotImplementedError

    def refused(self, team_id: str) -> None:
        """The AI has not taken the token of this team."""
        raise NotImplementedError

    def accepted(self, team_id: str) -> None:
        """It takes it again."""
        raise NotImplementedError


payer = Payer()  # so a program that forgets it asks nothing that nobody pays


def asker(user: User, kind: str) -> Asker:
    # Without a cookie, this is no request of a browser but work in the background. It only begins
    # when this person does not use a personal token, see `ai_tokens.token_of`, and is finished with
    # the one of the team also when the person chooses a personal one meanwhile.
    token = ai_tokens.token_of(user) if user.cookie else ai_tokens.shared_by(user) or AiWay.OWN
    return Asker(user.id, kind, user.cookie, token, user.in_team.team_id if user.in_team else "")


@dataclass(frozen=True)
class _Access:
    key: str = field(repr=False)
    model: str
    address: str
    token: AiWay = AiWay.SERVER
    sign_in: bool = False  # with GitHub, for Copilot
    prices: tuple[int, int] = (0, 0)  # for 1 million tokens, sent and received
    team_id: str = ""
    was_refused: bool = False  # the one of the team, before this question


def _access(asker: Asker | None) -> _Access:
    if asker and asker.token == AiWay.OWN:
        own = ai_tokens.own(asker.cookie)
        return _Access(own.token, own.model, own.address, AiWay.OWN, own.sign_in)
    if asker and asker.token == AiWay.TEAM:
        with session_scope() as db:
            team = db.get_one(Team, asker.team_id)
            x, refused = ai_tokens.of_team(team), team.ai_refused_at is not None
        return _Access(
            x.token, x.model, x.address, AiWay.TEAM, team_id=asker.team_id, was_refused=refused
        )
    if (server := ai_tokens.of_server()) is None:
        raise ServiceError(409, "The Meadas token is not available. Enter your personal token.")
    found = (0, 0)
    if asker:
        with session_scope() as db:
            _check_day(db, asker)
            found = payer.prices(db, asker, server.model)
    key = get_settings().ai_api_key.get_secret_value()
    return _Access(key, server.model, server.address, prices=found)


def _check_day(s: Session, asker: Asker) -> None:
    most = get_settings().ai_day_tokens
    if not most or ai_usage.ai_today(s, asker.user_id) < most:
        return
    also = "enter a personal token under your name, or " if ai_tokens.for_own() else ""
    raise ServiceError(
        429,
        f"You have reached the daily limit of {most:,} tokens of the Meadas token. To continue, "
        f"{also}wait until tomorrow (00:00 UTC).",
    )


def check(token: str, model: str, at: ai_tokens.Endpoint, whose: AiWay = AiWay.OWN) -> None:
    """Asks a very short question, to see whether the AI takes this token and this model. It is the
    one of a person, or of a team."""
    access = _Access(token, model or at.model, at.address, whose, at.sign_in)
    messages = [
        {"role": "system", "content": "You answer with one word."},
        {"role": "user", "content": "Answer only: OK"},
    ]
    body = {"model": access.model, "messages": messages}
    if most := get_settings().ai_max_tokens:
        body["max_tokens"] = most
    with _place():
        _asked(body, access)


@contextmanager
def _place():
    if not _free.acquire(blocking=False):
        raise ServiceError(503, "The AI is busy with other questions. Try again in a moment.")
    try:
        yield
    finally:
        _free.release()


def available() -> bool:
    """Whether there is one that people can ask, with the token of the server or an own one"""
    return bool(ai_tokens.endpoints())


def patiently(work: Callable[[], None], what: str) -> None:
    """In the background, when nobody waits for it: tries it again while the AI is busy with the
    questions of others. When it cannot be done, everything stays as it is."""
    for n in range(TRIES):
        try:
            return work()
        except ServiceError as e:
            if e.status != 503 or n == TRIES - 1:
                return log.info("The AI could not %s: %s", what, e)
            time.sleep(PAUSE)
        except Exception:
            return log.exception("The AI could not %s", what)


def with_schema(text: str, answer: type[Answer]) -> str:
    """Some servers do not enforce the schema, and all models do better when they also read it."""
    schema = json.dumps(answer.model_json_schema())
    return f"{text}\n\nAnswer only with JSON of this schema:\n{schema}"


def ask[T: Answer](
    instructions: str,
    question: str,
    answer: type[T],
    asker: Asker | None,
    seconds: float = 0,
    schema_told: bool = False,
) -> T:
    """Without an asker it is not counted, see check_ai.py. `seconds`: for a long answer, if this
    is more than others have. `schema_told`: the text has it already, see `with_schema`."""
    if not available():
        raise ServiceError(404, "No AI is set up on this server.")
    access = _access(asker)
    schema = answer.model_json_schema()
    rules = instructions if schema_told else with_schema(instructions, answer)
    enforced = {
        "type": "json_schema",
        "json_schema": {"name": "answer", "strict": True, "schema": schema},
    }
    body = {
        "model": access.model,
        "response_format": enforced,
        "messages": [
            {"role": "system", "content": rules},
            {"role": "user", "content": question},
        ],
    }
    if most := get_settings().ai_max_tokens:
        body["max_tokens"] = most
    with _place():
        start, said, failed = time.monotonic(), b"", True
        try:
            said = _asked(body, access, seconds)
            result = _read(said, answer)
            failed = False
            return result
        finally:
            took = time.monotonic() - start
            _count(said, failed, took, answer.__name__.strip("_"), asker, access)


def ask_twice[T: Answer](
    rules: str,
    question: str,
    answer: type[T],
    asker: Asker,
    seconds: float = 0,
    schema_told: bool = False,
) -> T:
    """Small models now and then write something that cannot be read, and every AI now and then
    takes too long. An analysis of many steps should not end with that, so there is a second try."""
    try:
        return ask(rules, question, answer, asker, seconds, schema_told)
    except Unreadable as e:
        question += (
            f"\n\nYour last answer to this could not be read: {e.why}. Answer again, only with one "
            "JSON object of the schema, and with no words before or after it."
        )
    except Slow:
        pass
    log.warning("The AI is asked a second time")
    return ask(rules, question, answer, asker, seconds, schema_told)


def _asked(body: dict, access: _Access, seconds: float = 0) -> bytes:
    try:
        return _answer_to(body, access, max(seconds, get_settings().ai_timeout))
    except _Refused as e:
        # Some endpoints repeat the key, or a part of it, in their answer.
        private = access.token != AiWay.SERVER
        text = "(not shown, because of the token)" if private else repr(e.text)
        log.warning("The AI endpoint answered %s: %s", e.code, text)
        reasons = _REASONS | _REASONS_OF.get(access.token, {})
        if access.sign_in:
            reasons |= _REASONS_COPILOT
        if access.token == AiWay.TEAM and e.code in (401, 402, 403):
            if access.team_id:
                payer.refused(access.team_id)
            else:  # a manager has only tried it
                reasons = {k: x.removesuffix(f" {_IN_TEAM}") for k, x in reasons.items()}
        raise ServiceError(502, reasons.get(e.code, f"The AI reported an error ({e.code}).")) from e
    except TimeoutError as e:
        raise Slow(504, "The AI took too long to answer.") from e
    except (OSError, http.client.HTTPException) as e:  # also URLError
        log.warning("The AI endpoint cannot be reached: %s", e)
        if isinstance(getattr(e, "reason", None), TimeoutError):
            raise Slow(504, "The AI took too long to answer.") from e
        raise ServiceError(502, "The AI cannot be reached.") from e


_REASONS = {
    400: "The AI did not accept the question. It may be too long for this model. "
    "Contact an administrator.",
    401: "The AI refused the key of this server. Contact an administrator.",
    403: "The AI refused the key of this server. Contact an administrator.",
    404: "The AI does not recognize this address or model. Contact an administrator.",
    429: "The AI has too many questions at the moment. Try again later.",
}


_CHANGE = "Change it under your name."
_REASONS_OWN = {
    # Some AIs also say this about a wrong token.
    400: "The AI did not accept the question. Your personal token or the model may be wrong, "
    "or the question may be too long for this model.",
    401: f"The AI refused your personal token. {_CHANGE}",
    402: f"Your personal token has no credit left. {_CHANGE}",
    403: f"The AI refused your personal token, or it may not use this model. {_CHANGE}",
    404: f"The AI does not recognize this model, or your personal token may not use it. {_CHANGE}",
    429: "The limit of your personal token is reached. Try again later.",
}

_IN_TEAM = "Your managers have been notified."
_REASONS_TEAM = {
    400: "The AI did not accept the question. It may be too long for the model of your team.",
    401: f"The AI refused your team token. {_IN_TEAM}",
    402: f"Your team token has no credit left. {_IN_TEAM}",
    403: f"The AI refused your team token, or it may not use this model. {_IN_TEAM}",
    404: "The AI does not recognize the model of your team, or the team token may not use it. "
    "Contact a manager of your team.",
    429: "The limit of your team token is reached. Try again later.",
}
_REASONS_OF = {AiWay.OWN: _REASONS_OWN, AiWay.TEAM: _REASONS_TEAM}

_REASONS_COPILOT = {
    400: "GitHub Copilot did not accept the question. It may be too long for this model.",
    401: "GitHub no longer accepts your sign-in. Sign in again under your name.",
    402: "You have used up what your plan of GitHub Copilot includes. Select another AI under your "
    "name, or check your plan on GitHub.",
    403: "Your GitHub account may not use GitHub Copilot here. It needs a plan with Copilot "
    "that also allows other tools. Try another account, or ask who manages your plan.",
    404: f"GitHub Copilot does not recognize this model, or your plan does not have it. {_CHANGE}",
    429: "GitHub Copilot has had too many of your questions. Try again later.",
}


def _answer_to(body: dict, access: _Access, seconds: float) -> bytes:
    """Not every server knows all settings, so the question is asked again without them."""
    while True:
        try:
            return _post(body, access, seconds)
        except _Refused as e:
            # Which one means "I do not know response_format" depends on the server.
            if e.code not in (400, 422, 500, 501):
                raise
            if "max_tokens" in body and "max_completion_tokens" in e.text:
                body = {**body, "max_completion_tokens": body["max_tokens"]}
                del body["max_tokens"]
            elif "response_format" in body:
                log.info("The AI refused the question with a schema, so it is asked without one")
                body = {k: v for k, v in body.items() if k != "response_format"}
            else:
                raise


MOST_TOKENS = 100_000_000  # of one question. More is a mistake of the endpoint


def _count(
    said: bytes, failed: bool, seconds: float, name: str, asker: Asker | None, access: _Access
) -> None:
    """The tokens of each question, to see what it costs. An answer that cannot be read has cost
    some too. The log does not say who asked, and nothing says what was asked."""
    asked = answered = uncounted = 0
    try:
        used = json.loads(said)["usage"]
        both = int(used["prompt_tokens"]), int(used["completion_tokens"])
        if not all(0 <= n <= MOST_TOKENS for n in both):
            raise ValueError
        asked, answered = both
        tokens = f"{asked} + {answered} tokens"
    except ValueError, KeyError, TypeError, OverflowError:
        uncounted = int(bool(said))
        tokens = "the endpoint does not say the tokens" if said else "no answer"
    log.info("AI question %s: %s, %.1f s%s", name, tokens, seconds, ", failed" * failed)
    if asker is None:
        return
    sent, received = access.prices
    cost = (asked * sent + answered * received + 500_000) // 1_000_000
    try:
        ai_usage.count_ai(
            asker.user_id,
            asker.kind,
            access.model,
            access.token,
            asker.team_id,
            cost,
            failed=int(failed),
            uncounted=uncounted,
            prompt_tokens=asked,
            answer_tokens=answered,
            seconds=seconds,
        )
        if access.was_refused and not failed:
            payer.accepted(access.team_id)
        if cost and asker.team_id:
            payer.paid(asker.team_id)
    except SQLAlchemyError:
        log.exception("A question to the AI was not counted")  # but it is answered


class _Refused(Exception):
    def __init__(self, e: urllib.error.HTTPError):
        self.code = e.code
        try:
            self.text = e.read(1000).decode("utf-8", "replace")
        except OSError:
            self.text = ""
        super().__init__(e.code)


def _post(body: dict, access: _Access, seconds: float) -> bytes:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if access.key:
        headers["Authorization"] = f"Bearer {access.key}"
    request = urllib.request.Request(
        f"{access.address}/chat/completions", json.dumps(body).encode(), headers
    )
    # HTTPS_PROXY and NO_PROXY count here, as for the login.
    # But not for the container of Copilot: Docker can set a proxy for everything.
    beside = access.sign_in and access.address.startswith("http://")
    opener = urllib.request.build_opener(
        _NoRedirect,
        urllib.request.HTTPSHandler(context=tls_context()),
        *([urllib.request.ProxyHandler({})] if beside else []),
    )
    try:
        with opener.open(request, timeout=seconds) as response:
            return response.read(MOST_BYTES)
    except urllib.error.HTTPError as e:
        raise _Refused(e) from e


def _read[T: Answer](said: bytes, answer: type[T]) -> T:
    reason = None
    try:
        choice = json.loads(said)["choices"][0]
        reason = choice.get("finish_reason")
        text = _THOUGHTS.sub("", choice["message"]["content"] or "")
        # Without an enforced schema, there can be words or ``` around it, or a second object: a
        # step that the AI guesses before it knows the result of the first one.
        if not (begin := _OBJECT.search(text)):
            raise ValueError(f"no JSON in {len(text)} characters")
        return answer.model_validate_json(json.dumps(_JSON.raw_decode(text, begin.start())[0]))
    except (ValueError, LookupError, TypeError, AttributeError, RecursionError) as e:
        why = _why(e)
        log.warning(
            "The answer of the AI cannot be read (%s; finish_reason: %.40r)", why, str(reason)
        )
        if reason == "length":
            raise ServiceError(
                502,
                "The answer of the AI was cut off, because it was too long. Contact an "
                "administrator.",
            ) from e
        raise Unreadable(why) from e


def _why(e: Exception) -> str:
    """For the log and for the AI. It never repeats what the AI wrote, only where the mistake is."""
    if isinstance(e, ValidationError):
        wrong = e.errors(include_url=False, include_context=False, include_input=False)
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in wrong[:3])
    if isinstance(e, json.JSONDecodeError):
        return f"no valid JSON: {e.msg}"
    return str(e) if type(e) is ValueError else type(e).__name__
