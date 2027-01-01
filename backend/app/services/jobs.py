"""Job lifecycle.

The jobs table is the source of truth and the broker only carries job IDs. A message
that is lost, or delivered twice, is therefore harmless: `claim` lets exactly one
worker start a job, and `reconcile` sends again what never arrived.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from functools import lru_cache

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Job, JobState, Measurement, Status, utcnow
from app.parsers import video

log = logging.getLogger(__name__)

HEAVY = {"ingest", "change", "unpack", "convert", "video"}
HEARTBEAT_SECONDS = 20
LOST_AFTER = timedelta(minutes=5)
# After this, a job that no worker has started is sent again if nothing waits in its queue: then the
# broker has lost its message, such as after a crash. The longer time is for a queue that is never
# empty.
SENT_AGAIN, SENT_ANYWAY = timedelta(minutes=10), timedelta(hours=6)
MAX_ATTEMPTS = 3


class JobCanceled(Exception):
    pass


class JobBusy(Exception):
    """Cannot run now. The job goes back to the queue and is sent again later."""


def queue_for(kind: str) -> str:
    if kind == "check":
        return "checks"  # can wait: nobody looks at the result while it is calculated
    return "heavy" if kind in HEAVY else "light"


def first_job(fmt: str) -> str:
    """What has to be done with an uploaded file."""
    if fmt in video.FORMATS:
        return "video"
    return "unpack" if fmt == "zip" else "ingest"


def add_job(session: Session, measurement_id: str, kind: str, **payload) -> Job:
    """Create the row. Call dispatch() after the transaction is committed."""
    job = Job(measurement_id=measurement_id, kind=kind, payload=payload)
    session.add(job)
    session.flush()
    return job


def ensure(
    session: Session, measurement_id: str, kind: str, retry: bool = False, **payload
) -> str | None:
    """Starts the job that calculates a result, if nobody has done it yet. Returns why it has
    failed, or None when the result will be there soon. It commits."""
    rows = session.scalars(
        select(Job)
        .where(Job.measurement_id == measurement_id, Job.kind == kind)
        .order_by(Job.created_at.desc())
        .limit(20)
    )
    job = next((j for j in rows if j.payload == payload), None)
    if job and job.state == JobState.FAILED and not retry:
        return job.error or "The job has failed."
    # Two requests at the same moment can start it twice, with the same result.
    if not job or job.state not in (JobState.QUEUED, JobState.RUNNING):
        job = add_job(session, measurement_id, kind, **payload)
        session.commit()
        dispatch(job)
    return None


@lru_cache
def _pools() -> dict[str, ThreadPoolExecutor]:
    threads = {"heavy": 2, "light": 2, "checks": 1}
    return {q: ThreadPoolExecutor(n, thread_name_prefix=q) for q, n in threads.items()}


def run_in_background(queue: str, work: Callable[[], object]) -> None:
    """Without Celery, in the threads of this process"""
    _pools()[queue].submit(work)


def stop_background() -> None:
    """At the end of a script: starts nothing more, and waits for what is running."""
    for pool in _pools().values():
        pool.shutdown(wait=True, cancel_futures=True)


def dispatch(job: Job) -> None:
    from app.workers.runner import run_job

    try:
        if get_settings().job_backend == "thread":
            _pools()[queue_for(job.kind)].submit(run_job, job.id)
        else:
            from app.workers.celery_app import run_job_task

            run_job_task.apply_async((job.id,), queue=queue_for(job.kind), retry=False)
    except Exception:
        # The row stays QUEUED without dispatched_at, so reconcile() sends it later.
        log.exception("Could not send job %s to the queue", job.id)
        return
    with session_scope() as session:
        session.execute(
            update(Job)
            # Not when it has run meanwhile and is back in the queue: it has to be sent again.
            .where(Job.id == job.id, Job.heartbeat_at.is_not_distinct_from(job.heartbeat_at))
            .values(dispatched_at=utcnow())
        )


def _is_empty(queue: str) -> bool:
    """Whether no job waits in it. Workers can have taken some that they have not started yet."""
    if get_settings().job_backend == "thread":
        return _pools()[queue]._work_queue.empty()
    from app.workers.celery_app import waiting

    try:
        return waiting(queue) == 0
    except Exception:
        log.exception("Could not look into the queue %s", queue)
        return False


def send_waiting_delete(measurement_id: str) -> None:
    """A recording is only deleted when none of its jobs is running. Every job calls this at its
    end, also the one that deletes when it had to go back to the queue: whichever is last finds
    the other one done."""
    with session_scope() as s:
        rows = select(Job).where(Job.measurement_id == measurement_id)
        if s.scalar(rows.where(Job.state == JobState.RUNNING).limit(1)):
            return
        job = s.scalar(rows.where(Job.kind == "delete", Job.state == JobState.QUEUED).limit(1))
    if job:
        dispatch(job)


def claim(session: Session, job_id: str) -> Job | None:
    now = utcnow()
    claimed = session.execute(
        update(Job)
        .where(Job.id == job_id, Job.state == JobState.QUEUED)
        .values(state=JobState.RUNNING, heartbeat_at=now, attempt=Job.attempt + 1)
    )
    session.commit()
    return session.get(Job, job_id) if claimed.rowcount else None


@contextmanager
def heartbeat(*job_ids: str):
    """Marks the jobs as alive while their thread is busy in native code."""
    running = Job.id.in_(job_ids), Job.state == JobState.RUNNING
    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                with session_scope() as s:
                    s.execute(update(Job).where(*running).values(heartbeat_at=utcnow()))
            except Exception:
                log.exception("Heartbeat failed for job %s", ", ".join(job_ids))

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=5)


def progress_reporter(measurement_id: str, job_id: str) -> Callable[[float | None], None]:
    """Saves progress and stops the job when the measurement was canceled or deleted."""

    def report(progress: float | None = None) -> None:
        with session_scope() as s:
            job_state = s.scalar(select(Job.state).where(Job.id == job_id))
            m = s.get(Measurement, measurement_id)
            if (
                m is None
                or m.status in (Status.CANCELED, Status.DELETING)
                or job_state != JobState.RUNNING
            ):
                raise JobCanceled
            if progress is not None:
                m.progress = progress

    return report


def reconcile() -> int:
    """Send jobs again that were never delivered or whose worker disappeared."""
    now = utcnow()
    with session_scope() as s:
        lost = s.scalars(
            select(Job).where(Job.state == JobState.RUNNING, Job.heartbeat_at < now - LOST_AFTER)
        ).all()
        for job in lost:
            if job.attempt >= MAX_ATTEMPTS:
                from app.workers.runner import mark_failed

                mark_failed(s, job, "The worker stopped several times while processing this file.")
            else:
                job.state = JobState.QUEUED
                job.dispatched_at = None
        s.flush()
        waiting = s.scalars(
            select(Job).where(
                Job.state == JobState.QUEUED,
                or_(Job.dispatched_at.is_(None), Job.dispatched_at < now - SENT_AGAIN),
                Job.created_at < now - timedelta(seconds=30),
            )
        ).all()
    sent = [x for x in waiting if x.dispatched_at]
    empty = {q for q in {queue_for(x.kind) for x in sent} if _is_empty(q)}
    waiting = [
        x
        for x in waiting
        if x.dispatched_at is None
        or x.dispatched_at < now - SENT_ANYWAY
        or queue_for(x.kind) in empty
    ]
    for job in waiting:
        dispatch(job)
    return len(waiting)
