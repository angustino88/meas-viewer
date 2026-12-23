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

log = logging.getLogger(__name__)

HEAVY = {"ingest", "unpack", "convert"}
HEARTBEAT_SECONDS = 20
LOST_AFTER = timedelta(minutes=5)
MAX_ATTEMPTS = 3


class JobCanceled(Exception):
    pass


class JobBusy(Exception):
    """Cannot run now. The job goes back to the queue and is sent again later."""


def queue_for(kind: str) -> str:
    return "heavy" if kind in HEAVY else "light"


def first_job(fmt: str) -> str:
    """What has to be done with an uploaded file."""
    return "unpack" if fmt == "zip" else "ingest"


def add_job(session: Session, measurement_id: str, kind: str, **payload) -> Job:
    """Create the row. Call dispatch() after the transaction is committed."""
    job = Job(measurement_id=measurement_id, kind=kind, payload=payload)
    session.add(job)
    session.flush()
    return job


@lru_cache
def _pools() -> dict[str, ThreadPoolExecutor]:
    return {q: ThreadPoolExecutor(2, thread_name_prefix=q) for q in ("heavy", "light")}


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
        session.execute(update(Job).where(Job.id == job.id).values(dispatched_at=utcnow()))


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
def heartbeat(job_id: str):
    """Marks the job as alive while its thread is busy in native code."""
    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                with session_scope() as s:
                    s.execute(update(Job).where(Job.id == job_id).values(heartbeat_at=utcnow()))
            except Exception:
                log.exception("Heartbeat failed for job %s", job_id)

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
                or_(Job.dispatched_at.is_(None), Job.dispatched_at < now - timedelta(hours=6)),
                Job.created_at < now - timedelta(seconds=30),
            )
        ).all()
    for job in waiting:
        dispatch(job)
    return len(waiting)
