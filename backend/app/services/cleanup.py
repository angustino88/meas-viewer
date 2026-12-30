"""Automatic cleanup. The server is a viewer, not an archive."""

import logging
import shutil
import time
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    ChannelGroup,
    CodeVersion,
    FeedbackPicture,
    GroupState,
    Job,
    JobState,
    Knowledge,
    KnowledgeState,
    LoginNonce,
    Measurement,
    Status,
    User,
    UserSession,
    Workspace,
    utcnow,
)
from app.processing.series import remove_group_files
from app.query import unpacked
from app.services import jobs
from app.storage.local import get_storage

log = logging.getLogger(__name__)


def expires_at(m: Measurement) -> datetime | None:
    if m.status == Status.TRASHED:
        return m.trashed_at + timedelta(days=get_settings().trash_days)
    if m.keep:
        return None
    if m.status == Status.UPLOADING:
        return m.last_opened_at + timedelta(hours=get_settings().abandoned_upload_hours)
    return m.last_opened_at + timedelta(days=get_settings().expire_days)


def used_by(s: Session, user: User) -> int:
    """Bytes that count toward the quota of a user: everything in the own workspaces, but not
    what is in the trash. That is only there as long as the disk has room for it."""
    total = func.sum(Measurement.size_bytes + Measurement.processed_bytes)
    code = s.scalar(
        select(func.coalesce(func.sum(CodeVersion.size_bytes), 0))
        .join(Workspace, CodeVersion.workspace_id == Workspace.id)
        .where(Workspace.owner_id == user.id, Workspace.trashed_at.is_(None))
    )
    return int(code) + int(
        s.scalar(
            select(func.coalesce(total, 0))
            .join(Workspace, Measurement.workspace_id == Workspace.id)
            .where(
                Workspace.owner_id == user.id,
                Workspace.trashed_at.is_(None),
                Measurement.status != Status.TRASHED,
            )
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


def _in_trash():
    """Filter for recordings that can be restored, alone or with their workspace."""
    return or_(Measurement.status == Status.TRASHED, Workspace.trashed_at.is_not(None))


def trash_bytes(s: Session) -> int:
    """What emptying the trash of all users would give back."""
    total = func.sum(Measurement.size_bytes + Measurement.processed_bytes)
    rows = select(func.coalesce(total, 0)).outerjoin(Measurement.workspace).where(_in_trash())
    return int(s.scalar(rows))


def empty_trash(older_than: timedelta = timedelta(0)) -> int:
    """Delete what is in the trash of all users for good."""
    limit, removed = utcnow() - older_than, 0
    with session_scope() as s:
        recordings = s.scalars(
            select(Measurement.id).where(
                Measurement.status == Status.TRASHED, Measurement.trashed_at <= limit
            )
        ).all()
        spaces = s.scalars(select(Workspace.id).where(Workspace.trashed_at <= limit)).all()
    for measurement_id in recordings:
        request_delete(measurement_id)
        removed += 1
    for workspace_id in spaces:
        remove_workspace(workspace_id)
        removed += 1
    return removed


def remove_workspace(workspace_id: str) -> None:
    from app.services import workspaces

    with session_scope() as s:
        w = s.get(Workspace, workspace_id)
        if w is None:
            return
        removals, files = workspaces.remove(s, w)
    for job in removals:
        jobs.dispatch(job)
    for path in files:
        path.unlink(missing_ok=True)


def used_percent() -> float:
    total, free = get_storage().disk_usage()
    return 100 * (1 - free / total)


def cleanup() -> dict[str, int]:
    from app.services import (
        access_tokens,
        kept_analyses,
        live,
        notifications,
        source_code,
        usage,
        workspaces,
    )  # fmt: skip

    now = utcnow()
    with session_scope() as s:
        expired = [
            m.id
            for m in s.scalars(
                select(Measurement)
                .outerjoin(Measurement.workspace)
                .where(
                    Measurement.status.not_in([Status.DELETING, Status.TRASHED]),
                    Workspace.trashed_at.is_(None),  # these go together with their workspace
                )
            )
            if (limit := expires_at(m)) and limit < now
        ]
        s.execute(delete(UserSession).where(UserSession.expires_at < now))
        s.execute(delete(LoginNonce).where(LoginNonce.expires_at < now))
        access_tokens.forget_old(s)
        live.forget_ended(s)
        workspaces.forget_old_requests(s)
        notifications.forget_old(s)
        kept_analyses.forget_old(s)
        source_code.forget_unfinished(s)
    for measurement_id in expired:
        request_delete(measurement_id)
    result = {"expired": len(expired), "orphans": _remove_orphans(), "released": 0}
    warn = get_settings().disk_warn_percent
    full = used_percent() > warn and not (unpacked.clear(get_storage()) and used_percent() <= warn)
    days = timedelta(days=0 if full else get_settings().trash_days)
    result["trashed"] = empty_trash(days)
    if full:
        result["released"] = _release_converted()
    usage.note_sizes()
    log.info("Cleanup: %s", result)
    return result


def _remove_orphans() -> int:
    """Files without a database row, for example after a crash."""
    storage, removed = get_storage(), 0
    old = time.time() - 24 * 3600
    with session_scope() as s:
        known = {*s.scalars(select(Measurement.id)), *s.scalars(select(FeedbackPicture.id))}
        known |= {*s.scalars(select(Knowledge.id).where(Knowledge.state == KnowledgeState.WAITING))}
        known |= set(s.scalars(select(CodeVersion.id)))
    names = ("uploads-tmp", "originals", "processed", "unpacked", "feedback", "knowledge", "code")
    for folder in (*names, "tmp"):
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
