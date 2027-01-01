"""Runs one job. Used by Celery and by the development thread pool."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import (
    ChannelGroup,
    GroupState,
    Job,
    JobState,
    Measurement,
    Status,
    utcnow,
)
from app.processing.compute import compute_group
from app.processing.ingest import ingest
from app.processing.series import FrameReader, convert_group, decode_group
from app.services import (
    archives,
    auto_checks,
    bus_health,
    changes,
    conversion,
    databases,
    diagnostics,
    examples,
    file_times,
    jobs,
    kept_analyses,
    names,
    uds_signals,
    usage,
    videos,
)
from app.services.cleanup import mark_deleting
from app.services.workspaces import EXAMPLES
from app.storage.local import get_storage

log = logging.getLogger(__name__)

# All that make a file usable. When they fail, the recording has failed.
FIRST = {"ingest", "change", "unpack", "video"}
CONVERSIONS = {"convert", "decode", "compute", "uds"}


def run_job(job_id: str) -> None:
    with session_scope() as s:
        job = jobs.claim(s, job_id)
        if job is None:
            return  # finished, canceled, or taken by another worker
        claimed = [job, *(conversion.take_along(s, job) if job.kind == "decode" else [])]
        todo = [(x.id, x.measurement_id, x.kind, x.payload) for x in claimed]

    reader = FrameReader([payload.get("group_id") for *_, payload in todo])
    with jobs.heartbeat(*(x[0] for x in todo)):
        for x in todo:
            _attempt(*x, reader)


def _attempt(
    job_id: str, measurement_id: str, kind: str, payload: dict, reader: FrameReader
) -> None:
    try:
        _run(job_id, measurement_id, kind, payload, reader)
    except jobs.JobBusy:
        with session_scope() as s:
            if job := s.get(Job, job_id):
                job.state, job.dispatched_at = JobState.QUEUED, None
                job.attempt -= 1
        if kind == "check":
            auto_checks.returned(measurement_id)
    except jobs.JobCanceled:
        log.info("Job %s (%s) was canceled", job_id, kind)
        with session_scope() as s:
            if job := s.get(Job, job_id):
                job.state, job.finished_at = JobState.CANCELED, utcnow()
    except Exception as exc:
        log.exception("Job %s (%s) failed", job_id, kind)
        with session_scope() as s:
            if job := s.get(Job, job_id):
                mark_failed(s, job, str(exc) or type(exc).__name__)
        if kind in CONVERSIONS:
            auto_checks.wake(measurement_id)
    jobs.send_waiting_delete(measurement_id)


def mark_failed(s: Session, job: Job, error: str) -> None:
    job.state, job.error, job.finished_at = JobState.FAILED, error[:2000], utcnow()
    if job.kind in FIRST:
        m = s.get(Measurement, job.measurement_id)
        if m and m.status in (Status.QUEUED, Status.INDEXING):
            m.status, m.error = Status.FAILED, error[:2000]
    elif job.kind == "check":
        auto_checks.failed(s, job.measurement_id, error[:2000])
    elif group := s.get(ChannelGroup, job.payload.get("group_id", "")):
        # A failed conversion never hides the measurement or its raw frames.
        group.state, group.error = GroupState.FAILED, error[:2000]


def _run(job_id: str, measurement_id: str, kind: str, payload: dict, reader: FrameReader) -> None:
    storage, started = get_storage(), utcnow()
    if kind == "delete":
        _delete(job_id, measurement_id)
        return

    with session_scope() as s:
        m = s.get(Measurement, measurement_id)
        if m is None or m.status in (Status.CANCELED, Status.DELETING):
            raise jobs.JobCanceled
        fmt = m.format
        if kind in FIRST:
            m.status, m.progress = Status.INDEXING, 0.0
    report, added = jobs.progress_reporter(measurement_id, job_id), False

    if kind in ("ingest", "change"):
        if kind == "change":
            changes.run(measurement_id, storage, report)
        else:
            ingest(measurement_id, fmt, storage, report)
        with session_scope() as s:
            m = s.get_one(Measurement, measurement_id)
            changes.take_files(s, m, storage)
            databases.attach_known(s, m, storage)
            if m.workspace_id == EXAMPLES:
                examples.attach_names(s, m)
            else:
                names.attach_known(s, m, storage)
    elif kind == "unpack":
        archives.unpack(measurement_id, storage, report)
    elif kind == "video":
        added = videos.add(measurement_id, storage, report)
    elif kind == "convert":
        convert_group(measurement_id, fmt, payload["group_id"], payload["signals"], storage, report)
    elif kind == "decode":
        decode_group(measurement_id, payload["group_id"], storage, report, reader)
    elif kind == "compute":
        compute_group(measurement_id, payload["group_id"], storage, report)
    elif kind == "bus":
        bus_health.run(measurement_id, storage, report)
    elif kind == "diagnostics":
        diagnostics.run(measurement_id, payload["links"], payload["names"], storage, report)
        if not payload["links"]:
            with session_scope() as s:
                uds_signals.renew(s, s.get_one(Measurement, measurement_id), storage)
    elif kind == "uds":
        uds_signals.convert(measurement_id, payload["group_id"], storage, report)
    elif kind == "check":
        auto_checks.run(measurement_id, storage, report)
    else:
        raise ValueError(f"Unknown job kind: {kind}")

    report(None)  # last chance to notice a cancel before publishing the result
    following = []
    with session_scope() as s:
        job = s.get_one(Job, job_id)
        job.state, job.finished_at = JobState.DONE, utcnow()
        m = s.get_one(Measurement, measurement_id)
        m.processed_bytes = storage.processed_bytes(measurement_id)
        file_times.note(s, job, m, started)
        if kind in ("ingest", "change"):
            m.status, m.progress, m.error = Status.READY, 1.0, None
            if m.workspace:
                m.workspace.last_used_at = utcnow()
                if kind == "ingest":
                    usage.count_upload(s, m.workspace_id)
            following = [auto_checks.request(s, m), uds_signals.prepare(s, m, storage)]
            following += videos.give_to(s, m)
        elif kind == "unpack":
            following = [mark_deleting(s, m)]  # its recordings are complete, so it is not needed
        elif kind == "video":  # as with a ZIP: it is a part of its recording now
            following = [mark_deleting(s, m) if added else videos.wait(s, m)]
        elif group := s.get(ChannelGroup, payload.get("group_id", "")):
            # The names of a DID can have changed since then. Another job is there for them.
            if kind != "uds" or all(x.file for x in group.signals):
                group.state, group.error = GroupState.READY, None
    for job in filter(None, following):
        jobs.dispatch(job)
    if kind in CONVERSIONS:
        auto_checks.wake(measurement_id)


def _delete(job_id: str, measurement_id: str) -> None:
    with session_scope() as s:
        active = s.scalar(
            select(Job.id).where(
                Job.measurement_id == measurement_id,
                Job.state == JobState.RUNNING,
                Job.id != job_id,
            )
        )
        if active:
            raise jobs.JobBusy  # that job stops at its next progress report
    # Queries that still have a file open can finish: Linux keeps it until they close.
    get_storage().delete_measurement(measurement_id)
    with session_scope() as s:
        if m := s.get(Measurement, measurement_id):
            kept_analyses.keep(s, m)
            s.delete(m)
