"""Whether each part of the server works: for the administrators in the tool, for their
notifications, and for a monitoring system, see core/metrics.py.

`look` asks all parts. What the API cannot ask gives a sign of life in the table `server_signs`:
the clock with each round of `reconcile`, the containers of the assistant, and the backup.

`watch` looks once a minute and tells the administrators what has not worked for a few minutes. It
runs in the processes of the API and not in a worker, because it has to notice when these are gone.
When the API itself or its database is gone, only somebody outside can notice: `/api/ready`.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from urllib.request import ProxyHandler, build_opener

import redis
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Job, JobState, Measurement, ServerProblem, ServerSign, utcnow
from app.llm import ai
from app.services import jobs, notifications, roles
from app.services.cleanup import used_percent
from app.services.notifications import Topic

log = logging.getLogger(__name__)

EVERY = timedelta(seconds=55)  # between two looks of all processes together
SILENT = timedelta(minutes=5)  # without a sign of life
SILENT_BUSY = timedelta(minutes=30)  # the same while the worker with the clock has long jobs
WAITS_LONG = timedelta(minutes=15)  # a job that nobody has begun
LATE = timedelta(hours=6)  # for a backup that has not ended
TELL_AFTER = timedelta(minutes=3)  # a restart is not worth a message
TELL_AGAIN = timedelta(days=1)  # while it still does not work
ANSWER = 2  # seconds
FULL, NEARLY_FULL = 95, 80  # percent of the connections to the database
FAILED_DAYS, FAILED_MOST = 7, 20


class Part(StrEnum):
    CLOCK = "clock"
    HEAVY = "heavy"
    LIGHT = "light"
    REDIS = "redis"
    DATABASE = "database"
    DISK = "disk"
    BACKUP = "backup"
    ASSISTANT = "assistant"
    MODELS = "models"


class State(StrEnum):
    GOOD = "good"
    WARNING = "warning"  # to look at, but everything works
    BAD = "bad"  # the administrators are told
    OFF = "off"  # not set up


# What does not work, for the title of the notification
TITLES = {
    Part.CLOCK: "The clock of the server has stopped",
    Part.HEAVY: "New recordings are not read",
    Part.LIGHT: "Signals are not prepared",
    Part.REDIS: "The queue of the server is away",
    Part.DATABASE: "The database has no free connections",
    Part.DISK: "The disk of the server is full",
    Part.BACKUP: "The backup is not working",
    Part.ASSISTANT: "The AI Assistant has stopped",
    Part.MODELS: "The search in the knowledge only finds exact words",
}


@dataclass
class Look:
    part: Part
    state: State
    text: str
    at: datetime | None = None  # the last sign of life


@dataclass
class Queue:
    """How many jobs of a worker wait and run now"""

    name: str
    waiting: int = 0
    running: int = 0
    oldest: datetime | None = None  # the one that waits longest


def give_sign(part: Part, error: str = "", next_at: datetime | None = None) -> None:
    with session_scope() as s:
        _sign(s, part, error, next_at)


def _sign(s: Session, part: str, error: str = "", next_at: datetime | None = None) -> None:
    values = {"at": utcnow(), "error": error, "next_at": next_at}
    if s.execute(update(ServerSign).where(ServerSign.part == part).values(**values)).rowcount:
        return
    try:
        with s.begin_nested():
            s.add(ServerSign(part=part, **values))
    except IntegrityError:
        pass  # another process had the same idea at the same moment


# ---------------------------------------------------------------- looking


def queues(s: Session) -> dict[str, Queue]:
    """A job whose worker has disappeared does not count as running."""
    found = {q: Queue(q) for q in ("heavy", "light", "checks")}
    alive = utcnow() - jobs.LOST_AFTER
    for kind, state, count, oldest in s.execute(
        select(Job.kind, Job.state, func.count(), func.min(Job.created_at))
        .where(
            (Job.state == JobState.QUEUED)
            | ((Job.state == JobState.RUNNING) & (Job.heartbeat_at > alive))
        )
        .group_by(Job.kind, Job.state)
    ):
        q = found[jobs.queue_for(kind)]
        if state == JobState.RUNNING:
            q.running += count
            continue
        q.waiting += count
        if kind != "delete":  # it waits until nobody works on the recording any more
            q.oldest = min(filter(None, (q.oldest, oldest)))
    return found


def look(s: Session, there: dict[str, Queue] | None = None) -> list[Look]:
    there = there or queues(s)
    signs = {x.part: x for x in s.scalars(select(ServerSign))}
    celery = get_settings().job_backend == "celery"
    return [
        _worker(Part.HEAVY, there["heavy"], "worker-heavy"),
        _worker(Part.LIGHT, there["light"], "worker-light"),
        _clock(signs.get(Part.CLOCK), there["light"]) if celery else _inside(Part.CLOCK),
        _ask(Part.REDIS, _redis, "Jobs cannot be sent to the workers.")
        if celery
        else _inside(Part.REDIS),
        _database(s),
        _ask(Part.DISK, _disk, "The data folder cannot be read."),
        _backup(signs.get(Part.BACKUP)),
        _assistant(signs.get(Part.ASSISTANT)),
        _ask(Part.MODELS, _models, "The search uses words only.")
        if get_settings().models_url
        else _inside(Part.MODELS),
    ]


def _inside(part: Part) -> Look:
    return Look(part, State.GOOD, "Runs inside the API.")


def _see(container: str) -> str:
    return f"See: docker compose logs {container}"


def _minutes(since: datetime) -> str:
    minutes = int((utcnow() - since).total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    return f"{minutes // 60} hours" if minutes < 2880 else f"{minutes // 1440} days"


def _worker(part: Part, q: Queue, container: str) -> Look:
    now = f"{q.running} running, {q.waiting} waiting"
    if q.oldest is None or q.oldest > utcnow() - WAITS_LONG:
        return Look(part, State.GOOD, f"Jobs: {now}.")
    waits = f"A job has been waiting for {_minutes(q.oldest)}"
    if q.running:
        return Look(part, State.WARNING, f"{waits}, because the worker is busy: {now}.")
    return Look(part, State.BAD, f"{waits} and is not being processed. {_see(container)}")


def _clock(x: ServerSign | None, light: Queue) -> Look:
    """Its sign needs both `beat` and a free `worker-light`."""
    limit = SILENT_BUSY if light.running else SILENT
    if x and x.at > utcnow() - limit:
        return Look(Part.CLOCK, State.GOOD, "Cleanup and e-mails start in time.", x.at)
    when = f"for {_minutes(x.at)}" if x else "since the start"
    said = f"No jobs have been started {when}, so cleanup and the recovery of jobs do not run."
    return Look(Part.CLOCK, State.BAD, f"{said} {_see('beat worker-light')}", x and x.at)


def _ask(part: Part, question: Callable[[], Look], otherwise: str) -> Look:
    try:
        return question()
    except Exception as e:
        log.info("The part %s does not answer: %s", part, e)  # can have an address
        return Look(part, State.BAD, f"No answer. {otherwise}")


def _redis() -> Look:
    url = get_settings().redis_url
    with redis.from_url(url, socket_connect_timeout=ANSWER, socket_timeout=ANSWER) as line:
        line.ping()
    return Look(Part.REDIS, State.GOOD, "Answers.")


def _models() -> Look:
    line = build_opener(ProxyHandler({}))  # not through a proxy, as in model_client.py
    with line.open(get_settings().models_url.rstrip("/") + "/health", timeout=ANSWER):
        return Look(Part.MODELS, State.GOOD, "Answers.")


def connections(s: Session) -> tuple[int, int] | None:
    """Used and allowed ones. None: with SQLite, there is no limit"""
    if s.get_bind().dialect.name != "postgresql":
        return None
    used = s.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE backend_type LIKE 'client%'"))
    return used, int(s.scalar(text("SELECT current_setting('max_connections')")))


def _database(s: Session) -> Look:
    if (found := connections(s)) is None:
        return Look(Part.DATABASE, State.GOOD, "Answers.")
    used, most = found
    said, percent = f"{used} of {most} connections are used.", 100 * used / most
    if percent < NEARLY_FULL:
        return Look(Part.DATABASE, State.GOOD, said)
    state = State.BAD if percent >= FULL else State.WARNING
    return Look(Part.DATABASE, state, f"{said} Increase POSTGRES_CONNECTIONS.")


def _disk() -> Look:
    used, settings = used_percent(), get_settings()
    said = f"{used:.0f}% used."
    if used > settings.disk_block_percent:
        return Look(Part.DISK, State.BAD, f"{said} New uploads are refused.")
    if used > settings.disk_warn_percent:
        return Look(Part.DISK, State.WARNING, f"{said} Deleted recordings are removed immediately.")
    return Look(Part.DISK, State.GOOD, said)


def _backup(x: ServerSign | None) -> Look:
    if x is None:
        said = "No backup has been created yet. See “Backup” in README.md for the setup."
        return Look(Part.BACKUP, State.OFF, said)
    if x.error:
        return Look(Part.BACKUP, State.BAD, f"{x.error} {_see('backup')}", x.at)
    if x.next_at and x.next_at < utcnow() - LATE:
        said = f"It should have come {_minutes(x.next_at)} ago. {_see('backup')}"
        return Look(Part.BACKUP, State.BAD, said, x.at)
    return Look(Part.BACKUP, State.GOOD, "The last backup is complete.", x.at)


def _assistant(x: ServerSign | None) -> Look:
    settings = get_settings()
    if not ai.available():
        return Look(Part.ASSISTANT, State.OFF, "This server has no AI.")
    if not settings.assistant_containers or not settings.ai_background:
        return _inside(Part.ASSISTANT)
    if x and x.at > utcnow() - SILENT:
        return Look(Part.ASSISTANT, State.GOOD, "Works on questions.", x.at)
    said = f"Questions are processed only while their browser is open. {_see('assistant')}"
    return Look(Part.ASSISTANT, State.BAD, said, x and x.at)


def failed(s: Session) -> list[tuple[Job, Measurement]]:
    """The last jobs that could not be done. Mostly a file is damaged, and the server is fine."""
    rows = (
        select(Job, Measurement)
        .join(Measurement, Measurement.id == Job.measurement_id)
        .where(
            Job.state == JobState.FAILED,
            Job.finished_at > utcnow() - timedelta(days=FAILED_DAYS),
        )
        .order_by(Job.finished_at.desc(), Job.id)
        .limit(FAILED_MOST)
    )
    return [(job, m) for job, m in s.execute(rows)]


def since(s: Session) -> dict[str, datetime]:
    return dict(s.execute(select(ServerProblem.part, ServerProblem.since)).all())


# ---------------------------------------------------------------- telling


def _my_turn(s: Session) -> bool:
    """Only one process looks. The others find that it has just been done."""
    mine = update(ServerSign).where(ServerSign.part == "watch", ServerSign.at < utcnow() - EVERY)
    if s.execute(mine.values(at=utcnow())).rowcount:
        return True
    if s.get(ServerSign, "watch"):
        return False
    _sign(s, "watch")
    return False  # the first look comes a minute after the first start


def watch() -> None:
    with session_scope() as s:
        if not _my_turn(s):
            return
    with session_scope() as s:
        found = look(s)
        note(s, found)
    # Normally worker-light sends them. Without it, nobody would hear that it is gone.
    if any(x.state == State.BAD and x.part in (Part.CLOCK, Part.LIGHT, Part.REDIS) for x in found):
        notifications.send_waiting()


def note(s: Session, found: list[Look]) -> None:
    now = utcnow()
    known = {x.part: x for x in s.scalars(select(ServerProblem))}
    for x in found:
        problem, about = known.get(x.part), f"server:{x.part}"
        if x.state != State.BAD:
            if problem:
                s.delete(problem)
                notifications.settle(s, about)
                log.info("Works again: %s", x.part)
            continue
        if problem is None:
            log.warning("%s: %s", TITLES[x.part], x.text)
            s.add(ServerProblem(part=x.part, since=now))
            continue
        if problem.since > now - TELL_AFTER:
            continue
        if problem.told_at is None or problem.told_at < now - TELL_AGAIN:
            problem.told_at = now
            people = roles.administrators(s)
            notifications.tell(s, people, Topic.SERVER, about, TITLES[x.part], x.text, "#/admin")
