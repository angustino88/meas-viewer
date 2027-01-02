"""Works on the questions to the assistant, so that people can close the browser meanwhile.

Threads do one step after the other, see `advance` in loop.py. With `ASSISTANT_CONTAINERS`, they
are in containers of their own, `python -m app.agent.runner`, so that the questions do not make the
recordings of other people slow. Without them, such as during development, they are in each process
of the API. They are not in a worker: a step mostly waits for the AI, and it can wait for a job, for
which a worker has to be free.

The table with the questions says what there is to do, so nothing is lost at a restart, and nobody
has to tell a container about a new question: `pick_up` finds those on which nobody works. That two
processes take the same one does no harm, because `advance` lets only one do a step.

A question that uses an own token is not done here. Only the browser of this person can open the
token, see app/llm/ai_tokens.py, so the browser asks for each step.
"""

import logging
import signal
import threading
import time
from datetime import timedelta
from pathlib import Path
from queue import SimpleQueue

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.agent import asking, loop, runs
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.tls import tls_context
from app.domain.models import AiWay, Analysis, AnalysisState, Measurement, Status, User, utcnow
from app.llm import ai_tokens
from app.services import roles, server_state
from app.services.errors import ServiceError
from app.services.workspaces import Access
from app.storage.check import check_mounted
from app.storage.local import get_storage

log = logging.getLogger(__name__)

SOON = 1.5  # seconds, while signals are read or the AI is busy
LOOK = 15  # seconds between two looks for what nobody works on
SIGN = 30  # seconds between two signs of life, see services/server_state.py
LEFT = timedelta(seconds=30)  # after so long without a change, nobody works on it
NOW = 1  # the same for a container of its own, which has to find each new question this way
MOST_LOST = 3  # steps during which the server has stopped. Perhaps the question is the reason

_due: SimpleQueue[str] = SimpleQueue()
_here: set[str] = set()  # what this process has in the queue, or is working on
_steps: set[str] = set()  # of these, what has a step at this moment
_threads: list[threading.Thread] = []
_lock = threading.Lock()
_alone = False  # this is a container of its own
ALIVE = Path("/tmp/assistant-alive")  # changed at each look, for the health check of the container


def possible(user: User) -> bool:
    """Whether the server can work on what this person asks now"""
    return get_settings().ai_background > 0 and ai_tokens.token_of(user) != AiWay.OWN


def here() -> bool:
    """Whether this process works on questions"""
    return get_settings().ai_background > 0 and (_alone or not get_settings().assistant_containers)


def begin(a: Analysis) -> None:
    """After the commit. A container finds it by itself."""
    if here() and a.state == AnalysisState.RUNNING and runs.in_background(a):
        _take(a.id)


def _take(analysis_id: str) -> None:
    with _lock:
        if analysis_id in _here:
            return
        _here.add(analysis_id)
        while len(_threads) < get_settings().ai_background:
            # Daemons: the server does not wait for the AI when it stops.
            thread = threading.Thread(target=_work, name="assistant", daemon=True)
            _threads.append(thread)
            thread.start()
    _due.put(analysis_id)


def _work() -> None:
    while True:
        analysis_id = _due.get()
        try:
            again = _step(analysis_id)
        except Exception:
            log.exception("The work on analysis %s has stopped", analysis_id)
            again = None  # `pick_up` tries it later
        # To the end of the queue, so that all questions go on
        if again is None:
            with _lock:
                _here.discard(analysis_id)
        elif again:
            timer = threading.Timer(SOON, _due.put, (analysis_id,))
            timer.daemon = True
            timer.start()
        else:
            _due.put(analysis_id)


def _step(analysis_id: str) -> bool | None:
    """Returns whether the next one should wait a moment, or None when there is nothing to do."""
    with session_scope() as s:
        a = s.get(Analysis, analysis_id)
        if a is None or a.state != AnalysisState.RUNNING or not runs.in_background(a):
            return None
        if a.busy_until and a.busy_until > utcnow():
            return None  # another process works on it
        try:
            user, m = _allowed(s, a)
        except ServiceError as e:
            loop.fail(s, a.id, e.message)
            return None
        _steps.add(analysis_id)
        try:
            return loop.advance(s, user, m, a, get_storage())
        finally:
            _steps.discard(analysis_id)


