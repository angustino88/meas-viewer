"""Automatic cleanup. The server is a viewer, not an archive."""

import logging
import shutil
import time
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    ChannelGroup,
    GroupState,
    Job,
    JobState,
    LoginNonce,
    Measurement,
    Status,
    User,
    UserSession,
    Workspace,
    utcnow,
)
from app.processing.series import remove_group_files
from app.services import jobs
from app.storage.local import get_storage

log = logging.getLogger(__name__)


def expires_at(m: Measurement) -> datetime | None:
    if m.keep:
        return None
    if m.status == Status.UPLOADING:
        return m.last_opened_at + timedelta(hours=get_settings().abandoned_upload_hours)
    return m.last_opened_at + timedelta(days=get_settings().expire_days)


def used_by(s: Session, user: User) -> int:
    """Bytes that count toward the quota of a user: everything in the own workspaces."""
    total = func.sum(Measurement.size_bytes + Measurement.processed_bytes)
    return int(
        s.scalar(
            select(func.coalesce(total, 0))
            .join(Workspace, Measurement.workspace_id == Workspace.id)
            .where(Workspace.owner_id == user.id)
        )
    )


def request_delete(measurement_id: str) -> None:
    with session_scope() as s:
        m = s.get(Measurement, measurement_id)
        if m is None or m.status == Status.DELETING:
            return
        job = mark_deleting(s, m)
    jobs.dispatch(job)


def mark_deleting(s: Session, m: Measurement) -> Job:
    """Hide the measurement now; files are removed when no job uses them.

    Call dispatch() with the result after the transaction is committed.
    """
    m.status = Status.DELETING
    for job in s.scalars(
        select(Job).where(Job.measurement_id == m.id, Job.state == JobState.QUEUED)
    ):
        job.state = JobState.CANCELED
    return jobs.add_job(s, m.id, "delete")


def used_percent() -> float:
    total, free = get_storage().disk_usage()
    return 100 * (1 - free / total)


def cleanup() -> dict[str, int]:
    now = utcnow()
    with session_scope() as s:
        expired = [
            m.id
            for m in s.scalars(select(Measurement).where(Measurement.status != Status.DELETING))
            if (limit := expires_at(m)) and limit < now
        ]
        s.execute(delete(UserSession).where(UserSession.expires_at < now))
        s.execute(delete(LoginNonce).where(LoginNonce.expires_at < now))
    for measurement_id in expired:
        request_delete(measurement_id)
    result = {"expired": len(expired), "orphans": _remove_orphans(), "released": 0}
    if used_percent() > get_settings().disk_warn_percent:
        result["released"] = _release_converted()
    log.info("Cleanup: %s", result)
    return result


def _remove_orphans() -> int:
    """Files without a database row, for example after a crash."""
    storage, removed = get_storage(), 0
    old = time.time() - 24 * 3600
    with session_scope() as s:
        known = set(s.scalars(select(Measurement.id)))
    for folder in ("uploads-tmp", "originals", "processed", "tmp"):
        for path in (storage.root / folder).iterdir():
            if path.name in known or path.stat().st_mtime > old:
                continue
            shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
            removed += 1
    return removed


def _release_converted() -> int:
    """Disk is filling up: drop converted signals of files not opened for a day.

    They are rebuilt from the original when someone selects them again. Originals
    that have not expired are never deleted here.
    """
    storage, count = get_storage(), 0
    with session_scope() as s:
        groups = s.scalars(
            select(ChannelGroup)
            .join(Measurement)
            .where(
                ChannelGroup.state == GroupState.READY,
                Measurement.status == Status.READY,
                Measurement.last_opened_at < utcnow() - timedelta(days=1),
            )
        ).all()
        for group in groups:
            for signal in group.signals:
                signal.file = signal.column = None
            group.state = GroupState.PENDING
            s.flush()
            remove_group_files(storage, group.measurement_id, group)
            count += 1
        for m in s.scalars(
            select(Measurement).where(Measurement.id.in_({g.measurement_id for g in groups}))
        ):
            m.processed_bytes = storage.processed_bytes(m.id)
    return count
