"""Deleting recordings and workspaces for good, and how full the disk is. What is deleted without
anybody asking for it is in maintenance.py."""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    BusDatabase,
    Check,
    CheckNames,
    CodeLink,
    CodeVersion,
    DatabaseAttachment,
    DatabaseChoice,
    Display,
    Folder,
    Job,
    JobState,
    KeptAnalysis,
    Knowledge,
    Learned,
    Measurement,
    NamesAttachment,
    NamesFile,
    StandardQuestion,
    StandardTest,
    Status,
    Team,
    User,
    Workspace,
    utcnow,
)
from app.services import code_in_answers, jobs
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


def quota_of(holder: Team | User) -> int:
    """Bytes in all workspaces of a team together, or in My workspace of a person"""
    return holder.quota_bytes if isinstance(holder, Team) else get_settings().person_quota_bytes


def used_by(s: Session, holder: Team | User) -> int:
    """Bytes that count toward its quota: everything in its workspaces, but not what is in the
    trash. That is only there as long as the disk has room for it."""
    mine = Workspace.team_id if isinstance(holder, Team) else Workspace.owner_id
    total = func.sum(Measurement.size_bytes + Measurement.processed_bytes)
    code = s.scalar(
        select(func.coalesce(func.sum(CodeVersion.size_bytes), 0))
        .join(Workspace, CodeVersion.workspace_id == Workspace.id)
        .where(mine == holder.id, Workspace.trashed_at.is_(None))
    )
    return int(code) + int(
        s.scalar(
            select(func.coalesce(total, 0))
            .join(Workspace, Measurement.workspace_id == Workspace.id)
            .where(
                mine == holder.id,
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
    with session_scope() as s:
        w = s.get(Workspace, workspace_id)
        if w is None:
            return
        removals, files = remove_all_of(s, w)
    for job in removals:
        jobs.dispatch(job)
    for path in files:
        path.unlink(missing_ok=True)


def remove_all_of(s: Session, w: Workspace) -> tuple[list[Job], list[Path]]:
    """Delete a workspace with everything in it for good.

    When the transaction is committed, the caller dispatches the jobs, which delete the
    recordings, and removes the files of the DBC databases, those with names, and the source code.
    """
    recordings = s.scalars(select(Measurement).where(Measurement.workspace_id == w.id)).all()
    running = [mark_deleting(s, m) for m in recordings if m.status != Status.DELETING]
    s.flush()
    # They are hidden already, and gone when their job has run. That can be at this very moment, so
    # this must not expect that all of them are still there.
    s.execute(update(Measurement).where(Measurement.workspace_id == w.id).values(workspace_id=None))
    for used in (DatabaseAttachment, NamesAttachment):
        s.execute(delete(used).where(used.measurement_id.in_([m.id for m in recordings])))
    storage = get_storage()
    files = [
        path(x)
        for table, path in (
            (BusDatabase, storage.database_path),
            (BusDatabase, storage.database_index_path),
            (NamesFile, storage.names_path),
            (NamesFile, storage.converted_names_path),
            (CodeVersion, storage.code_path),
        )
        for x in s.scalars(select(table.id).where(table.workspace_id == w.id))
    ]
    for table in (DatabaseChoice, BusDatabase, NamesFile, Display, Check, Folder):
        s.execute(delete(table).where(table.workspace_id == w.id))
    s.execute(delete(CheckNames).where(CheckNames.workspace == w.id))
    for x in s.scalars(select(CodeVersion).where(CodeVersion.workspace_id == w.id)).all():
        code_in_answers.forget(s, x)  # of the workspaces that it is shared with
    for table in (
        CodeLink,
        CodeVersion,
        KeptAnalysis,
        Learned,
        Knowledge,
        StandardQuestion,
        StandardTest,
    ):
        s.execute(delete(table).where(table.workspace_id == w.id))
    s.flush()
    s.delete(w)  # its members follow by foreign key
    s.flush()
    return running, files


def used_percent() -> float:
    total, free = get_storage().disk_usage()
    return 100 * (1 - free / total)