def _allowed(s: Session, a: Analysis) -> tuple[User, Measurement]:
    """Checked again with each step, as for a request: it can have changed since the question."""
    user, m = s.get_one(User, a.user_id), s.get_one(Measurement, a.measurement_id)
    if not user.active:
        raise ServiceError(403, "The person who asked can no longer sign in.")
    roles.need(user, roles.Feature.AI)
    if m.status != Status.READY:
        raise ServiceError(409, "The recording was deleted, or is being read again.")
    if not Access(s, user).can_open(m):
        raise ServiceError(403, "The person who asked no longer has access to this recording.")
    return user, m


def pick_up(left: timedelta = LEFT) -> None:
    """Goes on with questions on which nobody works, such as after a restart, or when nobody has
    answered what the assistant wanted to know. `left`: after so long without a change"""
    if not here():
        return
    now = utcnow()
    with session_scope() as s:
        rows = s.execute(
            select(Analysis.id, Analysis.busy_until, Analysis.context)
            .where(
                Analysis.state == AnalysisState.RUNNING,
                Analysis.context["background"].as_boolean(),
                Analysis.updated_at <= now - left,
                or_(Analysis.busy_until.is_(None), Analysis.busy_until < now),
            )
            .order_by(Analysis.updated_at)
            .limit(100)
        ).all()
        found = [i for i, busy, context in rows if busy is None or _after_a_stop(s, i, context)]
        waiting = s.scalars(
            select(Analysis)
            .where(
                Analysis.state == AnalysisState.ASKING,
                Analysis.context["background"].as_boolean(),
                Analysis.updated_at < now - asking.WAIT,
            )
            .limit(100)
        ).all()
        for a in waiting:
            try:
                if loop.not_answered(s, a):
                    found.append(a.id)
            except ServiceError:  # just now, somebody has answered
                s.rollback()
    for i in found:
        _take(i)


def _after_a_stop(s: Session, analysis_id: str, context: dict) -> bool:
    """The process that did a step is gone. A question that stops the server again and again must
    not go on for ever. Returns False if another process was faster, or if it does not go on."""
    lost = context.get("lost", 0) + 1
    mine = s.execute(
        update(Analysis)
        .where(Analysis.id == analysis_id, Analysis.busy_until < utcnow())
        .values(busy_until=None, context={**context, "lost": lost}),
        execution_options={"synchronize_session": False},
    ).rowcount
    s.commit()
    if mine and lost >= MOST_LOST:
        loop.fail(s, analysis_id, "The server stopped several times while it worked on this.")
        return False
    return bool(mine)


def run(stop: threading.Event) -> None:
    """In each process that works on questions, as long as it runs"""
    signed = -SIGN
    while not stop.wait(NOW if _alone else LOOK):
        try:
            pick_up(timedelta(0) if _alone else LEFT)
            if _alone:
                ALIVE.touch()
                if time.monotonic() > signed + SIGN:
                    server_state.give_sign(server_state.Part.ASSISTANT)
                    signed = time.monotonic()
        except Exception:
            log.exception("Could not look for questions to the assistant")


def leave() -> None:
    """The server stops as planned. The next one does the steps of this moment again, at once."""
    if not (now := list(_steps)):
        return
    with session_scope() as s:
        s.execute(
            update(Analysis).where(Analysis.id.in_(now)).values(busy_until=None),
            execution_options={"synchronize_session": False},
        )


def main() -> None:
    """A container of its own"""
    global _alone
    _alone = True
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
    # As for the API: it is better noticed now than with the first question.
    get_settings().check_ai()
    get_settings().check_jira()
    get_settings().check_tokens()
    tls_context()
    check_mounted()
    stop = threading.Event()
    for x in (signal.SIGTERM, signal.SIGINT):
        signal.signal(x, lambda *_: stop.set())
    if not here():
        log.info("Without AI_BACKGROUND, only the browser asks for each step.")
    run(stop)
    leave()


if __name__ == "__main__":
    main()
